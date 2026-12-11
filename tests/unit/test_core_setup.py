import json
import logging

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.database import build_connect_args, get_engine
from app.core.logging import configure_logging, get_logger
from app.main import create_app


def _make_settings(*, allowed_origins: list[str] | None = None) -> Settings:
    return Settings(
        _env_file=None,
        ENV="test",
        DEBUG=False,
        DATABASE_URL="postgresql+asyncpg://prodato:prodato@127.0.0.1:5432/prodato_test",
        ALLOWED_ORIGINS=allowed_origins or [],
    )


def test_build_connect_args_enables_tls_only_in_prod() -> None:
    assert build_connect_args("prod") == {"ssl": True}
    assert build_connect_args("dev") == {}
    assert build_connect_args("test") == {}


async def test_health_endpoint_returns_ok_without_initializing_db() -> None:
    get_engine.cache_clear()
    application = create_app(_make_settings())

    async with AsyncClient(
        transport=ASGITransport(app=application),
        base_url="http://testserver",
    ) as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert get_engine.cache_info().currsize == 0


async def test_cors_allows_configured_origin_and_blocks_others() -> None:
    allowed_origin = "https://app.prodato.pe"
    application = create_app(_make_settings(allowed_origins=[allowed_origin]))

    async with AsyncClient(
        transport=ASGITransport(app=application),
        base_url="http://testserver",
    ) as client:
        allowed_response = await client.get(
            "/health",
            headers={"Origin": allowed_origin},
        )
        blocked_response = await client.get(
            "/health",
            headers={"Origin": "https://evil.example"},
        )

    assert allowed_response.headers.get("access-control-allow-origin") == allowed_origin
    assert "access-control-allow-origin" not in blocked_response.headers


def test_configure_logging_prod_emits_json_and_integrates_stdlib(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(env="prod", debug=False, sql_echo=False)

    get_logger("app.test").info("product_checked", barcode="07750182001059")
    logging.getLogger("uvicorn.access").info("GET /health 200")
    logging.getLogger("sqlalchemy.engine").info("SELECT 1")

    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert len(lines) == 2

    app_record = json.loads(lines[0])
    assert app_record["event"] == "product_checked"
    assert app_record["barcode"] == "07750182001059"
    assert app_record["level"] == "info"
    assert app_record["logger"] == "app.test"
    assert "timestamp" in app_record

    uvicorn_record = json.loads(lines[1])
    assert uvicorn_record["event"] == "GET /health 200"
    assert uvicorn_record["logger"] == "uvicorn.access"


def test_configure_logging_dev_and_sql_echo_toggle(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(env="dev", debug=True, sql_echo=True)

    logging.getLogger("sqlalchemy.engine").info("SELECT 1")
    output = capsys.readouterr().out

    assert "SELECT 1" in output
    assert "sqlalchemy.engine" in output
    with pytest.raises(json.JSONDecodeError):
        json.loads(output.strip())


def test_google_genai_settings_load_without_app_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GOOGLE_GENAI_USE_ENTERPRISE", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)

    default_settings = _make_settings()
    assert default_settings.GOOGLE_GENAI_USE_ENTERPRISE is True
    assert default_settings.GOOGLE_CLOUD_PROJECT is None
    assert default_settings.GOOGLE_CLOUD_LOCATION is None

    monkeypatch.setenv("GOOGLE_GENAI_USE_ENTERPRISE", "false")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "prodato-dev")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")

    configured_settings = _make_settings()
    assert configured_settings.GOOGLE_GENAI_USE_ENTERPRISE is False
    assert configured_settings.GOOGLE_CLOUD_PROJECT == "prodato-dev"
    assert configured_settings.GOOGLE_CLOUD_LOCATION == "global"


def test_gemini_model_settings_defaults_and_app_prefix_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("APP_GEMINI_CLASSIFIER_MODEL", raising=False)
    monkeypatch.delenv("APP_GEMINI_IMAGE_MODEL", raising=False)
    monkeypatch.delenv("APP_GEMINI_EXTRACTOR_MODEL", raising=False)

    default_settings = _make_settings()
    assert default_settings.GEMINI_CLASSIFIER_MODEL == "gemini-decision-1"
    assert default_settings.GEMINI_IMAGE_MODEL == "gemini-nano-banana-3"
    assert default_settings.GEMINI_EXTRACTOR_MODEL == "gemini-3.8-flash"

    monkeypatch.setenv("APP_GEMINI_CLASSIFIER_MODEL", "gemini-decision-custom")
    monkeypatch.setenv("APP_GEMINI_IMAGE_MODEL", "gemini-nano-banana-custom")
    monkeypatch.setenv("APP_GEMINI_EXTRACTOR_MODEL", "gemini-flash-custom")

    configured_settings = _make_settings()
    assert configured_settings.GEMINI_CLASSIFIER_MODEL == "gemini-decision-custom"
    assert configured_settings.GEMINI_IMAGE_MODEL == "gemini-nano-banana-custom"
    assert configured_settings.GEMINI_EXTRACTOR_MODEL == "gemini-flash-custom"
