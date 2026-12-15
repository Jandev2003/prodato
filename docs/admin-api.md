# API de administración, autenticación y contratos (`/v1/admin`)

Este documento define el modelo de **autenticación y autorización** de **Prodato** y los
contratos HTTP del namespace administrativo **`/v1/admin/...`** para gestionar el catálogo
y operar la bandeja de revisión de borradores de imágenes y etiquetas
([`product_image_drafts`](../app/models/product_image_draft.py)).

Para el contrato público de consulta por código de barras consulta [README.md](../README.md).
Para el pipeline de IA y almacenamiento en GCS consulta
[product-image-pipeline.md](product-image-pipeline.md),
[product-images.md](product-images.md), [product-labels.md](product-labels.md) y
[cloud-tasks.md](cloud-tasks.md).

---

## 1. Modelo de autenticación y autorización

Prodato separa la seguridad en **tres superficies independientes**:

| Superficie | Rutas | Autenticación (MVP) | Notas |
| :--- | :--- | :--- | :--- |
| **Lectura pública** | `GET /v1/products/by-barcode/{barcode}` | Abierta (sin autenticación en el MVP) | Devuelve únicamente fichas con `status = 'verified'`. |
| **Administración e ingesta** | `/v1/admin/...` | **JWT de Firebase Auth** (`Authorization: Bearer <id_token>`) | Validado con `firebase-admin` en `AdminAuthDep` ([`app/api/deps.py`](../app/api/deps.py)). |
| **Worker interno** | `POST /internal/tasks/...` (`app.worker:app`) | Cloud Run privado + token OIDC de Cloud Tasks (`roles/run.invoker`) | Definido en [cloud-tasks.md](cloud-tasks.md). |

### 1.1 Verificación de JWT de Firebase Auth (`AdminAuthDep`)

- El cliente envía el ID token de Firebase Auth en el header `Authorization: Bearer <id_token>`.
- El backend verifica el token con `firebase_admin.auth.verify_id_token(token, check_revoked=True)`
  dentro de `asyncio.to_thread(...)` (la verificación hace I/O bloqueante cuando refresca
  certificados públicos o consulta revocación).
- **Autorización por rol (custom claims):** además de un token válido, `AdminAuthDep` exige
  un rol autorizado en los *custom claims* de Firebase Auth (p. ej. `role in {"admin", "reviewer"}`
  o claim booleano `admin: true`). Un usuario autenticado en Firebase sin rol administrativo
  recibe **`403 Forbidden`**.
- **Inicialización sin claves locales:** en Cloud Run y en desarrollo local con ADC
  (`gcloud auth application-default login`), `firebase_admin.initialize_app()` utiliza las
  credenciales ADC del proyecto configurado en `GOOGLE_CLOUD_PROJECT`.
- **Trazabilidad automática del operador (`uid`):**
  - El backend extrae `uid` (`sub`) del token verificado y lo guarda automáticamente en
    `products.updated_by` (`VARCHAR(128) NULL`) al crear o modificar un producto, y en
    `product_image_drafts.reviewed_by` (`VARCHAR(128) NULL`) al aprobar o rechazar un borrador.
  - Los clientes **nunca** envían `updated_by` ni `reviewed_by` en el body HTTP.

---

## 2. Ciclo de vida de `products.status` y visibilidad pública

Los valores cerrados de `products.status` viven en `ProductStatus`
([`app/domain/product.py`](../app/domain/product.py)):

| Estado | Significado | Visible en `GET /v1/products/by-barcode/{barcode}` |
| :--- | :--- | :--- |
| **`draft`** | Ficha recién creada o en edición (valor por defecto al crear). | **No** (responde `404 Not Found`). |
| **`verified`** | Ficha revisada y publicada para POS, inventarios y tiendas. | **Sí** (`200 OK`). |
| **`archived`** | Ficha descontinuada u oculta del catálogo público. | **No** (responde `404 Not Found`). |

Devolver `404 Not Found` tanto para códigos inexistentes como para productos en `draft` o
`archived` evita exponer borradores incompletos o filtrar la existencia de fichas internas.

---

## 3. Catálogos base (taxonomía y regulación)

| Método y ruta | Propósito | Respuesta |
| :--- | :--- | :--- |
| `GET /v1/admin/brands` | Listar/buscar marcas (`?q=&is_active=true&limit=50&offset=0`). | `200 OK` |
| `POST /v1/admin/brands` | Crear marca (`name`, `slug` opcional autogenerado). | `201 Created` / `409` |
| `PATCH /v1/admin/brands/{brand_id}` | Editar `name`, `slug` o `is_active`. | `200 OK` / `404` / `409` |
| `GET /v1/admin/categories` | Listar categorías (`?parent_id=&is_active=true`). | `200 OK` |
| `POST /v1/admin/categories` | Crear categoría (`name`, `slug`, `parent_id?`). | `201 Created` / `409` |
| `PATCH /v1/admin/categories/{category_id}` | Editar `name`, `slug`, `parent_id` o `is_active`. | `200 OK` / `404` / `409` |
| `GET /v1/admin/regulatory-warnings` | Listar catálogo maestro de sellos (`?country=PE&is_active=true`). | `200 OK` |

