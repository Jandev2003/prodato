# Pipeline de generación de imágenes y captura de etiqueta con IA

Este documento define el flujo de **clasificación, generación de imagen de estudio,
extracción estructurada de etiqueta (`nutrition_table` e `ingredients`) y validación
humana** en **Prodato** para transformar fotos planas de internet o capturas con
celular en fotografías consistentes con **fondo transparente** y datos nutricionales
verificados, listos para **POS, inventarios y tiendas virtuales**.

Para el almacenamiento en dos buckets de Google Cloud Storage (GCS), las variantes
públicas en WebP (`web.webp` y `thumb.webp`) y la persistencia en PostgreSQL, consulta
[product-images.md](product-images.md). Para el despacho asíncrono con **Google Cloud
Tasks** y el despliegue con dos entrypoints de Uvicorn (`app.main:app` y `app.worker:app`),
consulta [cloud-tasks.md](cloud-tasks.md).

---

## 1. Visión general del pipeline

El pipeline separa explícitamente la **decisión y ruteo** (Paso A, con la Decisions API)
de las dos tareas generativas que dependen de ella dentro de la **Fase 1**:

- **Rama visual (Paso B + Paso C):** generación de fotografía de estudio con
  **Nano Banana 3** usando únicamente las fotos seleccionadas (`front` y `top` opcional),
  seguida de limpieza de canal alfa con Pillow.
- **Rama de extracción de etiqueta (Paso D):** captura estructurada de `nutrition_table`
  e `ingredients` con **Gemini Flash** únicamente sobre las fotos donde el Paso A detectó
  esos datos de forma legible.

Nunca se deja que el modelo generador de imágenes improvise el ángulo libremente ni se le
envían todas las fotos crudas sin filtrar.

```mermaid
flowchart LR
    In["Entrada flexible (1 a 4 fotos): internet, celular, híbrido o lote automático"]
    StageIn["Staging inicial: validar + EXIF -> GCS privado (drafts/{draft_id}/sources/) + product_image_drafts (pending -> processing)"]
    StepA["Paso A: Selector multimodal - Decisions API (gemini-decision-1)"]
    ReviewA{"¿Falta vista crítica o override manual?"}
    StepB["Paso B: Generador de estudio - Nano Banana 3 (2K RGBA / modo Batch)"]
    StepC["Paso C: Pillow (limpieza alfa <= 10, trim + padding) -> drafts/{draft_id}/generated.png"]
    HasLabel{"¿Hay fotos con nutrition_table o ingredients?"}
    StepD["Paso D: Extracción de etiqueta - Gemini Flash (JSON estructurado)"]
    Queue["Cola de revisión: product_image_drafts (pending_review · TTL 30 días)"]
    Approve{"Revisión diferida y aprobación humana (Signed URLs V4)"}
    Persist["Persistencia definitiva: copiar maestro y fuentes en GCS privado + generar WebP en GCS público + PostgreSQL"]

    In --> StageIn --> StepA
    StepA --> ReviewA
    ReviewA -->|"Listo o plan B automático"| StepB
    ReviewA -->|"needs_better_input (operador agrega foto)"| StageIn
    StepB --> StepC --> Queue

    StepA --> HasLabel
    HasLabel -->|"Sí (fotos deduplicadas)"| StepD --> Queue
    HasLabel -->|"No (ej. solo 1 foto frontal)"| Queue

    Queue --> Approve
    Approve -->|"Rechazada (ajuste/reintento)"| StepB
    Approve -->|"Aprobada"| Persist
```

### Principios de diseño

1. **Uniformidad de catálogo antes que creatividad individual:** todos los productos de
   una misma familia de envase comparten ángulo, luz y encuadre para verse ordenados en
   grillas de e-commerce y pantallas POS.
2. **Cero fricción operativa:** funciona con **1 sola foto de internet** (escalado rápido
   sin activar el Paso D) y aprovecha **2 a 4 fotos** en captura física para generar la
   imagen principal y extraer `nutrition_table` e `ingredients` en un mismo flujo.
