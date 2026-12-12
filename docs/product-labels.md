# Esquemas y contrato de datos de etiquetas (`product_labels`)

Este documento define la estructura tipada con **Pydantic** para la tabla
**`product_labels`** (relación `1 : 0..1` con `products`, ver
[database-erd.drawio](database-erd.drawio)), sus arreglos nativos de códigos
(`allergens` y `traces` en `VARCHAR(30)[]`) y sus campos `JSONB` (`nutrition_table` y
`extraction_metadata`).

Estos datos se capturan en el **Paso D** del pipeline descrito en
[product-image-pipeline.md](product-image-pipeline.md), se almacenan temporalmente como
borrador en `product_image_drafts.extracted_label` (con sus fotos fuente en el prefijo
`drafts/{draft_id}/` del bucket privado de GCS, TTL de 30 días) y, tras la aprobación
humana diferida, se persisten definitivamente en `product_labels` junto con las fotos
fuente archivadas en `product_source_images`.

---

## 1. Principio de diseño: tipos nativos y `JSONB` siempre tipado con Pydantic

- **`allergens` y `traces` usan `VARCHAR(30)[]` (array nativo de PostgreSQL):** al ser
  listas planas de códigos canónicos (el texto literal completo ya vive en
  `ingredients_text`), el array nativo es más compacto y estricto a nivel de tipo que
  `JSONB`, mapea directo a `list[str]` en SQLAlchemy/`asyncpg` y soporta índices `GIN`
  con operadores `@>` y `&&`.
- **`nutrition_table` y `extraction_metadata` usan `JSONB` validado con Pydantic:** usar
  `JSONB` en PostgreSQL **no significa trabajar sin esquema**. Cada columna estructurada
  de `product_labels` tiene un modelo **Pydantic** como única fuente de verdad que cubre
  todo el ciclo de vida del dato:

1. **Extracción con IA (Paso D):** define el `response_schema` enviado a Gemini Flash.
2. **Validación HTTP (FastAPI):** valida las ediciones del operador antes de aprobar y
   genera el contrato OpenAPI para POS, inventarios y tiendas virtuales.
3. **Persistencia (`VARCHAR(30)[]` / `JSONB`):** solo se persisten valores ya validados
   por Pydantic (`model_dump(mode="json")` para `JSONB` y `[c.value for c in ...]` para
   arrays) y al leer se reconstruyen con `model_validate(...)`.
4. **Evolución controlada:** `schema_version` permite evolucionar la estructura futura sin
   romper registros existentes.

### Resumen de columnas de `product_labels`

| Columna | Tipo PostgreSQL | Contrato Python / Pydantic | Propósito |
| :--- | :--- | :--- | :--- |
| `product_id` | `UUID PK, FK` | `UUID` | Relación `1 : 0..1` con `products.id` (`ON DELETE CASCADE`). |
| `ingredients_text` | `TEXT NULL` | `str \| None` | Lista literal de ingredientes en español tal como figura en el envase. |
| `allergens` | `VARCHAR(30)[] NULL` | `list[AllergenCode] \| None` | Códigos canónicos deduplicados de alérgenos declarados (*"Contiene..."*). |
| `traces` | `VARCHAR(30)[] NULL` | `list[AllergenCode] \| None` | Códigos canónicos deduplicados de trazas (*"Puede contener..."*). |
| `nutrition_table` | `JSONB NULL` | `NutritionTable \| None` | Información nutricional estandarizada (compatible con Open Food Facts). |
| `extraction_metadata` | `JSONB NULL` | `ExtractionMetadata \| None` | Trazabilidad del origen, modelo, prompt y fotos fuente usadas. |
| `created_at` / `updated_at` | `TIMESTAMPTZ NOT NULL` | `datetime` | Auditoría temporal. |

---

## 2. Estándar de `nutrition_table` (compatible con Open Food Facts)

Se adopta la **taxonomía de nutrientes y la base comparable** de **Open Food Facts
(OFF)**, pero con una estructura JSON anidada y tipada en lugar del diccionario plano
heredado de OFF:

- **Qué se adopta de OFF:**
  - **Claves canónicas en inglés (`snake_case`):** normaliza variaciones de etiquetas en
    español (*"Hidratos de carbono"* / *"Carbohidratos totales"* → `carbohydrates`;
    *"Ac. grasos saturados"* → `saturated_fat`) y facilita futuras integraciones con OFF.
  - **Base comparable `per_100` + `per_serving`:** junto con `basis_unit` (`"g"` para
    sólidos o `"ml"` para líquidos), alineada con los umbrales regulatorios de octógonos
    en Perú y LATAM.
