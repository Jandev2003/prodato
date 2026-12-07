# Arquitectura y procesamiento de imágenes de productos

Este documento define cómo **Prodato** almacena, procesa y expone las imágenes de
los productos del catálogo usando **Google Cloud Storage (GCS)** con dos buckets
(privado y público), procesamiento de variantes **WebP** con **Pillow**, y
generación de fondo transparente mediante la **API de OpenAI**.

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

## 2. Flujo de generación con OpenAI API y persistencia

La generación del recorte con fondo transparente mediante la **API de OpenAI**
(`images.edit` con `background="transparent"` y `output_format="png"`) se separa
de la persistencia definitiva en el catálogo para evitar guardar resultados
defectuosos en producción.

```mermaid
sequenceDiagram
    actor Editor as Operador / Panel Admin
    participant API as Prodato API (FastAPI)
    participant OpenAI as OpenAI Images API
    participant GCSPriv as GCS Bucket Privado
    participant GCSPub as GCS Bucket Público
    participant DB as PostgreSQL

    Note over Editor,OpenAI: Paso 1 — Generación de recorte y vista previa
    Editor->>API: Sube foto original del producto (multipart/form-data)
    API->>OpenAI: images.edit(model=APP_OPENAI_IMAGE_MODEL, background="transparent", output_format="png")
    OpenAI-->>API: PNG con fondo transparente
    API-->>Editor: Devuelve vista previa para aprobación

    Note over Editor,DB: Paso 2 — Procesamiento y persistencia aprobada
    Editor->>API: Confirma / sube imagen definitiva del producto
    API->>API: Pillow en asyncio.to_thread (validación, EXIF, alfa real, trim, web.webp y thumb.webp)
    API->>GCSPriv: Sube original.{ext}
    API->>GCSPub: Sube web.webp y thumb.webp (Cache-Control: immutable)
    API->>DB: Transacción: actualiza is_primary previo (si aplica) e inserta product_images
    alt Falla el commit en PostgreSQL
        API->>GCSPriv: Limpieza best-effort de original.{ext}
        API->>GCSPub: Limpieza best-effort de web.webp y thumb.webp
        API-->>Editor: Error controlado sin dejar registros corruptos
    else Éxito
        API-->>Editor: 201 Created con metadatos y URLs públicas (thumb y web)
    end
```

### 2.1 Parámetros recomendados para la API de OpenAI

- **Cliente:** `openai.AsyncOpenAI` autenticado con `APP_OPENAI_API_KEY`.
- **Endpoint:** `client.images.edit(...)` usando `model=settings.OPENAI_IMAGE_MODEL` (por defecto `gpt-image-1.5`).
- **Opciones clave:**
  - `background="transparent"` para solicitar canal alfa real.
  - `output_format="png"` para preservar calidad *lossless* y transparencia.
  - `input_fidelity="high"` para conservar fielmente textos, marca, contenido neto y sellos regulatorios del envase original.
  - `quality="high"` para el activo maestro que se archivará en el bucket privado.

### 2.2 Procesamiento en el backend con Pillow

Todo el procesamiento con Pillow es *CPU-bound* y debe ejecutarse en
`asyncio.to_thread(...)` para no bloquear el *event loop* de FastAPI:

1. **Validación estricta de entrada:**
   - Limitar el peso máximo de subida (ej. `10–15 MB`) y configurar `Image.MAX_IMAGE_PIXELS` para prevenir *decompression bombs*.
   - Inspeccionar los bytes reales con Pillow en lugar de confiar en la extensión o el header `Content-Type`.
   - Admitir `image/png`, `image/jpeg` y `image/webp`.
2. **Normalización EXIF:**
   - Aplicar `ImageOps.exif_transpose(img)` antes de medir dimensiones o generar variantes para evitar fotos rotadas desde celulares.
3. **Detección real de transparencia (`has_transparency`):**
   - No basta comprobar `img.mode == "RGBA"`. Se debe verificar el canal alfa real (`alpha.getextrema()[0] < 255` tras convertir modos con alfa/paleta a `RGBA`).
4. **Normalización del encuadre (*trim* en imágenes transparentes):**
   - Cuando `has_transparency = True`, recortar el exceso de margen transparente usando `alpha.getbbox()` y aplicar un padding uniforme pequeño (`2–4%`) para mantener proporciones homogéneas entre productos.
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
| **Recorte rechazado en el Paso 1 (OpenAI)** | Contaminar el catálogo o acumular archivos temporales. | El Paso 1 no escribe en `product_images` ni en los prefijos definitivos; si se apoya en almacenamiento temporal, aplicar una *GCS Lifecycle Rule* de borrado automático a 24 h. |

---

## 4. Variables de entorno y modelo

- **Configuración (`app/core/config.py`):**
  - `APP_GCS_PUBLIC_BUCKET_NAME`
  - `APP_GCS_PRIVATE_BUCKET_NAME`
  - `APP_GCS_PUBLIC_BASE_URL`
  - `APP_GCS_SIGNED_URL_EXPIRE_SECONDS` (default: `600`)
  - `APP_OPENAI_API_KEY`
  - `APP_OPENAI_IMAGE_MODEL` (default: `gpt-image-1.5`)
- **Implementación de dominio y persistencia:**
  - Entidad de dominio y generador de claves: [`app/domain/product_image.py`](../app/domain/product_image.py)
  - Modelo ORM SQLAlchemy: [`app/models/product_image.py`](../app/models/product_image.py)
