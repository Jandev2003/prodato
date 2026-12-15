# Prodato

API para consultar información de productos a partir de su código de barras, desarrollada con **FastAPI**.

Prodato busca facilitar el registro de productos en sistemas de ventas, inventarios y tiendas virtuales: una consulta
devuelve el nombre, la marca, el contenido, el tipo de envase y las imágenes disponibles.

**Estado:** MVP en desarrollo. Los endpoints y el modelo de datos descritos a continuación constituyen el contrato
propuesto.

## Documentación

- [Validación y normalización de códigos de barras](docs/barcode.md).
- [Estandarización de nombres de productos](docs/product-naming.md).
- [API de administración, autenticación Firebase Auth y contratos (`/v1/admin`)](docs/admin-api.md).
- [Arquitectura y procesamiento de imágenes](docs/product-images.md).
- [Pipeline de generación de imágenes y captura de etiqueta con IA](docs/product-image-pipeline.md).
- [Esquemas y contrato de datos de etiquetas (`product_labels`)](docs/product-labels.md).
- [Google Cloud Tasks y arquitectura API/Worker](docs/cloud-tasks.md).
- [Diagrama entidad-relación de la base de datos (Draw.io)](docs/database-erd.drawio).

## Alcance inicial

- Consulta de productos por código de barras EAN/UPC.
- Catálogo inicial enfocado en productos comercializados en Perú.
- Información de la presentación exacta: por ejemplo, una botella de 500 ml.
- Imágenes del producto optimizadas en WebP (variantes `thumb` y `web` con dimensiones y bandera de transparencia).

Cada presentación se registra por separado. Una botella de 500 ml y otra de 1,5 L son registros distintos.

El catálogo contiene información compartida del producto. El precio de venta y el stock los administra cada tienda en su
propio sistema.

## Contrato de consulta

```http
GET /v1/products/by-barcode/{barcode}?country=PE
```

El parámetro `country` (código ISO 3166-1 alpha-2) es opcional y toma `PE` por defecto para resolver la información regulatoria del país.

Ejemplo de llamada local, una vez implementada la ruta:

```bash
curl "http://127.0.0.1:8000/v1/products/by-barcode/1234567890128?country=PE"
```

Respuesta ilustrativa con HTTP `200 OK`:

```json
{
  "id": "a317493a-7b3e-42f4-865c-c703b6b17d32",
  "barcodes": [
    "01234567890128",
    "07750182001059"
  ],
  "name": "Gaseosa Inca Kola Original 500 ml",
  "short_name": "Inca Kola Orig 500 ml",
  "aliases": [
    "Inca Kola 500 ml",
    "Inca Kola Personal"
  ],
  "brand": "Inca Kola",
  "category": "Gaseosas",
  "net_content": {
    "value": 500,
    "unit": "ml"
  },
  "packaging": "pet_bottle",
  "regulatory": {
    "country_code": "PE",
    "is_applicable": true,
    "warnings": [
      {
        "code": "high_sugar",
        "category": "octagon",
        "label_text": "ALTO EN AZÚCAR"
      }
    ]
  },
  "images": [
    {
      "id": "b7c42d91-5e1a-4c38-9a22-8f61d0a4e3b1",
      "is_primary": true,
      "alt_text": "Botella de Inca Kola de 500 ml",
      "has_transparency": true,
      "variants": {
        "thumb": {
          "url": "https://cdn.example.com/products/a317493a-7b3e-42f4-865c-c703b6b17d32/b7c42d91-5e1a-4c38-9a22-8f61d0a4e3b1/thumb.webp",
          "width": 400,
          "height": 400
        },
        "web": {
          "url": "https://cdn.example.com/products/a317493a-7b3e-42f4-865c-c703b6b17d32/b7c42d91-5e1a-4c38-9a22-8f61d0a4e3b1/web.webp",
          "width": 1200,
          "height": 1200
        }
      }
    }
  ],
  "status": "verified",
  "updated_at": "2026-11-25T16:30:00Z"
}
```

Los códigos y la imagen del ejemplo no representan una ficha real del catálogo ni vinculan esos códigos con Inca Kola.

### Reglas del contrato

- Los códigos se reciben como texto, conservando los ceros iniciales.
- Se admiten GTIN de 8, 12, 13 o 14 dígitos, con validación de longitud y dígito de control.
- Antes de guardar o buscar, se normalizan a 14 dígitos completando con ceros a la izquierda. La respuesta devuelve esa
  representación canónica en `barcodes`.
- `id` identifica el registro interno; `barcodes` devuelve todos los códigos GTIN-14 asociados a la presentación, donde el primer elemento (`barcodes[0]`) es siempre el código principal.
- Los datos desconocidos se devuelven como `null` (por ejemplo, `short_name`, `brand`, `category`, `net_content` o `packaging`).
- `short_name` es una versión abreviada opcional (máx. 40 caracteres) pensada para tickets térmicos y pantallas POS; si es `null`, el cliente puede usar `name`.
- `aliases` devuelve los sinónimos de búsqueda aplicables (globales y los asociados al `country` consultado); si no hay aliases registrados, devuelve `[]`.
- `regulatory` devuelve `null` si el producto aún no fue evaluado en el país solicitado. Si ya fue evaluado:
  - `is_applicable: false` y `warnings: []` indican que no aplica regulación nutricional (p. ej., artículos de limpieza o aseo).
  - `is_applicable: true` indica un alimento o bebida evaluado (`warnings: []` si está libre de sellos, o la lista de sellos activos con `code`, `category` —como `octagon`, `legend` o `traffic_light`— y `label_text`).
