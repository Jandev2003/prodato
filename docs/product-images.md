# Arquitectura y procesamiento de imágenes de productos

Este documento define cómo **Prodato** almacena, procesa y expone las imágenes de
los productos del catálogo usando **Google Cloud Storage (GCS)** con dos buckets
(privado y público), procesamiento de variantes **WebP** con **Pillow**, y
generación de fotografías de estudio con fondo transparente mediante la **API de
Google Gemini (`Nano Banana 3`)**.

Para el detalle del pipeline de clasificación multimodal, extracción de etiqueta
(`nutrition_table` e `ingredients`), presets de cámara y generación con IA, consulta
[product-image-pipeline.md](product-image-pipeline.md).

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
| **Bucket privado** (`APP_GCS_PRIVATE_BUCKET_NAME`) | Privado (*Uniform Bucket-Level Access*) | `products/{product_id}/{image_id}/original.{ext}` (`png`, `jpg` o `webp`) | Acceso exclusivo vía backend o mediante **Signed URL V4 temporal** (`APP_GCS_SIGNED_URL_EXPIRE_SECONDS`, por defecto `600` s). |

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

---

## 2. Flujo de generación con Gemini API (Nano Banana 3) y persistencia

La generación de la fotografía de estudio con fondo transparente mediante la
**API de Google Gemini** (`gemini-nano-banana-3` con transparencia alfa nativa en
`PNG` `2K`, precedido por el selector multimodal con **Google Decisions API**
`gemini-decision-1` y acompañado por la extracción de `nutrition_table` e `ingredients`
con **Gemini Flash** definidos en [product-image-pipeline.md](product-image-pipeline.md))
se separa de la persistencia definitiva en el catálogo para evitar guardar resultados
defectuosos en producción.