3. **Fidelidad estricta de datos:** marca, ilustraciones, contenido neto (`net_content`),
   sellos octogonales, ingredientes y valores nutricionales se protegen mediante
   restricciones explícitas y aprobación humana antes de persistir.
4. **Cola de revisión (*staging*) desacoplada y compatible con Batch API:** el
   procesamiento automático guarda sus resultados intermedios en `product_image_drafts` y
   en el prefijo `drafts/{draft_id}/` del bucket privado de GCS (TTL de **30 días**) para
   revisarlos de forma diferida con Signed URLs V4. Esto elimina los problemas de
   latencia/*timeouts* HTTP y habilita el uso de la **Batch API de Gemini** (~50 % menor
   costo) para lotes automáticos.

---

## 2. Estándar visual y presets cerrados de cámara

El ángulo no se calcula según una regla rígida de "siempre 0°", sino orientando la cámara
hacia la **cara principal de exhibición (*Principal Display Panel*)** mediante **3 presets
cerrados**:

| Preset (`camera_preset`) | Geometría y ángulo | Cuándo aplicarlo | Objetivo en POS y e-commerce |
| :--- | :--- | :--- | :--- |
| **`front_subtle_elevation`** | Frontal `0°` horizontal + elevación vertical leve (`6°–10°`) | Envases verticales donde la tapa/cierre ya es visible (`pet_bottle`, `glass_bottle`, `bag`) o donde se proporcionó foto superior/pista confirmada (`can`, `box`, `carton`, `jar`). | Aporta volumen real, tangibilidad y profundidad sin deformar la etiqueta ni reducir legibilidad en `thumb.webp`. |
| **`front_minimal`** | Frontal `0°` horizontal + elevación mínima (`0°–3°`) | **Plan B seguro (`fallback_preset`)** cuando solo existe 1 foto plana de internet y la tapa superior no es visible (ej. lata o frasco cerrado sin referencia superior). | Añade iluminación de estudio, volumen cilíndrico y textura táctil sin arriesgarse a inventar un cierre (como un *abre-fácil*) inexistente. |
| **`keep_original_angle`** | Conserva exactamente la perspectiva de la foto de entrada | Envases bajos cuya marca principal está en la tapa (ej. yogures con toppings, potes de mantequilla/queso crema, bandejas) o fotos que ya vienen con ángulo 3D adecuado (`30°–45°`). | Mantiene legible la tapa y reconocible la forma del envase sin distorsionar microtextos ni códigos de barras. |

### Reglas transversales de composición
- **Fondo 100 % transparente (`RGBA`):** sin fondos de color, sin reflejo de piso y sin
  sombra proyectada larga, para funcionar sobre fondos claros, grises u oscuros en tiendas
  y sistemas POS.
- **Sin rotaciones laterales `3/4` innecesarias:** en envases verticales, mantener `0°`
  horizontal maximiza el área útil del frente en miniaturas pequeñas (`60–120 px`).

---

## 3. Entrada flexible (1 a 4 fotos), roles visuales y señales de etiqueta

El pipeline soporta tres modos de ingesta sin cambiar su arquitectura:

- **Captura física (fase inicial):** 2 a 4 fotos con celular (ej. `front` + `top` +
  `back` y/o `side` cuando los datos nutricionales están en un costado).
- **Modo híbrido (recomendado cuando existe packshot plano en internet):** `front` limpia
  de internet (sin reflejos ni distorsión de lente) + `top` y/o foto de etiqueta tomadas
  con celular.
- **Escalado con internet:** 1 sola foto disponible; el selector aplica el preset seguro
  correspondiente y omite la extracción de etiqueta si no hay tabla nutricional ni
  ingredientes visibles.

### Uso de cada rol visual (`role`)

El rol (`role`) determina **únicamente** qué ángulo entra al generador de imagen principal:

| Rol (`role`) | ¿Entra a Nano Banana 3? | Propósito dentro del pipeline |
| :--- | :--- | :--- |
| **`front`** | **Sí (obligatoria, Imagen 1)** | Define marca, colores, ilustración, textos y proporciones del producto. |
| **`top`** | **Sí (opcional, Imagen 2)** | Referencia estricta de la tapa/cierre real para renderizar elevaciones (`6°–10°` o potes) sin inventar geometría. |
| **`side`** | **Solo casos puntuales** | Útil únicamente en multipacks o envases con forma especial; por defecto se excluye de Nano Banana 3 para evitar giros `3/4` no deseados. |
| **`back`** | **Nunca en la imagen principal** | Evita que textos nutricionales o ingredientes contaminen el frente. Puede conservarse como imagen fuente/secundaria (`is_primary = false`). |

### Señales independientes de contenido de etiqueta

La selección de fotos para el **Paso D (extracción de etiqueta)** **no** depende de que
el rol sea `back`, ya que en cajas, Tetra Pak, latas y botellas la tabla nutricional y los
ingredientes pueden venir juntos en una misma cara o separados entre `back` y `side`.

Cada foto recibe dos banderas booleanas **independientes** (no excluyentes):

| Bandera | Significado | Comportamiento |
| :--- | :--- | :--- |
| **`has_nutrition_table`** | La foto muestra una tabla nutricional legible. | Puede ser `true` junto con `has_ingredients` en la misma foto o en una foto distinta. |
| **`has_ingredients`** | La foto muestra la lista de ingredientes legible. | Puede ser `true` junto con `has_nutrition_table` en la misma foto o en una foto distinta. |

---

## 4. Paso A — Selector multimodal con Google Decisions API (`gemini-decision-1`)

Antes de invocar modelos generativos, el backend envía todas las fotos cargadas (1 a 4) en
**una sola llamada** a la **Decisions API de Google (`gemini-decision-1`)** vía
`google-genai` (`api_version="v1beta"`).

### Por qué `gemini-decision-1` en el Paso A

- **Cero tokens de salida y baja latencia (~150–250 ms):** evalúa preguntas cerradas en un
  solo *prefill pass* sobre las imágenes compartidas (cobrando los tokens de entrada una
  sola vez sin importar cuántas preguntas se hagan).
- **Probabilidades calibradas + `confidence`:** permite aplicar umbrales estrictos en
  código para mantener **silencio por defecto** en recomendaciones sin falsos positivos.
- **Visión nativa con control de costo:** acepta múltiples imágenes con parámetro
  `resolution` (`medium` es suficiente para distinguir ángulos, tapa visible, reflejos y
  legibilidad general) y cuesta USD 0.10 / 1M tokens de entrada (USD 0 salida).
- **Stack unificado:** usa el mismo SDK (`google-genai`), credenciales (ADC / Vertex AI) y facturación que
  Nano Banana 3, Gemini Flash y GCS. Al estar la Decisions API en `v1beta`, conviene
  encapsular la llamada detrás de una interfaz pequeña de servicio en el backend.

### Preguntas evaluadas en paralelo (1 sola petición)

Las fotos se envían en `input` precedidas por etiquetas de texto explícitas (`"Foto 0"`,
`"Foto 1"`, …) junto con las siguientes preguntas tipadas:

1. **Por cada foto `i` (`0..N-1`):**
   - `photo_i_role` (`choice`): `front`, `top`, `side`, `back`, `other`.
   - `photo_i_quality` (`score`, escala lineal 0–2): `0` inutilizable (borrosa, cortada o
     con reflejo severo), `1` aceptable, `2` nítida y bien encuadrada.
   - `photo_i_has_nutrition_table` (`noul`): *"¿Esta foto muestra la tabla nutricional de
     forma suficientemente legible para leer sus valores?"*
   - `photo_i_has_ingredients` (`noul`): *"¿Esta foto muestra la lista de ingredientes de
     forma suficientemente legible para leer su texto?"*
2. **A nivel del lote completo:**
   - `best_front` (`choice`: `photo_0`..`photo_N-1`, `none`): elige la mejor foto frontal
     cuando el operador subió más de una.
   - `best_top` (`choice`: `photo_0`..`photo_N-1`, `none`): identifica si alguna foto
     sirve como Imagen 2 (`top`) para Nano Banana 3.
   - `top_visible_in_front` (`noul`): verifica si la tapa/cierre ya se aprecia en la
     frontal elegida.
   - `brand_on_top` (`noul`): detecta envases bajos cuya marca principal está en la tapa.
   - `packaging_guess` (`choice`): `can`, `pet_bottle`, `glass_bottle`, `bag`, `pouch`,
     `box`, `carton`, `jar`, `tub`, `other` (fuente única: `PackagingType` en
     `app/domain/product.py`).

### Lógica determinista en el backend y reglas de recomendación

Como `gemini-decision-1` devuelve probabilidades calibradas y no redacta texto libre, el
backend aplica reglas deterministas sobre esas respuestas:

- **Umbrales configurables:** convierte `has_nutrition_table` y `has_ingredients` a
  booleanos con un umbral configurable (ej. `>= 0.65`) y conserva las probabilidades
  crudas para auditoría y calibración.
- **Selección para Paso D (`extraction_indices`):** calcula la unión deduplicada de
  índices con `has_nutrition_table == true` o `has_ingredients == true` y calidad
  suficiente (`quality_score >= 1.0`). Si una sola foto contiene ambos datos, aparece una
  sola vez; si están en caras distintas, se envían juntas al Paso D.
- **Presets y `recommended_additional_views`:** selecciona `camera_preset`,
  `fallback_preset` y redacta `reason` desde plantillas fijas del backend manteniendo:
  - **Silencio por defecto:** devolver `recommended_additional_views: []` en la mayoría de
    casos (botellas, bolsas, fotos 3D válidas o cargas con `front` + `top`).
  - **Nunca bloqueante:** toda recomendación de prioridad `optional` incluye un
    `fallback_preset` automático para generar con un clic si no hay otra foto disponible.
  - **Tres niveles de `generation_readiness`:**
    - `ready`: entrada suficiente para generar con alta confianza.
    - `ready_with_fallback`: falta una vista útil (ej. `top` en una lata plana), pero se
      puede generar de forma segura con `fallback_preset`.
    - `needs_better_input`: la foto frontal está borrosa, cortada, tapada o corresponde a
      la cara equivocada (ej. costado de un pote cuya marca está en la tapa); conviene
      corregir antes de generar.

### Contrato JSON normalizado del backend (salida del Paso A)

```json
{
  "generation_readiness": "ready",
  "camera_preset": "front_subtle_elevation",
  "fallback_preset": "front_minimal",
  "packaging_guess": "can",
  "image_analysis": [
    {
      "index": 0,
      "role": "front",
      "quality_score": 1.92,
      "use_for_generation": true,
      "has_nutrition_table": false,
      "has_ingredients": false
    },
    {
      "index": 1,
      "role": "top",
      "quality_score": 1.85,
      "use_for_generation": true,
      "has_nutrition_table": false,
      "has_ingredients": false
    },
    {
      "index": 2,
      "role": "back",
      "quality_score": 1.78,
      "use_for_generation": false,
      "has_nutrition_table": true,
      "has_ingredients": true
    }
  ],
  "extraction_indices": [2],
  "recommended_additional_views": []
}
```

---

## 5. Paso B — Generación de estudio con Nano Banana 3

### Selección de modelo

Tras pruebas comparativas directas sobre envases reales del catálogo peruano entre
**Nano Banana 3 (`gemini-nano-banana-3`)** y **GPT Image 2.6 (`gpt-image-2.6-sunburst` /
`gpt-image-2.6-flare`)**, se adopta **Nano Banana 3** como motor principal por:

- **Mayor fidelidad en datos pequeños:** conservó con precisión el gramaje diminuto
  (`390 g`), colores e ilustraciones del envase original donde otras alternativas alteraron
  números o sobre-saturaron gráficos.
- **Iluminación natural y consistente:** produce volumen cilíndrico y textura realista de
  estudio sin sobre-procesar la etiqueta.
- **Costo predecible por SKU y stack unificado:** tarifa fija por resolución (aprox.
  USD 0.05 en `2K`, ~50 % menor en modo Batch) e integración directa en Google Cloud junto
  a GCS mediante `google-genai`.

### Configuración recomendada

| Parámetro | Valor recomendado | Motivo |
| :--- | :--- | :--- |
| **Modelo** | `gemini-nano-banana-3` | Mejor balance entre fidelidad de envase, realismo y costo. |
| **Resolución** | `2K` | Supera holgadamente el tope `1200×1200` de `web.webp` sin reescalar. |
| **Relación de aspecto** | `1:1` | Alineada con las variantes cuadradas de catálogo y POS. |
| **Formato / Fondo** | `image/png` con `background="transparent"` (`RGBA`) | Maestro *lossless* con canal alfa nativo para el bucket privado de GCS. |

### Estructura del prompt enviado al Paso B

El backend ensambla el prompt de forma determinista con 5 bloques:

1. **Roles explícitos de imágenes:**
   - Si solo hay `front`: transformar la foto de entrada en fotografía comercial de estudio.
   - Si hay `front` + `top`: usar **Imagen 1** para el producto/etiqueta frontal y
     **Imagen 2** únicamente como referencia real de la tapa/cierre superior.
2. **Bloque de cámara del preset elegido:** instrucciones exactas de
   `front_subtle_elevation`, `front_minimal` o `keep_original_angle`.
3. **Pista de materialidad según `packaging`:** textura real de hojalata, PET, vidrio,
   bolsa laminada, cartón o plástico translúcido.
4. **Restricciones estrictas de fidelidad:** preservar 100 % literal el logo, ilustración,
   colores, ortografía en español (tildes y puntuación) y los valores registrados en la
   ficha del SKU en PostgreSQL (ej. `net_content: "390 g"` y lista de `warnings`).
5. **Regla de aislamiento transparente:** centrar únicamente el producto sobre fondo
   100 % transparente, sin halos, sin reflejo de superficie y sin sombra proyectada.

---

## 6. Paso D — Extracción de `nutrition_table` e `ingredients` (Gemini Flash)

Esta rama forma parte de la **Fase 1** y puede ejecutarse **en paralelo** con el Paso B
para no añadir latencia al operador.

### Cuándo se ejecuta

- **Solo si `extraction_indices` no está vacío:** si el operador subió únicamente 1 foto
  frontal de internet sin datos nutricionales, el Paso D se omite por completo (costo
  USD 0).
- **Entrada deduplicada en una sola llamada:** se envían todas las fotos de
  `extraction_indices` juntas (1 imagen si ambos datos están en la misma foto, o 2+ si
  tabla nutricional e ingredientes están repartidos entre `back` y `side`) a **Gemini
  Flash** vía `google-genai` con salida JSON estructurada (`response_schema`).

### Datos extraídos

- **`nutrition_table`:** tamaño de porción, porciones por envase y filas normalizadas de
  nutrientes con sus unidades y valores (por porción, por 100 g/ml y `%VD` cuando existan
  en el envase).
- **`ingredients`:** lista literal de ingredientes en español (conservando tildes y
  porcentajes declarados) y declaración de alérgenos / trazas (`contiene`, `puede
  contener`).
- **Trazabilidad:** las fotos fuente de etiqueta se archivan en el bucket privado de GCS
  para auditoría y re-extracción futura si cambia el esquema de nutrientes.

---

## 7. Paso C — Post-procesamiento con Pillow, cola de revisión (*staging*) y aprobación diferida

Además del procesamiento definido en [product-images.md](product-images.md) (validación de
bytes, `ImageOps.exif_transpose`, `web.webp` y `thumb.webp`), el trabajo con modelos de
transparencia nativa requiere una **etapa obligatoria de limpieza del canal alfa**.

### Limpieza de ruido alfa antes del *trim*

En pruebas reales, tanto Nano Banana 3 como GPT Image 2.6 dejan píxeles residuales casi
invisibles (`alpha` entre `1` y `10`) cerca de las esquinas o bordes del lienzo. Si se
aplica `alpha.getbbox()` directamente (`alpha > 0`), el recorte falla y conserva casi todo
el lienzo vacío.

Orden recomendado en `asyncio.to_thread(...)`:

1. Convertir la imagen generada a `RGBA`.
2. **Umbralizar ruido alfa (`ALPHA_NOISE_THRESHOLD = 10`):** poner `alpha = 0` en todo
   píxel con `alpha <= 10` (evita manchas tenues sobre fondos oscuros y estabiliza el
   recorte).
3. Confirmar transparencia real sobre el canal limpio (`alpha.getextrema()[0] < 255`).
4. Calcular `alpha.getbbox()` sobre el canal limpio y aplicar un padding uniforme pequeño
   (`2–4%`) para mantener proporciones homogéneas entre productos.
5. Guardar el PNG maestro definitivo (ya limpio y recortado) en
   `drafts/{draft_id}/generated.png` dentro del bucket privado de GCS y actualizar
   `product_image_drafts` a `status = 'pending_review'` (junto con `decision_payload`,
   `extracted_label` del Paso D si se ejecutó y `expires_at` a 30 días).

### Cola de revisión (*staging*), TTL de 30 días y modo Batch

El flujo no depende de una vista previa efímera en la misma petición HTTP; pasa a una
**cola de revisión persistida**:

- **Almacenamiento temporal en GCS (bucket privado):** las fotos fuente (ya validadas y
  normalizadas en orientación EXIF durante la ingesta) y el PNG maestro limpio se
  almacenan en `prodato-media-private-dev` (desarrollo) o `prodato-media-private`
  (producción) bajo `drafts/{draft_id}/sources/{index}.{ext}` y
  `drafts/{draft_id}/generated.png`. El prefijo `drafts/` dispone de una **GCS Lifecycle
  Rule de borrado automático a 30 días**, suficiente para aprobaciones diferidas sin
  perder trabajo pendiente.
- **Estado en PostgreSQL (`product_image_drafts`):** registra el ciclo de vida
  `pending` → `processing` → `pending_review` (o `needs_better_input` / `failed`) →
  `approved` / `rejected` / `expired`, almacenando las claves en GCS privado, la salida
  del Paso A (`camera_preset`, roles, advertencias) y el borrador JSON del Paso D
  (`nutrition_table`, `ingredients`).
- **Revisión y aprobación diferida (sin trabajo duplicado):** el panel consulta la bandeja
  de pendientes (`status = 'pending_review'`) y muestra la imagen maestra exacta que se
  publicará (sobre fondo claro y oscuro) junto a las fotos fuente mediante **Signed URLs
  V4 temporales** del bucket privado. Al aprobar (con o sin ediciones en la etiqueta), el
  backend **no repite** validación de subida, EXIF, limpieza alfa ni *trim*: únicamente
  genera `web.webp` y `thumb.webp` a partir de `drafts/{draft_id}/generated.png`,
  copia/mueve internamente en GCS (sin re-subir bytes) el maestro y las fotos fuente a sus
  rutas definitivas en el bucket privado, sube `web.webp` y `thumb.webp` al bucket
  público, e inserta `product_images`, `product_source_images` y `product_labels` en una
  transacción marcando el borrador como `approved`.
- **Ventaja operativa adicional (latencia y Batch API):** desacoplar el procesamiento de la
  aprobación elimina los riesgos de latencia y *timeouts* HTTP en generación 2K, y habilita
  el uso de la **Batch API de Gemini** para procesar lotes automáticos con ~50 % menos de
  costo.

### Checklist mínimo de aprobación humana

Antes de confirmar el paso a GCS y PostgreSQL:
- El peso/volumen neto (`net_content`) coincide exactamente con la ficha del SKU.
- Los textos pequeños en español y los octógonos regulatorios son legibles y correctos.
- La tapa/cierre es fiel al envase real (sin elementos inventados).
- Los bordes del recorte se ven limpios sobre fondo blanco y sobre fondo oscuro.
- Cuando se ejecutó el Paso D, los valores de `nutrition_table` y la lista de
  `ingredients` coinciden con las fotos originales de etiqueta.

---

## 8. Casos borde y operación

| Escenario | Riesgo | Estrategia del pipeline |
| :--- | :--- | :--- |
| **Foto plana de internet sin tapa visible** | Inventar un *abre-fácil* o color de tapa incorrecto en `8°`. | El Paso A devuelve `ready_with_fallback` con recomendación `optional` de `top`, aplica `front_minimal` (`0°–3°`) si no se sube otra foto y omite el Paso D. |
| **Pote bajo con marca en la tapa subido solo de costado** | Generar una imagen irreconocible en POS. | El Paso A detecta `brand_on_top` + ausencia de vista superior y devuelve `needs_better_input` antes de invocar Nano Banana 3. |
| **Captura con celular mal iluminada o con reflejos** | Etiqueta con brillos que ocultan texto pequeño. | Si `quality_score` en la frontal es bajo, el Paso A marca `needs_better_input`; si es legible, el Paso B normaliza luz de estudio y elimina el fondo. |
| **Operador sube 4 fotos desordenadas con 2 frontales y etiqueta trasera** | Enviar el reverso al generador o duplicar frente. | El Paso A elige `best_front` (+ `best_top` si aplica) para el Paso B y deriva solo las fotos con `has_nutrition_table` o `has_ingredients` al Paso D. |
| **Tabla nutricional e ingredientes en una misma foto vs. caras distintas (`back` y `side`)** | Perder uno de los dos datos o hacer llamadas duplicadas. | Ambas banderas (`has_nutrition_table`, `has_ingredients`) son `noul` independientes por foto; el backend deduplica `extraction_indices` y las envía juntas en una sola llamada a Gemini Flash. |
| **Foto de etiqueta trasera/lateral borrosa o con brillo** | Extraer valores nutricionales erróneos o gastar tokens en vano. | Baja probabilidad en `has_nutrition_table`/`has_ingredients` o `quality_score < 1.0` excluye la foto del Paso D y permite notificar al operador si desea retomar la foto. |
| **Alucinación puntual en gramaje u octógonos** | Publicar un SKU con peso incorrecto (ej. `350 g` vs. `390 g`). | Inyección explícita de `net_content` y `warnings` desde la ficha del SKU en PostgreSQL + revisión humana obligatoria antes de persistir. |
| **Ruido alfa residual (`alpha` 1–10)** | *Trim* defectuoso en Pillow y halos sobre fondos oscuros. | Limpieza previa de píxeles con `alpha <= 10` antes de calcular `alpha.getbbox()`. |
| **Procesamiento automático con aprobación diferida (horas o días después)** | *Timeouts* HTTP en generación 2K o pérdida de borradores efímeros antes de revisarlos. | Cola de revisión persistida en `product_image_drafts` + prefijo `drafts/{draft_id}/` en GCS privado (`prodato-media-private-dev` / `prodato-media-private`) con Signed URLs V4, GCS Lifecycle Rule de **30 días** y compatibilidad con la **Batch API de Gemini** (~50 % menos costo). |

---

## 9. Calibración recomendada antes de escalar

Antes de habilitar la carga masiva desde internet, validar el pipeline con un **lote
piloto de 10 a 15 productos físicos** que cubra los envases principales del catálogo:
lata (`can`), botella PET (`pet_bottle`), botella de vidrio (`glass_bottle`), bolsa
brillante (`bag`), caja (`box`), Tetra Pak (`carton`) y pote con etiqueta superior (`tub`).

Con ese lote verificar:
1. Calibración de umbrales de `gemini-decision-1` para `role`, `quality_score`,
   `has_nutrition_table`, `has_ingredients`, selección de presets y ausencia de falsos
   positivos en `recommended_additional_views`.
2. Diferencia real de fidelidad entre **1 foto plana** vs. **2 fotos (`front` + `top`)**
   en Nano Banana 3 y comportamiento de `ALPHA_NOISE_THRESHOLD` en envases translúcidos
   (PET/vidrio).
3. Precisión de Gemini Flash en el Paso D al extraer `nutrition_table` e `ingredients`
   tanto desde una sola foto trasera como desde dos fotos separadas (`back` + `side`).
