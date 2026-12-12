"""Procesamiento de imágenes con Pillow en 3 etapas componibles sin trabajo duplicado.

Pendiente de implementación según `docs/product-image-pipeline.md` y `docs/product-images.md`
(todas las operaciones CPU-bound se ejecutan dentro de `asyncio.to_thread(...)`):
- Ingesta: validar bytes reales/MIME (`png`/`jpeg`/`webp`), peso, `MAX_IMAGE_PIXELS`
  y normalizar orientación EXIF (`ImageOps.exif_transpose`) una sola vez al subir.
- Paso C (maestro): convertir a `RGBA`, limpiar ruido alfa (`alpha <= 10` -> `0`),
  verificar transparencia real y recortar con `alpha.getbbox()` + padding (`2–4%`)
  antes de guardar `drafts/{draft_id}/generated.png`.
- Paso 2 (aprobación): generar únicamente `web.webp` (1200 px, q=82) y `thumb.webp`
  (400 px, q=80) desde el maestro ya limpio, sin repetir EXIF, limpieza alfa ni trim.
"""