- Si no hay imágenes, `images` es `[]`. Cada elemento devuelve `id`, `is_primary`, `alt_text`, `has_transparency` y las variantes públicas en WebP (`thumb` y `web`) con `url`, `width` y `height`. Cuando existe una imagen principal (`is_primary: true`), aparece en primer lugar. El archivo maestro de alta calidad se mantiene en un bucket privado de GCS (ver [arquitectura de imágenes](docs/product-images.md)).
- `net_content.unit` utiliza valores como `ml`, `l`, `g`, `kg` o `unit`.
- `packaging` utiliza valores como `pet_bottle`, `glass_bottle`, `can` o `bag`.
- `status` indica el estado de verificación de la ficha. El endpoint público solo devuelve fichas con `status: "verified"` (las fichas en `draft` o `archived` responden `404`).
- Las fechas se devuelven en ISO 8601 con zona horaria UTC.

### Respuestas previstas

| Código HTTP | Significado                                   |
|-------------|-----------------------------------------------|
| `200`       | Producto encontrado                           |
| `404`       | No existe una ficha para el código consultado |
| `422`       | El código recibido no supera la validación    |

## Ejecución local

Ejecuta los siguientes comandos desde la raíz del repositorio. La API se ejecuta con uv y PostgreSQL se inicia
con Docker Compose.

### Requisitos

- Python 3.14 o superior.
- uv instalado.
- Docker y Docker Compose disponibles, con el servicio Docker iniciado.

Si ya tienes PostgreSQL accesible y una base de datos creada, puedes omitir el paso de Docker Compose y ajustar
`APP_DATABASE_URL` a tu conexión.

### 1. Instalar dependencias

```bash
uv sync --locked
```

Este comando crea el entorno virtual `.venv` e instala las versiones registradas en `uv.lock`.

### 2. Configurar la conexión

Copia [`.env.example`](.env.example) a `.env.dev` en la raíz del proyecto:

```bash
cp .env.example .env.dev
```

El archivo incluye las credenciales de desarrollo del PostgreSQL definido en [`compose.yaml`](compose.yaml):

```dotenv
APP_DATABASE_URL=postgresql+asyncpg://prodato:prodato@127.0.0.1:5432/prodato_dev
```

La aplicación carga `.env.dev` por defecto. Las variables de configuración propias utilizan el prefijo `APP_`.
Puedes ajustar `APP_DATABASE_URL`, `APP_DEBUG`, `APP_ALLOWED_ORIGINS`, los buckets de GCS (`APP_GCS_*`), los modelos de Gemini (`APP_GEMINI_*`), el despachador de tareas (`APP_TASK_DISPATCHER`, `APP_WORKER_BASE_URL`, `APP_CLOUD_TASKS_*`) y las variables estándar de Google GenAI sin prefijo para Vertex AI con ADC (`GOOGLE_GENAI_USE_ENTERPRISE`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`) en ese archivo según tu entorno.

### 3. Iniciar PostgreSQL

```bash
docker compose up -d --wait postgres
```

Compose crea la base de datos `prodato_dev` y espera a que PostgreSQL esté listo para aceptar conexiones en
`127.0.0.1:5432`.

Si el puerto 5432 está ocupado, puedes utilizar otro:

```bash
POSTGRES_PORT=5433 docker compose up -d --wait postgres
```

En ese caso, cambia también el puerto de `APP_DATABASE_URL` a `5433` en `.env.dev`.

### 4. Aplicar migraciones

```bash
uv run alembic upgrade head
```

Este comando aplica las migraciones disponibles. No carga productos de ejemplo.

### 5. Iniciar el servidor

```bash
uv run uvicorn app.main:app --reload
```

La API estará disponible en `http://127.0.0.1:8000`. La opción `--reload` reinicia el servidor cuando cambias el código
y se utiliza durante el desarrollo.

Para comprobar que responde, ejecuta en otra terminal:

```bash
curl http://127.0.0.1:8000/
```

La respuesta esperada es `{"message":"Welcome to the API!!!"}`. La documentación está disponible en:

| Recurso      | Dirección                          |
|--------------|------------------------------------|
| Swagger UI   | http://127.0.0.1:8000/docs         |
| ReDoc        | http://127.0.0.1:8000/redoc        |
| OpenAPI JSON | http://127.0.0.1:8000/openapi.json |

### 6. Detener el entorno

Detén Uvicorn con `Ctrl+C` en la terminal donde se está ejecutando y detén PostgreSQL con:

```bash
docker compose stop postgres
```

## Desarrollo de migraciones

Después de modificar los modelos:

```bash
uv run alembic revision --autogenerate -m "describe_schema_change"
```

Revisa la migración generada antes de aplicarla:

```bash
uv run alembic upgrade head
```

Para que Alembic detecte las tablas, los módulos de los modelos deben estar importados cuando se configura
`target_metadata` en `alembic/env.py`.

## Documentación de referencia

- [FastAPI](https://fastapi.tiangolo.com/)
- [SQLAlchemy](https://docs.sqlalchemy.org/en/20/)
- [Alembic](https://alembic.sqlalchemy.org/en/latest/)
- [uv](https://docs.astral.sh/uv/guides/projects/)
- [Representación de GTIN — GS1](https://support.gs1.org/support/solutions/articles/43000734355-what-is-the-required-format-of-gtin-in-gs1-edi-standards-)
