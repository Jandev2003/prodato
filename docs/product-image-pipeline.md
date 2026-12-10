# Pipeline de generación de imágenes de productos con IA

Este documento define el flujo de **clasificación, generación y validación** de imágenes
de productos en **Prodato** para transformar fotos planas de internet o capturas con
celular en fotografías consistentes de estudio con **fondo transparente**, listas para
**POS, inventarios y tiendas virtuales**.

Para el almacenamiento en dos buckets de Google Cloud Storage (GCS), las variantes
públicas en WebP (`web.webp` y `thumb.webp`) y la persistencia en PostgreSQL, consulta
[product-images.md](product-images.md).

---

## 1. Visión general del pipeline

El pipeline separa explícitamente la **decisión** (Paso A) de la **generación de imagen**
(Paso B). Nunca se deja que el modelo generador improvise el ángulo libremente ni se le
envían todas las fotos crudas sin filtrar.

```mermaid
flowchart LR
    In["Entrada flexible (1 a 4 fotos):<br/>internet, celular o híbrido"]
    StepA["Paso A: Clasificador multimodal<br/>(JSON estructurado)"]
    ReviewA{"¿Falta vista crítica<br/>o override manual?"}
    StepB["Paso B: Generador de estudio<br/>Nano Banana 3 (2K RGBA)"]
    StepC["Paso C: Limpieza alfa + Pillow<br/>y vista previa"]
    Approve{"Aprobación<br/>humana"}
    Persist["Persistencia definitiva<br/>GCS + PostgreSQL"]

    In --> StepA
    StepA --> ReviewA
    ReviewA -->|"Listo o plan B automático"| StepB
    ReviewA -->|"Operador agrega foto faltante"| StepA
    StepB --> StepC
    StepC --> Approve
    Approve -->|"Rechazada (ajuste/reintento)"| StepB
    Approve -->|"Aprobada"| Persist
```

### Principios de diseño

1. **Uniformidad de catálogo antes que creatividad individual:** todos los productos de
   una misma familia de envase comparten ángulo, luz y encuadre para verse ordenados en
   grillas de e-commerce y pantallas POS.
2. **Cero fricción operativa:** funciona con **1 sola foto de internet** (escalado rápido)
   y aprovecha **2 a 4 fotos** cuando el producto está disponible físicamente.
3. **Fidelidad estricta de datos:** marca, ilustraciones, contenido neto (`net_content`),
   sellos octogonales y texto pequeño en español se protegen inyectando restricciones
   explícitas y pasando por aprobación humana antes de persistir.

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

## 3. Entrada flexible (1 a 4 fotos) y gestión de roles

El pipeline soporta tres modos de ingesta sin cambiar su arquitectura:

- **Captura física (fase inicial):** 2 a 3 fotos con celular (`front` + `top` + `back`
  opcional).
- **Modo híbrido (recomendado cuando existe packshot plano en internet):** `front` limpia
  de internet (sin reflejos ni distorsión de lente) + `top` tomada con celular para mostrar
  la tapa real.
- **Escalado con internet:** 1 sola foto disponible; el clasificador aplica el preset
  seguro correspondiente.

### Uso de cada rol de imagen

| Rol (`role`) | ¿Entra al generador de imagen principal? | Propósito dentro del pipeline |
| :--- | :--- | :--- |
| **`front`** | **Sí (obligatoria, Imagen 1)** | Define marca, colores, ilustración, textos y proporciones del producto. |
| **`top`** | **Sí (opcional, Imagen 2)** | Referencia estricta de la tapa/cierre real para renderizar elevaciones (`6°–10°` o potes) sin inventar geometría. |
| **`side`** | **Solo casos puntuales** | Útil únicamente en multipacks o envases con forma especial; por defecto se excluye para evitar giros `3/4` no deseados. |
| **`back`** | **Nunca en la imagen principal** | Evita que textos nutricionales o ingredientes contaminen el frente. Se aprovecha para extraer/validar metadatos (`barcodes`, `net_content`, `warnings`) o guardarse como imagen secundaria (`is_primary = false`). |

---

## 4. Paso A — Clasificador multimodal

Antes de invocar el generador de imágenes, un modelo multimodal ligero (ej. Gemini Flash
con salida JSON estructurada) analiza las imágenes cargadas junto con los metadatos
disponibles del producto (`packaging`, `net_content`, `warnings`).

### Responsabilidades del clasificador

1. **Clasificar roles de las fotos** (`front`, `top`, `side`, `back`) y marcar cuáles
   entran al generador (`use_for_generation: true`).
2. **Seleccionar `camera_preset` y `fallback_preset`** dentro de los 3 presets cerrados.
3. **Extraer restricciones críticas (`extracted_constraints`)** visibles en el envase
   (gramaje exacto, octógonos, tipo de envase) para inyectarlas en el Paso B y evitar
   alucinaciones silenciosas de texto (por ejemplo, cambiar `390 g` por `350 g`).
4. **Evaluar suficiencia de entrada y recomendar vistas adicionales** si realmente hace
   falta mejorar el resultado antes de gastar créditos de generación.

### Reglas para las recomendaciones de vistas faltantes

