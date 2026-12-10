"""Paso A del pipeline: clasificador multimodal (Gemini Flash -> JSON estructurado).

Pendiente de implementación según `docs/product-image-pipeline.md`:
- Clasificar roles de las fotos de entrada (`front`, `top`, `side`, `back`).
- Elegir `camera_preset` y `fallback_preset` dentro de los 3 presets cerrados.
- Extraer `extracted_constraints` (`net_content`, `warnings`, `packaging_guess`).
- Evaluar `generation_readiness` y `recommended_additional_views`.
"""
