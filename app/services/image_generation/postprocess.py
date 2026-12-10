"""Paso C del pipeline: limpieza alfa, recorte y variantes WebP con Pillow.

Pendiente de implementación según `docs/product-image-pipeline.md` y `docs/product-images.md`:
- Normalizar orientación EXIF y convertir a `RGBA` dentro de `asyncio.to_thread(...)`.
- Limpiar ruido alfa residual (`alpha <= 10` -> `0`) antes de calcular `alpha.getbbox()`.
- Aplicar padding uniforme (`2–4%`) y generar `web.webp` (1200 px) y `thumb.webp` (400 px).
"""
