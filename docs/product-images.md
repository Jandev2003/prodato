# Arquitectura y procesamiento de imágenes de productos

Este documento define cómo **Prodato** almacena, procesa y expone las imágenes de
los productos del catálogo usando **Google Cloud Storage (GCS)** con dos buckets
(privado y público), procesamiento de variantes **WebP** con **Pillow**, y
generación de fotografías de estudio con fondo transparente mediante la **API de
Google Gemini (`Nano Banana 3`)**.

Para el detalle del pipeline de clasificación multimodal, extracción de etiqueta
(`nutrition_table` e `ingredients`), presets de cámara y generación con IA, consulta
[product-image-pipeline.md](product-image-pipeline.md). Para el despacho asíncrono con
**Google Cloud Tasks** y la separación en dos entrypoints de Uvicorn (`app.main:app` y
`app.worker:app`), consulta [cloud-tasks.md](cloud-tasks.md).

---

## 1. Estrategia de 2 buckets en Google Cloud Storage

Separar el almacenamiento en **dos buckets** aísla las variantes públicas de alto
tráfico (consumidas por sistemas POS, inventarios y tiendas virtuales) de los
archivos maestros originales de alta calidad.

```mermaid
flowchart LR
    subgraph Backend["Prodato API (FastAPI)"]
        A["Procesamiento Pillow<br/>Validación + EXIF + Trim + WebP"]
    end

    subgraph PrivateBucket["Bucket Privado (GCS)"]
        P1["products/{product_id}/{image_id}/original.{ext}"]
        P2["products/{product_id}/sources/{source_image_id}.{ext}"]
        P3["drafts/{draft_id}/generated.png<br/>drafts/{draft_id}/sources/{index}.{ext}<br/>(staging · Lifecycle 30 días)"]
    end

    subgraph PublicBucket["Bucket Público (GCS / CDN)"]
        U1["products/{product_id}/{image_id}/web.webp<br/>(máx. 1200 px, q=82)"]
        U2["products/{product_id}/{image_id}/thumb.webp<br/>(máx. 400 px, q=80)"]
    end

    A -->|"Original alta calidad"| PrivateBucket
    A -->|"Variantes WebP"| PublicBucket
    PublicBucket -->|"URL pública + caché inmutable"| Clients["Consumidores API<br/>(POS, Inventarios, Tiendas)"]
    PrivateBucket -->|"Backend o Signed URL V4 temporal"| Internal["Re-procesamiento / Clientes autorizados"]
```

### 1.1 Convenciones de claves (`object_key`) y caché

| Bucket | Visibilidad | Clave relativa (`object_key`) | Política de acceso y caché |
| :--- | :--- | :--- | :--- |
| **Bucket público** (`APP_GCS_PUBLIC_BUCKET_NAME`) | Lectura pública (idealmente detrás de CDN) | `products/{product_id}/{image_id}/web.webp`<br>`products/{product_id}/{image_id}/thumb.webp` | `Cache-Control: public, max-age=31536000, immutable`. Nunca se sobrescribe una clave: al reemplazar una imagen se genera un nuevo UUID (`image_id`) y se eliminan los objetos anteriores. |
| **Bucket privado** (`APP_GCS_PRIVATE_BUCKET_NAME`, ej. `prodato-media-private-dev` en dev / `prodato-media-private` en prod) | Privado (*Uniform Bucket-Level Access*) | **Definitivos:**<br>`products/{product_id}/{image_id}/original.{ext}` (`png`, `jpg` o `webp`)<br>`products/{product_id}/sources/{source_image_id}.{ext}`<br>**Staging (`product_image_drafts`):**<br>`drafts/{draft_id}/generated.png`<br>`drafts/{draft_id}/sources/{index}.{ext}` | Acceso exclusivo vía backend o mediante **Signed URL V4 temporal** (`APP_GCS_SIGNED_URL_EXPIRE_SECONDS`, por defecto `600` s). El prefijo `drafts/` tiene una **GCS Lifecycle Rule de borrado automático a 30 días** para limpiar borradores abandonados o expirados sin afectar los prefijos `products/`. |

