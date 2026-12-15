from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

MAX_ALT_TEXT_LENGTH = 255
MAX_MIME_TYPE_LENGTH = 50
ALLOWED_ORIGINAL_MIME_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})
WEBP_MAX_DIMENSION = 1200
THUMB_MAX_DIMENSION = 400


class CameraPreset(StrEnum):
    """Catálogo cerrado de presets de cámara para la generación de estudio."""

    FRONT_SUBTLE_ELEVATION = "front_subtle_elevation"
    FRONT_MINIMAL = "front_minimal"
    KEEP_ORIGINAL_ANGLE = "keep_original_angle"


class DraftStatus(StrEnum):
    """Estados del ciclo de vida de un borrador en la cola de revisión."""

    PENDING = "pending"
    PROCESSING = "processing"
    PENDING_REVIEW = "pending_review"
    NEEDS_BETTER_INPUT = "needs_better_input"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"
    EXPIRED = "expired"


class SourceImageRole(StrEnum):
    """Rol visual de una foto fuente archivada durante la ingesta del producto."""

    FRONT = "front"
    TOP = "top"
    SIDE = "side"
    BACK = "back"
    OTHER = "other"


class InvalidProductImageError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def build_product_image_keys(
    product_id: UUID,
    image_id: UUID,
    original_extension: str = "png",
) -> tuple[str, str, str]:
    """Construye las claves relativas en GCS para original, web.webp y thumb.webp."""
    normalized_ext = original_extension.strip().lstrip(".").lower()
    if (
        not normalized_ext
        or not normalized_ext.isascii()
        or not normalized_ext.isalnum()
    ):
        raise InvalidProductImageError(
            "original_extension debe contener solo letras o dígitos ASCII"
        )

    prefix = f"products/{product_id}/{image_id}"
    return (
        f"{prefix}/original.{normalized_ext}",
        f"{prefix}/web.webp",
        f"{prefix}/thumb.webp",
    )


@dataclass(frozen=True)
class ImageArtifact:
    """Metadatos de un artefacto físico almacenado en Google Cloud Storage."""

    object_key: str
    width: int
    height: int
    size_bytes: int

    def __post_init__(self) -> None:
        normalized_key = self.object_key.strip()
        object.__setattr__(self, "object_key", normalized_key)

        if not normalized_key:
            raise InvalidProductImageError("object_key no puede estar vacío")
        if normalized_key.startswith("/") or "://" in normalized_key:
            raise InvalidProductImageError(
                "object_key debe ser una clave relativa en GCS, no una URL ni ruta absoluta"
            )
        if self.width <= 0 or self.height <= 0:
            raise InvalidProductImageError("width y height deben ser mayores a 0")
        if self.size_bytes <= 0:
            raise InvalidProductImageError("size_bytes debe ser mayor a 0")


@dataclass
class ProductImage:
    """Imagen de un producto con su original privado y variantes públicas en WebP."""

    product_id: UUID
    original: ImageArtifact
    original_mime_type: str
    webp: ImageArtifact
    thumb: ImageArtifact
    id: UUID = field(default_factory=uuid4)
    is_primary: bool = False
    display_order: int = 0
    alt_text: str | None = None
    has_transparency: bool = False
    created_at: datetime = field(default_factory=_now)
    updated_at: datetime = field(default_factory=_now)

    def __post_init__(self) -> None:
        self.original_mime_type = self.original_mime_type.strip().lower()
        if self.alt_text is not None:
            self.alt_text = self.alt_text.strip()
        self._validate()

    def _validate(self) -> None:
        if (
            self.original_mime_type not in ALLOWED_ORIGINAL_MIME_TYPES
            or len(self.original_mime_type) > MAX_MIME_TYPE_LENGTH
        ):
            raise InvalidProductImageError(
                "original_mime_type debe ser image/png, image/jpeg o image/webp"
            )
        if self.display_order < 0:
            raise InvalidProductImageError("display_order debe ser >= 0")
        if self.alt_text is not None and (
            not self.alt_text or len(self.alt_text) > MAX_ALT_TEXT_LENGTH
        ):
            raise InvalidProductImageError(
                f"alt_text: no puede estar vacío, máx. {MAX_ALT_TEXT_LENGTH} caracteres"
            )

        keys = {
            self.original.object_key,
            self.webp.object_key,
            self.thumb.object_key,
        }
        if len(keys) != 3:
            raise InvalidProductImageError(
                "Las claves de original, webp y thumb deben ser distintas"
            )

    def mark_as_primary(self) -> None:
        """Marca la imagen como principal dentro de la galería del producto."""
        self.is_primary = True
        self._touch()

    def unmark_as_primary(self) -> None:
        """Quita la marca de imagen principal."""
        self.is_primary = False
        self._touch()

    def set_alt_text(self, alt_text: str | None) -> None:
        """Asigna o limpia el texto alternativo de accesibilidad."""
        if alt_text is None:
            self.alt_text = None
            self._touch()
            return

        normalized_alt = alt_text.strip()
        if not normalized_alt or len(normalized_alt) > MAX_ALT_TEXT_LENGTH:
            raise InvalidProductImageError(
                f"alt_text: no puede estar vacío, máx. {MAX_ALT_TEXT_LENGTH} caracteres"
            )

        self.alt_text = normalized_alt
        self._touch()

    def set_display_order(self, display_order: int) -> None:
        """Actualiza el orden de aparición en la galería del producto."""
        if display_order < 0:
            raise InvalidProductImageError("display_order debe ser >= 0")

        self.display_order = display_order
        self._touch()

    def _touch(self) -> None:
        self._validate()
        self.updated_at = _now()
