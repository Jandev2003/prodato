FROM python:3.14.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    PORT=8000

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

# Crea un usuario sin privilegios ni shell interactiva para no ejecutar la app como root
RUN useradd --system --create-home --shell /usr/sbin/nologin appuser

COPY --chown=appuser:appuser . /app

# Ejecuta el proceso final con el usuario sin privilegios
USER appuser

EXPOSE 8000

# Usa PORT inyectado por Cloud Run (8000 por defecto en local) y exec para que Uvicorn reciba SIGTERM
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
