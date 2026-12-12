"""Paso A del pipeline: selector multimodal con Google Decisions API (`gemini-decision-1`).

Pendiente de implementación según `docs/product-image-pipeline.md`:
- Evaluar las fotos de entrada en una sola llamada vía `google-genai` (`v1beta`)
  con probabilidades calibradas y 0 tokens de salida.
- Clasificar por foto `role` (`front`, `top`, `side`, `back`, `other`), `quality_score`
  y las banderas independientes `has_nutrition_table` y `has_ingredients`.
- Evaluar a nivel de lote `best_front`, `best_top`, `top_visible_in_front`,
  `brand_on_top` y `packaging_guess`.
- Derivar de forma determinista `generation_readiness`, `camera_preset`,
  `fallback_preset`, `recommended_additional_views` y `extraction_indices`
  (fotos deduplicadas para la extracción de etiqueta en el Paso D).
"""
