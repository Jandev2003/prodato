# Google Cloud Tasks en Prodato

Este documento describe el rol de **Google Cloud Tasks** como despachador asíncrono (cola HTTP)
entre el endpoint de ingesta y el pipeline de procesamiento de imágenes y extracción de etiquetas
con IA definido en [product-image-pipeline.md](product-image-pipeline.md) y
[product-images.md](product-images.md).

En la arquitectura actual ya existe el estado persistido en
[`ProductImageDraft`](../app/models/product_image_draft.py) (`pending` → `processing` →
`pending_review`) y el despliegue orientado a **Cloud Run**, **GCS** y **Vertex AI**. Cloud Tasks
cubre la ejecución asíncrona y controlada sin necesidad de operar infraestructura adicional como
Redis o Celery.

---

## 1. El problema que resuelve en Prodato

Ejecutar los **Pasos A → B → C → D** (`gemini-decision-1` + `gemini-nano-banana-3` + Pillow +
`gemini-3.8-flash`) dentro de la misma petición HTTP de subida presenta tres problemas críticos:

- **Latencia y *timeouts* HTTP:** el operador queda bloqueado entre 15 y 45+ segundos esperando la
  generación 2K y la extracción estructurada.
- **Riesgo de `BackgroundTasks` de FastAPI en Cloud Run:** al responder `202 Accepted` con
  asignación de CPU por petición (*request-based*), Cloud Run puede reducir la CPU o terminar la
  instancia antes de finalizar el pipeline, dejando borradores atascados en `pending` o
  `processing`.
- **Falta de control de cuotas y reintentos:** sin una cola intermedia no existe regulación de
  concurrencia ni reintentos automáticos con *exponential backoff* ante errores transitorios
  (`429`/`503`) de Vertex AI.

Con **Cloud Tasks**, cada tarea se despacha como una petición HTTP hacia el servicio (manteniendo
la CPU activa en Cloud Run durante toda la ejecución), con reintentos automáticos y límites de
tasa configurables.

---

## 2. Cómo encaja en el flujo del pipeline

```mermaid
flowchart LR
    Op["Operador / Ingesta"] -->|"1. POST fotos (1-4)"| API["Prodato API (FastAPI)"]
    API -->|"2. Valida + EXIF -> GCS privado<br/>+ INSERT draft (pending)"| Store["GCS Privado + PostgreSQL"]
    API -->|"3. Encola {draft_id}<br/>(tras commit)"| CT["Cloud Tasks<br/>(rate limit + retry)"]
    API -->|"4. 202 Accepted"| Op
    CT -->|"5. POST OIDC<br/>/internal/tasks/process-image-draft"| Worker["Prodato Worker (Cloud Run)"]
    Worker -->|"6. Pasos A -> B+C // D<br/>-> pending_review"| Store
```

### Paso a paso

1. **Endpoint de ingesta (`POST /v1/products/{product_id}/image-drafts`):**
   - Valida bytes/MIME y normaliza EXIF con Pillow en `asyncio.to_thread(...)`.
   - Sube las fotos fuente a `drafts/{draft_id}/sources/{index}.{ext}` en el bucket privado de GCS.
   - Crea la fila en `product_image_drafts` con `status = 'pending'` y ejecuta **`commit`** en
     PostgreSQL.
   - Encola una tarea en Cloud Tasks pasando **únicamente `{"draft_id": "..."}`** (nunca los bytes
     de las fotos) y responde **`202 Accepted`** de inmediato.
2. **Endpoint worker (`POST /internal/tasks/process-image-draft`):**
   - **Idempotencia (entrega *at-least-once*):** actualiza atómicamente `pending` → `processing`
     (`WHERE id = :id AND status IN ('pending', 'failed')`). Si el borrador ya se encuentra en
     `pending_review`, `needs_better_input` o `approved`, responde `200 OK` y evita reprocesarlo.
   - Ejecuta el **Paso A** (`gemini-decision-1`). Si el resultado es `needs_better_input`,
     actualiza PostgreSQL y responde `200 OK` para no reintentar.
   - Si el resultado es `ready` o `ready_with_fallback`, ejecuta en paralelo el **Paso B + Paso C**
     (`gemini-nano-banana-3` + limpieza de canal alfa y *trim* con Pillow →
     `drafts/{draft_id}/generated.png`) y el **Paso D** (`gemini-3.8-flash`, solo cuando
     `extraction_indices` no está vacío).
   - Actualiza el borrador a `status = 'pending_review'` y responde `200 OK`.
3. **Reintentos y manejo de fallos:**
   - **Errores transitorios** (`429`, `503`, *timeouts* de Vertex AI o GCS): responder `503` para
     que Cloud Tasks reintente con *exponential backoff*.
   - **Errores definitivos o último intento agotado** (header `X-CloudTasks-TaskRetryCount`):
     marcar el borrador como `status = 'failed'` registrando `error_message` y responder `200 OK`
     para detener los reintentos.

---

## 3. Otros usos recomendados vs. servicios alternativos de GCP

