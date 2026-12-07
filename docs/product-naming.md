# Estandarización de nombres de productos

Esta guía define el formato editorial para el campo `name` de cada producto en
el catálogo (máx. 255 caracteres). Su objetivo es mantener un único nombre
consistente, legible y listo para mostrarse directamente en sistemas POS,
inventarios, comprobantes de pago y tiendas virtuales, sin obligar al consumidor
de la API a concatenar otros campos.

## Fórmula general

```text
[Producto base (si aplica)] + [Marca] + [Variante] + [Contenido]
```

| Componente | Obligatorio | Qué incluye | Ejemplo |
| --- | --- | --- | --- |
| **Producto base** | Si aplica | Tipo genérico del producto cuando la marca por sí sola no basta o ayuda a identificarlo en listas y comprobantes. | `Gaseosa`, `Crema Dental`, `Leche Evaporada`, `Detergente en Polvo` |
| **Marca** | Sí (si tiene) | Nombre comercial oficial, tal como figura en `brands.name`, respetando su grafía. | `Inca Kola`, `Colgate`, `Gloria`, `Coca-Cola` |
| **Variante** | Si aplica | Línea, sabor, fórmula, aroma, talla o atributo que distingue esta presentación dentro de la marca. | `Sin Azúcar`, `Total 12 Clean Mint`, `Entera`, `Floral` |
| **Contenido** | Sí (si aplica) | Cantidad neta y unidad, consistente con `net_content_value` y `net_content_unit`. | `500 ml`, `75 ml`, `390 g`, `1.5 L`, `4 unid.` |

### Cuándo omitir un componente

- **Producto base:** omítelo si ya forma parte literal de la marca o si genera
  redundancia evidente (por ejemplo, usa `Agua San Luis Sin Gas 625 ml` en lugar
  de `Agua Mineral Agua San Luis Sin Gas 625 ml`).
- **Marca:** omítela únicamente en productos genéricos o sin marca registrada
  (`brand_id = null`).
- **Variante:** omítela si el producto tiene una sola versión estándar y no se
  comercializa con un distintivo específico. Inclúyela cuando existan varias
  versiones de la misma marca y tamaño (por ejemplo, `Original` vs. `Sin Azúcar`).
- **Contenido:** omítelo solo cuando el producto no tenga contenido neto
  aplicable (`net_content_value = null`).

## Reglas de formato

### Mayúsculas y escritura

- Usa *Title Case* natural en español para el producto base, la marca y la
  variante.
- Mantén en minúscula las preposiciones y artículos internos (`de`, `en`, `con`,
  `para`, `a la`), salvo que inicien el nombre o formen parte de la grafía
  oficial de la marca.
- No escribas el nombre completo en MAYÚSCULAS ni uses abreviaturas crípticas
  de caja (`GAS.`, `S/A`, `C/A`). Si un cliente POS requiere mayúsculas o texto
  recortado para tickets térmicos, debe transformarlo en su capa de impresión.

### Unidades y cantidades

- Deja siempre **un espacio** entre el número y la unidad: `500 ml`, `390 g`,
  `1.5 L`, `1 kg`.
- Usa **punto decimal** y omite ceros innecesarios a la derecha (`1.5 L`, no
  `1,5 L` ni `1.50 L`; `500 ml`, no `500.0 ml`).
- Escribe los símbolos en minúscula y sin punto final (`ml`, `g`, `kg`), excepto
  el litro en mayúscula (`L`) para evitar confusión visual con `1` o `I`. En el
  campo estructurado `net_content_unit` el valor sigue guardándose en minúscula
  (`"l"`).
- Para productos contados por unidad (`net_content_unit = "unit"`), utiliza
  `unid.` (por ejemplo, `4 unid.`, `15 unid.`).
- Para multipacks con su propio código de barras, indica la cantidad de unidades
  y su contenido individual con `x`: `6 x 355 ml`, `12 x 400 g`.

### Qué no incluir en `name`

- **Envase redundante:** el tipo de envase ya se almacena en `packaging`
  (`pet_bottle`, `can`, `bag`, etc.). Inclúyelo en `name` **solo** cuando sea
  necesario para diferenciar dos presentaciones de la misma marca, variante y
  contenido (por ejemplo, `Cerveza Pilsen Callao Lata 355 ml` frente a
  `Cerveza Pilsen Callao Botella 355 ml`).
- **Promociones temporales o precios:** evita textos como `Oferta`, `2x1`,
  `Nuevo`, `Edición Verano` o `+20% Gratis`, salvo que el fabricante haya
  asignado un GTIN exclusivo a esa presentación promocional.
- **Sellos regulatorios:** advertencias como `Alto en Azúcar` o `Contiene Grasas
  Trans` pertenecen a `regulatory.warnings`, no al nombre.