- **Qué se evita de OFF:**
  - No usar claves planas con sufijos repetidos (`saturated-fat_100g`,
    `saturated-fat_serving`, `saturated-fat_unit`…).
  - No forzar `sodium` a gramos (`0.35 g` en lugar de `350 mg`), lo que induce errores de
    escala `1000×`; cada nutriente conserva su `unit` explícita.

### Claves canónicas recomendadas de nutrientes

`energy_kcal`, `energy_kj`, `fat`, `saturated_fat`, `trans_fat`, `monounsaturated_fat`,
`polyunsaturated_fat`, `cholesterol`, `carbohydrates`, `sugars`, `added_sugars`, `fiber`,
`proteins`, `sodium`, `salt`, `calcium`, `iron`, `potassium`, `vitamin_a`, `vitamin_c`,
`vitamin_d`.

*(Nutrientes adicionales presentes en envases específicos, como `vitamin_b12`, `zinc` o
`caffeine`, se aceptan en `snake_case` dentro de `nutrients` sin requerir migración de
BD.)*

### Ejemplo JSON de `nutrition_table`

```json
{
  "schema_version": 1,
  "basis_unit": "g",
  "serving": {
    "size_value": 30,
    "size_unit": "g",
    "label": "1 porción (30 g / 4 galletas)",
    "servings_per_container": 6
  },
  "nutrients": {
    "energy_kcal":   { "per_100": 480,  "per_serving": 144,  "unit": "kcal", "dv_pct": 7 },
    "fat":           { "per_100": 20.0, "per_serving": 6.0,  "unit": "g",    "dv_pct": 9 },
    "saturated_fat": { "per_100": 9.5,  "per_serving": 2.9,  "unit": "g",    "dv_pct": 15 },
    "trans_fat":     { "per_100": 0.0,  "per_serving": 0.0,  "unit": "g" },
    "carbohydrates": { "per_100": 67.0, "per_serving": 20.1, "unit": "g",    "dv_pct": 7 },
    "sugars":        { "per_100": 24.0, "per_serving": 7.2,  "unit": "g" },
    "proteins":      { "per_100": 7.0,  "per_serving": 2.1,  "unit": "g",    "dv_pct": 4 },
    "sodium":        { "per_100": 350,  "per_serving": 105,  "unit": "mg",   "dv_pct": 5 }
  }
}
```

### Ejemplo JSON de `extraction_metadata`

```json
{
  "schema_version": 1,
  "source": "ai_extraction",
  "model": "gemini-3.8-flash",
  "prompt_version": "label-v1",
  "source_image_ids": ["9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d"],
  "extracted_at": "2026-12-10T23:30:00Z",
  "manually_edited": true
}
```

Permite auditar contra qué foto(s) de `product_source_images` se generó cada dato,
re-procesar en lote productos con una `prompt_version` antigua sin sobreescribir
registros corregidos a mano (`manually_edited: true`) y distinguir el origen (`source`).

---

## 3. Esquemas Pydantic de referencia

```python
from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class AllergenCode(StrEnum):
    """Códigos canónicos de alérgenos y trazas (Codex / Open Food Facts)."""

    MILK = "milk"
    GLUTEN = "gluten"
    SOY = "soy"
    EGG = "egg"
    PEANUTS = "peanuts"
    TREE_NUTS = "tree_nuts"
    FISH = "fish"
    CRUSTACEANS = "crustaceans"
    MOLLUSCS = "molluscs"
    SESAME = "sesame"
    SULFITES = "sulfites"
    CELERY = "celery"
    MUSTARD = "mustard"
    LUPIN = "lupin"


NutrientUnit = Literal["kcal", "kJ", "g", "mg", "mcg"]


class ServingInfo(BaseModel):
    """Información de porción declarada en la etiqueta."""

    size_value: float | None = Field(default=None, gt=0)
    size_unit: Literal["g", "ml", "unit"] | None = None
    label: str | None = None
    servings_per_container: float | None = Field(default=None, gt=0)


class NutrientValue(BaseModel):
    """Valor de un nutriente por 100 g/ml y/o por porción con unidad explícita."""

    per_100: float | None = Field(default=None, ge=0)
    per_serving: float | None = Field(default=None, ge=0)
    unit: NutrientUnit
    dv_pct: float | None = Field(default=None, ge=0)


class NutritionTable(BaseModel):
    """Tabla nutricional normalizada para persistencia en `product_labels.nutrition_table`."""

    schema_version: Literal[1] = 1
    basis_unit: Literal["g", "ml"]
    serving: ServingInfo | None = None
    nutrients: dict[str, NutrientValue] = Field(default_factory=dict)


class ExtractionMetadata(BaseModel):
    """Trazabilidad del origen y versión de extracción de la etiqueta."""

    schema_version: Literal[1] = 1
    source: Literal["ai_extraction", "manual", "open_food_facts"]
    model: str | None = None
    prompt_version: str | None = None
    source_image_ids: list[UUID] = Field(default_factory=list)
    extracted_at: datetime
    manually_edited: bool = False


class ProductLabelData(BaseModel):
    """Contrato unificado de etiqueta para API HTTP y persistencia."""

    ingredients_text: str | None = None
    allergens: list[AllergenCode] | None = None
    traces: list[AllergenCode] | None = None
    nutrition_table: NutritionTable | None = None
    extraction_metadata: ExtractionMetadata | None = None

    @field_validator("allergens", "traces")
    @classmethod
    def deduplicate_codes(
        cls, value: list[AllergenCode] | None
    ) -> list[AllergenCode] | None:
        if value is None:
            return None
        return list(dict.fromkeys(value))
```