| Caso en Prodato | ¿Cloud Tasks? | Servicio recomendado |
| :--- | :--- | :--- |
| Procesar un borrador nuevo (Pasos A–D) | **Sí** | **Cloud Tasks** (cola con `max_concurrent_dispatches` y `max_dispatches_per_second` acordes a la cuota de Vertex AI). |
| Regenerar un borrador rechazado (con otro `camera_preset` o notas) | **Sí** | **Cloud Tasks** (reutiliza el mismo endpoint worker tras volver el borrador a `pending`). |
| Limpieza de objetos GCS si falla el borrado *best-effort* al eliminar un producto o imagen (ver [product-images.md](product-images.md)) | **Sí** | **Cloud Tasks** como red de seguridad para evitar objetos huérfanos en ambos buckets. |
| Marcar filas expiradas en `product_image_drafts` (`status = 'expired'` a los 30 días) | No | **Cloud Scheduler** (cron diario contra un endpoint interno o Cloud Run Job). |
| Lotes masivos con **Gemini Batch API** (cientos o miles de SKUs) | Parcial | **Cloud Run Jobs** + **Cloud Scheduler** para enviar y recoger el lote (o una Cloud Task con `schedule_time` para consultar el estado del job). |
| Eventos futuros 1-a-muchos (ej. notificar varios consumidores al verificar un SKU) | No | **Pub/Sub** (Cloud Tasks está orientado a invocación explícita 1-a-1). |

---

## 4. Decisiones clave de implementación

1. **Misma imagen Docker, dos servicios en Cloud Run y dos entrypoints de Uvicorn:**
   Se construye una sola imagen a partir del [`Dockerfile`](../Dockerfile) (compartiendo modelos
   ORM, configuración, clientes de GCS/Gemini y Pillow) y se despliega como dos servicios
   independientes en Cloud Run mediante **dos entrypoints de Uvicorn**:
   - **`prodato-api` (`app.main:app`):** servicio público que atiende a los clientes (POS,
     inventarios, tiendas y panel admin). Incluye `CORSMiddleware`, `/`, `/health` y los routers
     `/v1/...`. Usa el `CMD` por defecto del [`Dockerfile`](../Dockerfile).
   - **`prodato-worker` (`app.worker:app`):** servicio privado en Cloud Run
     (`--no-allow-unauthenticated`) dedicado exclusivamente a procesar tareas de Cloud Tasks con
     acceso restringido por IAM (`roles/run.invoker` para la Service Account de Cloud Tasks).
     Reutiliza la configuración de logging y el `lifespan` compartido (`dispose_engine()`),
     **sin `CORSMiddleware`** y con documentación OpenAPI deshabilitada fuera de `dev`, montando
     únicamente `GET /health` (liveness sin consultar PostgreSQL) y los endpoints internos
     `/internal/tasks/...`. Así la carga de Pillow y Gemini nunca degrada la latencia de
     `GET /v1/products/by-barcode/{barcode}` y el worker escala a `0` cuando no hay tareas.

   | Aspecto | `prodato-api` | `prodato-worker` |
   | :--- | :--- | :--- |
   | **Entrypoint Uvicorn** | `app.main:app` | `app.worker:app` |
   | **Acceso Cloud Run** | Público (auth propia de la API) | Privado (`--no-allow-unauthenticated` + IAM `roles/run.invoker`) |
   | **Rutas expuestas** | `/`, `/health`, `/v1/...` | `/health`, `/internal/tasks/...` |
   | **Perfil de recursos** | Menor RAM/CPU, alta concurrencia, timeout corto | Mayor RAM/CPU para Pillow, baja concurrencia, timeout largo (10–15 min) |

   **Parametrización de `PORT` y comando en Cloud Run:**
   El [`Dockerfile`](../Dockerfile) parametriza el puerto mediante la variable de entorno `PORT`
   (por defecto `8000` en local; inyectada automáticamente por Cloud Run en despliegue) y usa
   `exec` para que Uvicorn reciba `SIGTERM` directamente como PID 1:
   - **`prodato-api`:** ejecuta el `CMD` por defecto (`app.main:app` en `${PORT:-8000}`).
   - **`prodato-worker`:** despliega la misma imagen sobrescribiendo el comando en Cloud Run:

   ```bash
   --command=sh --args=-c,'exec uvicorn app.worker:app --host 0.0.0.0 --port ${PORT:-8000}'
   ```

   En desarrollo local (una vez implementado `app/worker.py`), ambos servicios pueden levantarse en
   paralelo en puertos distintos:

   ```bash
   uv run uvicorn app.main:app --reload --port 8000
   uv run uvicorn app.worker:app --reload --port 8001
   ```
2. **Encolar siempre después del `commit`:** crear la tarea antes de confirmar la transacción en
   PostgreSQL puede hacer que el worker reciba la petición antes de que el `draft_id` sea visible
   en base de datos.
3. **Desacoplar el desarrollo local mediante una interfaz:** definir un `Protocol` (p. ej.
   `ImageDraftTaskDispatcher`) con dos implementaciones:
   - `prod`: cliente `google-cloud-tasks` apuntando a la cola configurada en
     [`app/core/config.py`](../app/core/config.py) y a la URL privada de `prodato-worker`.
   - `dev` / `test`: ejecutor local en segundo plano o síncrono para pruebas, sin depender de GCP
     ni de emuladores locales.
4. **Timeouts:** Cloud Tasks soporta un `dispatch_deadline` de hasta **30 minutos** en targets HTTP
   (10 minutos por defecto), margen suficiente para la generación 2K, post-procesamiento con Pillow
   y extracción de etiqueta.