```mermaid
sequenceDiagram
    actor Editor as Operador / Panel Admin
    participant API as Prodato API (FastAPI)
    participant Gemini as Gemini API (Decisions + Nano Banana 3 + Flash)
    participant GCSPriv as GCS Bucket Privado
    participant GCSPub as GCS Bucket Público
    participant DB as PostgreSQL

    Note over Editor,Gemini: Paso 1 — Selección, generación de estudio, extracción de etiqueta y vista previa
    Editor->>API: Sube 1 a 4 fotos del producto (multipart/form-data)
    API->>Gemini: Paso A: Decisions API (gemini-decision-1: roles, calidad, presets, has_nutrition_table, has_ingredients)
    Gemini-->>API: Probabilidades calibradas (0 tokens de salida)
    par Rama visual (Paso B + Paso C)
        API->>Gemini: Paso B: Nano Banana 3 (front + top opcional, 2K, background="transparent", PNG)
        Gemini-->>API: PNG RGBA con fondo transparente
        API->>API: Paso C: Limpieza de ruido alfa (alpha <= 10) en Pillow
    and Rama de etiqueta (Paso D, solo si extraction_indices no está vacío)
        API->>Gemini: Paso D: Gemini Flash (fotos deduplicadas, JSON estructurado: nutrition_table e ingredients)
        Gemini-->>API: JSON estructurado de tabla nutricional e ingredientes
    end
    API-->>Editor: Devuelve vista previa (fondo claro/oscuro) + borrador de etiqueta para aprobación

    Note over Editor,DB: Paso 2 — Procesamiento y persistencia aprobada
    Editor->>API: Confirma imagen definitiva y datos de etiqueta aprobados
    API->>API: Pillow en asyncio.to_thread (validación, EXIF, limpieza alfa, trim, web.webp y thumb.webp)
    API->>GCSPriv: Sube original.{ext} (maestro + fotos fuente de etiqueta si aplica)
    API->>GCSPub: Sube web.webp y thumb.webp (Cache-Control: immutable)
    API->>DB: Transacción: actualiza is_primary previo, inserta product_images y guarda nutrition_table/ingredients
    alt Falla el commit en PostgreSQL
        API->>GCSPriv: Limpieza best-effort de original.{ext}
        API->>GCSPub: Limpieza best-effort de web.webp y thumb.webp
        API-->>Editor: Error controlado sin dejar registros corruptos
    else Éxito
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

### 2.2 Procesamiento en el backend con Pillow

Todo el procesamiento con Pillow es *CPU-bound* y debe ejecutarse en
`asyncio.to_thread(...)` para no bloquear el *event loop* de FastAPI:

1. **Validación estricta de entrada:**
   - Limitar el peso máximo de subida (ej. `10–15 MB`) y configurar `Image.MAX_IMAGE_PIXELS` para prevenir *decompression bombs*.
   - Inspeccionar los bytes reales con Pillow en lugar de confiar en la extensión o el header `Content-Type`.
   - Admitir `image/png`, `image/jpeg` y `image/webp`.
2. **Normalización EXIF:**
   - Aplicar `ImageOps.exif_transpose(img)` antes de medir dimensiones o generar variantes para evitar fotos rotadas desde celulares.
3. **Limpieza de ruido alfa y detección real de transparencia (`has_transparency`):**
   - No basta comprobar `img.mode == "RGBA"`. Tras convertir modos con alfa/paleta a `RGBA`, poner en `0` los píxeles residuales casi invisibles (`alpha <= 10`, `ALPHA_NOISE_THRESHOLD = 10`) que suelen dejar los modelos generativos en las esquinas, y verificar el canal alfa real (`alpha.getextrema()[0] < 255`).
4. **Normalización del encuadre (*trim* en imágenes transparentes):**
   - Cuando `has_transparency = True`, recortar el exceso de margen transparente usando `alpha.getbbox()` sobre el canal alfa ya limpio y aplicar un padding uniforme pequeño (`2–4%`) para mantener proporciones homogéneas entre productos.
5. **Generación de variantes WebP:**
   - `web.webp`: máximo `1200×1200 px`, `quality=82`, preservando `RGBA` si tiene transparencia.
   - `thumb.webp`: máximo `400×400 px`, `quality=80`, preservando `RGBA` si tiene transparencia.

---

## 3. Casos borde y operación

| Caso borde | Riesgo | Estrategia |
| :--- | :--- | :--- |
| **Falla el `INSERT` en PostgreSQL tras subir a GCS** | Quedan 3 objetos huérfanos en ambos buckets. | Ejecutar limpieza *best-effort* de `original`, `web.webp` y `thumb.webp` en el bloque `except`. |
| **Reemplazo de imagen principal (`is_primary = True`)** | Violación del índice único parcial `uq_product_images_primary_per_product`. | Dentro de la misma transacción: desmarcar la principal actual (`SET is_primary = FALSE`) antes de insertar o promover la nueva. |
| **Eliminación de imagen o producto (`ON DELETE CASCADE`)** | PostgreSQL elimina las filas pero GCS conserva los archivos. | Recolectar primero todas las claves afectadas (`original_object_key`, `webp_object_key`, `thumb_object_key`) y borrarlas en ambos buckets tras el `commit`. |
| **Signed URLs V4 en Cloud Run** | Las credenciales ADC del servidor de metadatos no tienen clave privada local para firmar. | Firmar con la **IAM Credentials API** (`service_account_email` + `access_token`) otorgando `roles/iam.serviceAccountTokenCreator` a la Service Account de Cloud Run sobre sí misma. |
| **Imagen rechazada en el Paso 1 (Nano Banana 3)** | Contaminar el catálogo o acumular archivos temporales. | El Paso 1 no escribe en `product_images` ni en los prefijos definitivos; si se apoya en almacenamiento temporal, aplicar una *GCS Lifecycle Rule* de borrado automático a 24 h. |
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
  - Modelo ORM SQLAlchemy: [`app/models/product_image.py`](../app/models/product_image.py)
  - Pipeline detallado de IA y presets de cámara: [`docs/product-image-pipeline.md`](product-image-pipeline.md)