---

## 4. Dos recomendaciones prácticas al implementarlo

### 1. `CheckConstraint` mínimos de sanidad en PostgreSQL

Aunque la validación fina (enums, rangos numéricos, deduplicación y `schema_version`)
vive en Pydantic, conviene agregar restricciones mínimas en `product_labels` para impedir
escrituras malformadas desde scripts o migraciones manuales:

```sql
CHECK (ingredients_text IS NULL OR btrim(ingredients_text) <> '')
CHECK (allergens IS NULL OR array_position(allergens, NULL) IS NULL)
CHECK (traces IS NULL OR array_position(traces, NULL) IS NULL)
CHECK (nutrition_table IS NULL OR jsonb_typeof(nutrition_table) = 'object')
CHECK (extraction_metadata IS NULL OR jsonb_typeof(extraction_metadata) = 'object')
```

`VARCHAR(30)[]` ya garantiza a nivel de tipo de columna que `allergens` y `traces` solo
contienen arreglos de texto (sin números ni objetos), y `array_position(..., NULL) IS NULL`
evita elementos `NULL` dentro del array. Si más adelante se habilitan filtros por
alérgenos en tiendas virtuales, ambos campos admiten índices `GIN` directamente en
PostgreSQL (`allergens @> ARRAY['milk']::varchar[]`).

### 2. Usar lista (no `dict`) en el `response_schema` de Gemini Flash (Paso D)

Los diccionarios con claves dinámicas (`dict[str, NutrientValue]` / `additionalProperties`)
suelen tener soporte limitado o provocar errores en los *structured outputs* de los LLMs.

Al invocar **Gemini Flash** en el Paso D:
1. Solicita los nutrientes como una **lista tipada** (`list[ExtractedNutrient]`).
2. Convierte esa lista de forma determinista en Python al diccionario `NutritionTable.nutrients`
   antes de devolver el borrador al operador y persistirlo en PostgreSQL.

```python
class ExtractedNutrient(BaseModel):
    """Elemento de lista usado únicamente en el `response_schema` de Gemini Flash."""

    key: str = Field(
        description="Clave canónica en snake_case estilo Open Food Facts (ej. energy_kcal, sugars, sodium)."
    )
    per_100: float | None = Field(default=None, ge=0)
    per_serving: float | None = Field(default=None, ge=0)
    unit: NutrientUnit
    dv_pct: float | None = Field(default=None, ge=0)


class ExtractedNutritionTable(BaseModel):
    basis_unit: Literal["g", "ml"]
    serving: ServingInfo | None = None
    nutrients: list[ExtractedNutrient] = Field(default_factory=list)


class ExtractedLabelPayload(BaseModel):
    """Schema de salida estructurada para la llamada a Gemini Flash (Paso D)."""

    ingredients_text: str | None = None
    allergens: list[AllergenCode] = Field(default_factory=list)
    traces: list[AllergenCode] = Field(default_factory=list)
    nutrition_table: ExtractedNutritionTable | None = None


def to_nutrition_table(extracted: ExtractedNutritionTable) -> NutritionTable:
    """Convierte la lista extraída por Gemini al diccionario normalizado de persistencia."""
    nutrients = {
        item.key.strip().lower(): NutrientValue(
            per_100=item.per_100,
            per_serving=item.per_serving,
            unit=item.unit,
            dv_pct=item.dv_pct,
        )
        for item in extracted.nutrients
        if item.key.strip()
    }
    return NutritionTable(
        basis_unit=extracted.basis_unit,
        serving=extracted.serving,
        nutrients=nutrients,
    )
```