---

## 4. Gestión de productos (`/v1/admin/products`)

### 4.1 Endpoints principales

- **`GET /v1/admin/products`** (`200 OK`): listado paginado con filtros `q`, `barcode`
  (normalizado a GTIN-14), `status`, `brand_id`, `category_id`, `has_images`, `limit` y
  `offset`.
- **`GET /v1/admin/products/{product_id}`** (`200 OK` / `404`): ficha administrativa completa
  (incluye `status`, `updated_by`, `barcodes` con `id` e `is_primary`, `aliases`,
  `regulatory` por país, `images`, `label` y `source_images`).
- **`POST /v1/admin/products`** (`201 Created`): crea el producto junto con sus códigos de
  barras y aliases iniciales en una sola transacción atómica.

```json
{
  "name": "Gaseosa Inca Kola Original 500 ml",
  "short_name": "Inca Kola Orig 500 ml",
  "brand_id": "a317493a-7b3e-42f4-865c-c703b6b17d32",
  "category_id": "b7c42d91-5e1a-4c38-9a22-8f61d0a4e3b1",
  "net_content": {
    "value": 500,
    "unit": "ml"
  },
  "packaging": "pet_bottle",
  "status": "draft",
  "barcodes": ["7750182001059"],
  "aliases": [
    { "alias": "Inca Kola Personal", "country_code": "PE" }
  ]
}
```

Reglas de `POST /v1/admin/products`:
- `barcodes` requiere al menos un GTIN válido (8, 12, 13 o 14 dígitos); el backend normaliza a
  GTIN-14 y marca el primero como `is_primary = true`.
- Si algún GTIN normalizado ya pertenece a otro producto, responde **`409 Conflict`**.
- `status` es opcional y toma `draft` por defecto; `updated_by` se asigna desde el JWT.

- **`PATCH /v1/admin/products/{product_id}`** (`200 OK` / `404` / `422`): actualización parcial
  de `name`, `short_name`, `brand_id`, `category_id`, `net_content`, `packaging` y `status`.
  Actualiza automáticamente `updated_by` desde el JWT.

### 4.2 Subrecursos del producto

Operar los subrecursos de forma puntual evita sobrescribir colecciones completas por accidente:

- **Códigos de barras:**
  - `POST /v1/admin/products/{product_id}/barcodes` (`201 Created` / `409`):
    `{ "barcode": "7750182001059", "is_primary": false }`.
  - `PATCH /v1/admin/products/{product_id}/barcodes/{barcode_id}` (`200 OK`):
    `{ "is_primary": true }` (desmarca atómicamente el principal anterior).
  - `DELETE /v1/admin/products/{product_id}/barcodes/{barcode_id}` (`204 No Content` / `409`
    si es el único código del producto).
- **Sinónimos (`product_aliases`):**
  - `POST /v1/admin/products/{product_id}/aliases` (`201 Created` / `409`):
    `{ "alias": "Inca Kola Personal", "country_code": "PE" }`.
  - `DELETE /v1/admin/products/{product_id}/aliases/{alias_id}` (`204 No Content`).
- **Evaluación regulatoria por país (idempotente):**
  - `PUT /v1/admin/products/{product_id}/regulatory/{country_code}` (`200 OK`):
    ```json
    {
      "is_applicable": true,
      "warning_codes": ["high_sugar"]
    }
    ```
    Actualiza `product_country_compliance` y reemplaza los `product_warnings` de ese país
    en una misma transacción. Si `is_applicable` es `false`, exige `warning_codes: []` (`422`
    en caso contrario).
- **Etiqueta nutricional e ingredientes (`product_labels`):**
  - `PUT /v1/admin/products/{product_id}/label` (`200 OK`): recibe `ProductLabelData`
    ([product-labels.md](product-labels.md)), realiza *upsert* en `product_labels` y marca
    `extraction_metadata.manually_edited = true`.
- **Imágenes publicadas (`product_images`):**
  - `PATCH /v1/admin/products/{product_id}/images/{image_id}` (`200 OK`): actualiza
    `is_primary`, `display_order` o `alt_text` (desmarcando la principal anterior en la misma
    transacción cuando `is_primary: true`).
  - `DELETE /v1/admin/products/{product_id}/images/{image_id}` (`204 No Content`): elimina la
    fila y borra los objetos asociados en ambos buckets GCS (*best-effort* tras `commit`).

---

## 5. Ingesta y bandeja de revisión (`product_image_drafts`)

Alineado con [product-images.md](product-images.md),
[product-image-pipeline.md](product-image-pipeline.md) y [cloud-tasks.md](cloud-tasks.md):