### 1.2 Decisiones clave de almacenamiento

1. **Claves relativas en PostgreSQL en lugar de URLs absolutas:**
   - La tabla `product_images` guarda `original_object_key`, `webp_object_key` y `thumb_object_key` (ej. `products/{product_id}/{image_id}/web.webp`).
   - La capa de aplicación construye las URLs públicas combinando `APP_GCS_PUBLIC_BASE_URL` + `object_key`.
   - Permite separar entornos (`dev`, `test`, `prod`), activar CDN o cambiar de dominio sin migrar filas en base de datos.
2. **Dos variantes públicas en WebP:**
   - **`web.webp` (detalle / catálogo):** redimensionada proporcionalmente con tope `1200×1200 px` (sin agrandar imágenes menores), calidad `82`, conservando el canal alfa.
   - **`thumb.webp` (POS / listados móviles):** redimensionada proporcionalmente con tope `400×400 px` (sin agrandar), calidad `80`, conservando el canal alfa.
3. **Original de todas las imágenes en el bucket privado:**
   - Conserva el archivo fuente sin recompresión *lossy* para regenerar tamaños o migrar a formatos futuros (como AVIF), y permite controlar el acceso a activos de alta resolución.
4. **Sin transparencia obligatoria en `is_primary`:**
   - A diferencia de una tienda cerrada, Prodato es un catálogo compartido que puede recibir fichas iniciales con fondo sólido antes de pasar por recorte con IA.
   - PostgreSQL garantiza como máximo una imagen principal por producto (`uq_product_images_primary_per_product`), pero **no** exige `has_transparency = TRUE` para marcar `is_primary = TRUE`.
   - El campo `has_transparency` (verificado realmente sobre el canal alfa) se expone en el contrato JSON para que cada consumidor decida si puede usar la imagen directamente sobre fondos de color/banners o si requiere recorte.
5. **Cola de revisión (*staging*) persistida en el bucket privado:**
   - En lugar de una vista previa efímera en memoria, el procesamiento automático almacena las fotos fuente y el PNG generado bajo `drafts/{draft_id}/...` en el bucket privado (`prodato-media-private-dev` en desarrollo y `prodato-media-private` en producción) y registra el estado en la tabla `product_image_drafts`.
   - Permite aprobar horas o días después mediante **Signed URLs V4 temporales**, evita problemas de latencia/timeouts HTTP y habilita el uso de la **Batch API de Gemini** (~50 % menor costo) para lotes automáticos.
   - El prefijo `drafts/` cuenta con una regla de ciclo de vida (*GCS Lifecycle Rule*) de borrado automático a **30 días**, además de la limpieza explícita al aprobar o descartar un borrador.

---

## 2. Flujo de cola de revisión (*staging*), generación con Gemini API y persistencia

La generación de la fotografía de estudio con fondo transparente mediante la
**API de Google Gemini** (`gemini-nano-banana-3` con transparencia alfa nativa en
`PNG` `2K`, precedido por el selector multimodal con **Google Decisions API**
`gemini-decision-1` y acompañado por la extracción de `nutrition_table` e `ingredients`
con **Gemini Flash** definidos en [product-image-pipeline.md](product-image-pipeline.md))
opera como una **cola de revisión (*staging*) desacoplada de la aprobación humana**.

Desacoplar el procesamiento de la aprobación evita guardar resultados defectuosos en el
catálogo, elimina los problemas de latencia y *timeouts* HTTP durante la generación 2K,
permite revisar borradores horas o días después y abre la puerta a procesar lotes
automáticos con la **Batch API de Gemini** (~50 % menor costo).