Para evitar fatiga de alertas y no frenar la carga masiva con fotos de internet:

- **Silencio por defecto:** devolver `recommended_additional_views: []` en la mayoría de
  casos (botellas, bolsas, fotos 3D válidas o cargas con `front` + `top`).
- **Nunca bloqueante:** toda recomendación de prioridad `optional` incluye un
  `fallback_preset` automático para generar con un clic si no hay otra foto disponible.
- **Tres niveles de `generation_readiness`:**
  - `ready`: entrada suficiente para generar con alta confianza.
  - `ready_with_fallback`: falta una vista útil (ej. `top` en una lata plana), pero se
    puede generar de forma segura con `fallback_preset`.
  - `needs_better_input`: la foto frontal está borrosa, cortada, tapada o corresponde a la
    cara equivocada (ej. costado de un pote cuya marca está en la tapa); conviene corregir
    antes de generar.

### Contrato JSON esperado del Paso A

```json
{
  "generation_readiness": "ready_with_fallback",
  "camera_preset": "front_subtle_elevation",
  "fallback_preset": "front_minimal",
  "image_roles": [
    {
      "index": 0,
      "role": "front",
      "use_for_generation": true
    }
  ],
  "recommended_additional_views": [
    {
      "view": "top",
      "priority": "optional",
      "reason": "La tapa superior no es visible en la foto frontal; subir una foto superior evita inventar el tipo de cierre al aplicar elevación de 8°."
    }
  ],
  "extracted_constraints": {
    "net_content": "390 g",
    "warnings": [],
    "packaging_guess": "can"
  }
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
   colores, ortografía en español (tildes y puntuación) y los valores verificados en
   `extracted_constraints` / BD (ej. `net_content: "390 g"` y lista de `warnings`).
5. **Regla de aislamiento transparente:** centrar únicamente el producto sobre fondo
   100 % transparente, sin halos, sin reflejo de superficie y sin sombra proyectada.

---

## 6. Paso C — Post-procesamiento con Pillow y aprobación humana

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
5. Devolver vista previa al operador (idealmente previsualizable sobre fondo claro y
   oscuro).

### Checklist mínimo de aprobación humana

Antes de confirmar el paso a GCS y PostgreSQL:
- El peso/volumen neto (`net_content`) coincide exactamente con la ficha del SKU.
- Los textos pequeños en español y los octógonos regulatorios son legibles y correctos.
- La tapa/cierre es fiel al envase real (sin elementos inventados).
- Los bordes del recorte se ven limpios sobre fondo blanco y sobre fondo oscuro.

---

## 7. Casos borde y operación

| Escenario | Riesgo | Estrategia del pipeline |
| :--- | :--- | :--- |
| **Foto plana de internet sin tapa visible** | Inventar un *abre-fácil* o color de tapa incorrecto en `8°`. | El Paso A devuelve `ready_with_fallback` con recomendación `optional` de `top` y aplica `front_minimal` (`0°–3°`) si el operador no sube foto adicional. |
| **Pote bajo con marca en la tapa subido solo de costado** | Generar una imagen irreconocible en POS. | El Paso A devuelve `needs_better_input` recomendando foto superior/picada (`30°–45°`) antes de invocar Nano Banana 3. |
| **Captura con celular mal iluminada o con reflejos** | Etiqueta con brillos que ocultan texto pequeño. | Si es ilegible, el Paso A marca `needs_better_input`; si es legible, el Paso B normaliza luz de estudio y elimina el fondo. |
| **Operador sube 4 fotos desordenadas incluyendo el reverso** | Contaminar el frente con la tabla nutricional o forzar un giro `3/4`. | El Paso A identifica roles, envía solo `front` (+ `top`) al Paso B y deriva `back` a extracción de datos o imagen secundaria. |
| **Alucinación puntual en gramaje u octógonos** | Publicar un SKU con peso incorrecto (ej. `350 g` vs. `390 g`). | Inyección explícita de `net_content` y `warnings` desde el Paso A/BD + revisión humana obligatoria antes de persistir. |
| **Ruido alfa residual (`alpha` 1–10)** | *Trim* defectuoso en Pillow y halos sobre fondos oscuros. | Limpieza previa de píxeles con `alpha <= 10` antes de calcular `alpha.getbbox()`. |

---

## 8. Calibración recomendada antes de escalar

Antes de habilitar la carga masiva desde internet, validar el pipeline con un **lote
piloto de 10 a 15 productos físicos** que cubra los envases principales del catálogo:
lata (`can`), botella PET (`pet_bottle`), botella de vidrio (`glass_bottle`), bolsa
brillante (`bag`), caja (`box`), Tetra Pak (`carton`) y pote con etiqueta superior (`cup`).

Con ese lote verificar:
1. Precisión del Paso A al elegir entre los 3 presets y ausencia de falsos positivos en
   `recommended_additional_views`.
2. Diferencia real de fidelidad entre **1 foto plana** vs. **2 fotos (`front` + `top`)**
   en Nano Banana 3.
3. Comportamiento del umbral `ALPHA_NOISE_THRESHOLD` en envases translúcidos (PET/vidrio).