### 5.1 Crear borrador e iniciar pipeline
- **`POST /v1/admin/products/{product_id}/image-drafts`** (`multipart/form-data`) → **`202 Accepted`**
- **Campos:**
  - `files`: de 1 a 4 imágenes (`image/png`, `image/jpeg`, `image/webp`).
  - `camera_preset` (opcional): override manual (`front_subtle_elevation`, `front_minimal`, `keep_original_angle`).
  - `extra_instructions` (opcional): notas puntuales para el Paso B.
- **Comportamiento:** valida bytes/MIME y normaliza EXIF en `asyncio.to_thread(...)`, sube
  las fotos a `drafts/{draft_id}/sources/{index}.{ext}` en el bucket privado de GCS, inserta
  el borrador con `status = 'pending'`, ejecuta `commit` y encola `draft_id` vía
  `ImageDraftTaskDispatcher`.
- **Respuesta (`202 Accepted`):**
  ```json
  {
    "id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
    "product_id": "a317493a-7b3e-42f4-865c-c703b6b17d32",
    "status": "pending",
    "created_at": "2026-12-15T16:00:00Z"
  }
  ```

### 5.2 Bandeja de revisión y detalle
- **`GET /v1/admin/image-drafts`** (`200 OK`): listado filtrable por `status` (por defecto
  `pending_review`), `product_id`, `limit` y `offset`. Devuelve metadatos resumidos del
  borrador y del producto sin firmar todas las fotos fuente en masa.
- **`GET /v1/admin/image-drafts/{draft_id}`** (`200 OK` / `404`): detalle para la pantalla
  de revisión humana:
  - Metadatos del borrador (`status`, `camera_preset`, `error_message`, `review_notes`,
    `expires_at`, `reviewed_at`, `reviewed_by`).
  - Resumen del producto (`name`, `net_content`, `packaging`, `warnings`) para validar el
    checklist humano de fidelidad.
  - **Signed URL V4 temporal** del maestro `generated.png` y de cada foto fuente en
    `source_images` (junto a `role`, `quality_score`, `has_nutrition_table`, `has_ingredients`).
  - `decision_payload` del Paso A (`generation_readiness`, `recommended_additional_views`) y
    `extracted_label` editable del Paso D.

### 5.3 Acciones del operador sobre un borrador
- **Agregar o reemplazar fotos fuente** (tras `needs_better_input` o para añadir vista `top`):
  - `POST /v1/admin/image-drafts/{draft_id}/sources` (`multipart/form-data`) → **`202 Accepted`**
  - Sube las nuevas fotos a `drafts/{draft_id}/sources/`, vuelve `status` a `pending`, hace
    `commit` y vuelve a encolar el borrador.
- **Regenerar con ajustes:**
  - `POST /v1/admin/image-drafts/{draft_id}/regenerate` → **`202 Accepted`**
  - Body JSON: `{ "camera_preset"?: "...", "extra_instructions"?: "...", "review_notes"?: "..." }`.
  - Vuelve `status` a `pending`, limpia `error_message`, hace `commit` y re-encola.
- **Aprobar y publicar:**
  - `POST /v1/admin/image-drafts/{draft_id}/approve` → **`201 Created`** (o **`409 Conflict`**
    si `status != 'pending_review'` o si el borrador expiró).
  - Body JSON (campos opcionales):
    ```json
    {
      "is_primary": true,
      "alt_text": "Botella de Inca Kola de 500 ml",
      "save_label": true,
      "label_override": null,
      "review_notes": "Aprobado sin observaciones"
    }
    ```
  - Genera `web.webp` y `thumb.webp` (Paso 2 de Pillow), copia maestro y fotos fuente en GCS
    privado, sube las variantes WebP al bucket público, persiste `product_images`,
    `product_source_images` y `product_labels` (cuando `save_label` es `true` y existe
    `label_override` o `extracted_label`), marca el borrador `approved` con `reviewed_at` y
    `reviewed_by` (desde el JWT), y limpia `drafts/{draft_id}/` *best-effort*.
- **Rechazar / descartar:**
  - `POST /v1/admin/image-drafts/{draft_id}/reject` → **`200 OK`**
  - Body JSON: `{ "review_notes"?: "Motivo del rechazo" }`.
  - Marca el borrador `rejected`, registra `reviewed_at` y `reviewed_by` (desde el JWT) y
    ejecuta limpieza *best-effort* de `drafts/{draft_id}/`.

---

## 6. Códigos HTTP de error estándar

| Código | Cuándo se devuelve |
| :--- | :--- |
| **`401 Unauthorized`** | Falta header `Authorization: Bearer`, token malformado, expirado o revocado en Firebase Auth. |
| **`403 Forbidden`** | Token válido de Firebase Auth, pero sin el claim/rol administrativo requerido. |
| **`404 Not Found`** | Recurso inexistente (o producto en `draft`/`archived` en el endpoint público). |
| **`409 Conflict`** | Conflicto de estado o unicidad (GTIN/slug duplicado, aprobar un draft fuera de `pending_review`, borrar el último barcode). |
| **`422 Unprocessable Entity`** | Error de validación de payload, GTIN inválido, MIME/tamaño no permitido o combinación inválida de campos. |