```mermaid
sequenceDiagram
    actor Ingest as Ingesta (Operador / Proceso Batch)
    actor Editor as Operador / Panel Admin
    participant API as Prodato API / Worker
    participant Gemini as Gemini API (Decisions + Nano Banana 3 + Flash)
    participant GCSPriv as GCS Bucket Privado
    participant GCSPub as GCS Bucket Público
    participant DB as PostgreSQL

    Note over Ingest,DB: Paso 1 — Ingesta, staging y generación (product_image_drafts)
    Ingest->>API: Sube 1 a 4 fotos del producto (multipart/form-data o job batch)
    API->>API: Pillow en asyncio.to_thread (validación de bytes/MIME y normalización EXIF de fotos fuente)
    API->>GCSPriv: Sube fotos fuente normalizadas a drafts/{draft_id}/sources/{index}.{ext}
    API->>DB: Crea fila en product_image_drafts (status = pending -> processing)
    API->>Gemini: Paso A: Decisions API (gemini-decision-1: roles, calidad, presets, has_nutrition_table, has_ingredients)
    Gemini-->>API: Probabilidades calibradas (0 tokens de salida)
    alt Entrada insuficiente (needs_better_input)
        API->>DB: Actualiza product_image_drafts (status = needs_better_input, decision_payload)
    else Lista para procesar (ready / ready_with_fallback)
        par Rama visual (Paso B + Paso C)
            API->>Gemini: Paso B: Nano Banana 3 (front + top opcional, 2K, background="transparent", PNG)
            Gemini-->>API: PNG RGBA con fondo transparente
            API->>API: Paso C: Pillow en asyncio.to_thread (RGBA, limpieza alfa <= 10, trim y padding 2–4%)
            API->>GCSPriv: Guarda maestro limpio en drafts/{draft_id}/generated.png
        and Rama de etiqueta (Paso D, solo si extraction_indices no está vacío)
            API->>Gemini: Paso D: Gemini Flash (fotos deduplicadas, JSON estructurado: nutrition_table e ingredients)
            Gemini-->>API: JSON estructurado de tabla nutricional e ingredientes
        end
        API->>DB: Actualiza product_image_drafts (status = pending_review, generated_object_key, decision_payload, extracted_label, expires_at = +30d)
    end

    Note over Editor,DB: Paso 2 — Revisión diferida y persistencia aprobada (minutos, horas o días después)
    Editor->>API: Consulta bandeja de pendientes (status = pending_review)
    API->>DB: Lee borradores en product_image_drafts
    API-->>Editor: Devuelve metadatos, borrador editable de etiqueta y Signed URLs V4 temporales (GCS Privado)
    Editor->>API: Aprueba borrador (con o sin ediciones en la etiqueta)
    API->>GCSPriv: Descarga drafts/{draft_id}/generated.png (maestro ya limpio y recortado en el Paso C)
    API->>API: Pillow en asyncio.to_thread (solo genera variantes web.webp y thumb.webp, sin repetir EXIF/alfa/trim)
    API->>GCSPriv: Copia/mueve internamente maestro y fotos fuente a products/{product_id}/... (sin re-subir ni re-procesar bytes)
    API->>GCSPub: Sube web.webp y thumb.webp (Cache-Control: immutable)
    API->>DB: Transacción: actualiza is_primary previo, inserta product_images, product_source_images y product_labels, marca draft como approved
    alt Falla el commit en PostgreSQL
        API->>GCSPriv: Limpieza best-effort de claves definitivas copiadas
        API->>GCSPub: Limpieza best-effort de web.webp y thumb.webp
        API-->>Editor: Error controlado sin dejar registros corruptos
    else Éxito
        API->>GCSPriv: Limpieza best-effort de drafts/{draft_id}/ (respaldado por Lifecycle de 30 días)
        API-->>Editor: 201 Created con metadatos y URLs públicas (thumb y web)
    end
```

### 2.1 Parámetros recomendados para la API de Gemini (`Decisions API`, `Nano Banana 3` y `Flash`)