- **Descripciones legales extensas:** evita transcribir el texto del registro
  sanitario (por ejemplo, *"Bebida gasificada con sabor artificial a..."*).
- **Separadores decorativos o códigos:** no incluyas el código de barras ni
  símbolos como `-`, `|` o `*` para separar partes del nombre.

## Ejemplos

| Correcto | Evitar | Motivo |
| --- | --- | --- |
| `Gaseosa Inca Kola Sin Azúcar 500 ml` | `GASEOSA INCA KOLA S/AZUCAR 500ML PET` | Mayúsculas sostenidas, abreviatura, falta de espacio en unidad y envase innecesario. |
| `Crema Dental Colgate Total 12 Clean Mint 75 ml` | `Colgate Total 12 - Clean Mint (75ml)` | Falta producto base, usa separadores innecesarios y unidad pegada. |
| `Leche Evaporada Gloria Entera 390 g` | `Gloria Etiqueta Azul 390g` | Usa apodo coloquial en lugar de producto base + variante estándar. |
| `Detergente en Polvo Bolívar Floral 750 g` | `Bolívar Detergente Floral 750 grs.` | Orden inconsistente y unidad fuera de estándar (`grs.`). |
| `Galleta de Soda San Jorge 35 g` | `Galleta Soda San Jorge 35.0 g` | Preposición faltante y decimal innecesario. |
| `Aceite Vegetal Primor Clásico 900 ml` | `Aceite Primor 0.9 L` | Conviene respetar la unidad impresa en el envase (`900 ml`). |
| `Cerveza Pilsen Callao Lata 6 x 355 ml` | `Six Pack Pilsen 355ml` | Formato multipack ambiguo y unidad pegada. |
| `Papel Higiénico Elite Doble Hoja 4 unid.` | `Elite Papel Higienico x4` | Falta tilde, orden inconsistente y formato de unidad no estándar. |

## Relación con el resto de campos

El campo `name` es autosuficiente para mostrarse tal cual en pantalla o en una
boleta, aunque parte de su información también exista de forma estructurada para
filtros, reportes y validaciones:

- **`short_name`:** versión abreviada opcional (máx. 40 caracteres) para tickets
  térmicos y pantallas POS angostas.
- **`aliases`:** sinónimos o nombres coloquiales almacenados en
  `product_aliases` para facilitar búsquedas por texto.
- **`brand`:** permite filtrar o agrupar por marca sin parsear `name`.
- **`group`:** agrupa presentaciones de una misma línea comercial (por ejemplo,
  `Inca Kola Original` para 500 ml, 1.5 L y 3 L).
- **`category`:** ubica el producto en la taxonomía del catálogo.
- **`net_content`:** permite cálculos por volumen, peso o precio por unidad de
  medida.
- **`packaging`:** identifica el envase físico con un código técnico agnóstico
  al idioma.

## Nombre corto (`short_name`)

Campo opcional (`VARCHAR(40)`) pensado para impresoras térmicas de 58 mm / 80 mm
y listados compactos en sistemas POS. Si es `null`, el cliente utiliza `name`.

- Mantén *Title Case* legible en lugar de forzar mayúsculas sostenidas (el POS
  transforma a mayúsculas o sin tildes al imprimir si su impresora lo exige).
- Conserva siempre la marca, el diferenciador mínimo de variante y el
  contenido neto; acorta primero el producto base o palabras largas.
- Ejemplos:
  - `Gaseosa Inca Kola Sin Azúcar 500 ml` → `Inca Kola S/Azúcar 500 ml`
  - `Leche Evaporada Gloria Entera 390 g` → `Leche Gloria Entera 390 g`
  - `Crema Dental Colgate Total 12 Clean Mint 75 ml` → `Colgate Total 12 Mint 75 ml`

## Sinónimos de búsqueda (`product_aliases`)

Los nombres coloquiales, apodos comerciales o formas alternativas de buscar un
producto se registran en la tabla `product_aliases` (`VARCHAR(100)`), nunca
dentro de `name`.

- Registra únicamente términos que un usuario o cajero escribiría realmente en
  un buscador y que no coinciden de forma obvia con `name` (por ejemplo,
  `Gloria Azul`, `Leche Etiqueta Azul` o `Inca Kola Personal`).
- Evita duplicar el mismo texto que ya figura en `name` o repetir variaciones
  que solo cambian en mayúsculas/minúsculas (la unicidad es insensible a
  mayúsculas por producto y país).
- Usa `country_code` (ISO 3166-1 alpha-2, por ejemplo `PE`) cuando el alias sea
  propio de un país específico, y déjalo en `null` cuando aplique de forma
  general.