- **SDK y cliente:** `google-genai` (`google.genai.Client`) en modo **Enterprise / Vertex AI** autenticado mediante **ADC (*Application Default Credentials*)** (`GOOGLE_GENAI_USE_ENTERPRISE=true`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`; con `api_version="v1beta"` para la Decisions API).
- **Modelos:**
  - **Selector multimodal (Paso A):** `APP_GEMINI_CLASSIFIER_MODEL` (por defecto `gemini-decision-1` vía Google Decisions API; evalúa roles, calidad, presets y banderas `has_nutrition_table` / `has_ingredients` con `resolution="medium"` y 0 tokens de salida).
  - **Generación de estudio (Paso B):** `APP_GEMINI_IMAGE_MODEL` (por defecto `gemini-nano-banana-3`).
  - **Extracción de etiqueta (Paso D):** `APP_GEMINI_EXTRACTOR_MODEL` (por defecto `gemini-3.8-flash`; modelo multimodal con salida JSON estructurada para `nutrition_table` e `ingredients`; solo se invoca cuando el Paso A devuelve `extraction_indices` no vacío; ver [product-image-pipeline.md](product-image-pipeline.md)).
- **Opciones clave para `Nano Banana 3`:**
  - `background="transparent"` y `output_mime_type="image/png"` para obtener `RGBA` *lossless* con canal alfa nativo.
  - `resolution="2K"` y relación `1:1` para archivar un maestro en el bucket privado por encima de los `1200×1200 px` de `web.webp` sin reescalar.
  - **Entradas filtradas con rol explícito:** enviar únicamente `front` (Imagen 1) y, si existe, `top` (Imagen 2) junto con el `camera_preset` cerrado (`front_subtle_elevation`, `front_minimal` o `keep_original_angle`) y las restricciones exactas de `net_content` y octógonos desde la ficha del SKU.

### 2.2 Procesamiento en el backend con Pillow (3 etapas sin trabajo duplicado)

Todo el procesamiento con Pillow es *CPU-bound* y debe ejecutarse en
`asyncio.to_thread(...)` para no bloquear el *event loop* de FastAPI. Las operaciones se
separan en **tres etapas componibles** para no repetir trabajo entre el *staging* y la
aprobación (en una subida directa sin IA se encadenan las tres en una sola ejecución):

1. **Normalización de entrada (una sola vez en la ingesta):**
   - Limitar el peso máximo de subida (ej. `10–15 MB`) y configurar `Image.MAX_IMAGE_PIXELS` para prevenir *decompression bombs*.
   - Inspeccionar los bytes reales con Pillow en lugar de confiar en la extensión o el header `Content-Type`, admitiendo `image/png`, `image/jpeg` y `image/webp`.
   - Aplicar `ImageOps.exif_transpose(img)` antes de medir dimensiones o guardar en `drafts/{draft_id}/sources/`, evitando fotos rotadas desde celulares en los modelos IA y eliminando la necesidad de re-procesarlas al aprobar.
2. **Limpieza alfa y encuadre del maestro (Paso C, una sola vez sobre la salida de Nano Banana 3):**
   - No basta comprobar `img.mode == "RGBA"`. Tras convertir modos con alfa/paleta a `RGBA`, poner en `0` los píxeles residuales casi invisibles (`alpha <= 10`, `ALPHA_NOISE_THRESHOLD = 10`) que suelen dejar los modelos generativos en las esquinas, y verificar el canal alfa real (`alpha.getextrema()[0] < 255`).
   - Cuando `has_transparency = True`, recortar el exceso de margen transparente usando `alpha.getbbox()` sobre el canal alfa ya limpio y aplicar un padding uniforme pequeño (`2–4%`) para mantener proporciones homogéneas entre productos.
   - Guardar el resultado definitivo en `drafts/{draft_id}/generated.png`: así el operador revisa exactamente el encuadre y recorte que se publicará como `original.png`.
3. **Generación de variantes WebP (Paso 2 al aprobar, solo para borradores aprobados):**
   - Partiendo del maestro ya limpio (`drafts/{draft_id}/generated.png`), sin repetir validación de subida, EXIF, limpieza alfa ni *trim*, generar únicamente las dos variantes públicas:
     - `web.webp`: máximo `1200×1200 px`, `quality=82`, preservando `RGBA` si tiene transparencia.
     - `thumb.webp`: máximo `400×400 px`, `quality=80`, preservando `RGBA` si tiene transparencia.
   - Retrasar la generación WebP hasta la aprobación evita desperdiciar CPU y almacenamiento temporal en borradores rechazados o expirados, manteniendo el botón de aprobación en ~150–300 ms de procesamiento local.

---

## 3. Casos borde y operación

| Caso borde | Riesgo | Estrategia |
| :--- | :--- | :--- |
| **Falla el `INSERT` en PostgreSQL tras subir a GCS** | Quedan 3 objetos huérfanos en ambos buckets. | Ejecutar limpieza *best-effort* de `original`, `web.webp` y `thumb.webp` en el bloque `except`. |
| **Reemplazo de imagen principal (`is_primary = True`)** | Violación del índice único parcial `uq_product_images_primary_per_product`. | Dentro de la misma transacción: desmarcar la principal actual (`SET is_primary = FALSE`) antes de insertar o promover la nueva. |
| **Eliminación de imagen o producto (`ON DELETE CASCADE`)** | PostgreSQL elimina las filas pero GCS conserva los archivos. | Recolectar primero todas las claves afectadas (`original_object_key`, `webp_object_key`, `thumb_object_key`) y borrarlas en ambos buckets tras el `commit`. |
| **Signed URLs V4 en Cloud Run** | Las credenciales ADC del servidor de metadatos no tienen clave privada local para firmar. | Firmar con la **IAM Credentials API** (`service_account_email` + `access_token`) otorgando `roles/iam.serviceAccountTokenCreator` a la Service Account de Cloud Run sobre sí misma. |
| **Borrador rechazado, fallido o abandonado en *staging*** | Contaminar el catálogo o acumular archivos temporales. | El Paso 1 nunca escribe en `product_images` ni en `products/`; todo vive bajo `drafts/{draft_id}/` en el bucket privado (`prodato-media-private-dev` / `prodato-media-private`). Los borradores se limpian explícitamente al aprobar/rechazar y una **GCS Lifecycle Rule de 30 días** sobre el prefijo `drafts/` garantiza el borrado automático de archivos expirados o abandonados. |
| **Ruido alfa residual (`alpha` entre `1` y `10`)** | El *trim* con `alpha.getbbox()` conserva casi todo el lienzo vacío y pueden verse halos sobre fondos oscuros. | Normalizar a `0` todo píxel con `alpha <= 10` (`ALPHA_NOISE_THRESHOLD`) antes de calcular `getbbox()`. |

---

## 4. Variables de entorno y modelo

- **Almacenamiento GCS (`app/core/config.py`):**
  - `APP_GCS_PUBLIC_BUCKET_NAME`
  - `APP_GCS_PRIVATE_BUCKET_NAME`
  - `APP_GCS_PUBLIC_BASE_URL`
  - `APP_GCS_SIGNED_URL_EXPIRE_SECONDS` (default: `600`)
- **Google GenAI / Vertex AI con ADC (`app/core/config.py`, sin prefijo `APP_` para coincidir con `google-genai`):**
  - `GOOGLE_GENAI_USE_ENTERPRISE` (default: `true`)
  - `GOOGLE_CLOUD_PROJECT`
  - `GOOGLE_CLOUD_LOCATION` (ej. `global`)
- **Modelos del pipeline de Gemini (`app/core/config.py`):**
  - `APP_GEMINI_CLASSIFIER_MODEL` (default: `gemini-decision-1` vía Google Decisions API para el Paso A)
  - `APP_GEMINI_IMAGE_MODEL` (default: `gemini-nano-banana-3` para el Paso B)
  - `APP_GEMINI_EXTRACTOR_MODEL` (default: `gemini-3.8-flash` con salida JSON estructurada para el Paso D: `nutrition_table` e `ingredients`)
- **Implementación de dominio y persistencia:**
  - Entidad de dominio y generador de claves: [`app/domain/product_image.py`](../app/domain/product_image.py)
  - Modelo ORM de imágenes publicadas: [`app/models/product_image.py`](../app/models/product_image.py)
  - Modelo ORM de cola de revisión (*staging*): [`app/models/product_image_draft.py`](../app/models/product_image_draft.py)
  - Pipeline detallado de IA y presets de cámara: [`docs/product-image-pipeline.md`](product-image-pipeline.md)
  - Despacho asíncrono y arquitectura API/Worker con dos entrypoints de Uvicorn: [`docs/cloud-tasks.md`](cloud-tasks.md)
