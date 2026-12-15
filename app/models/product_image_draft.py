from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.product import MAX_USER_UID_LENGTH
from app.domain.product_image import CameraPreset, DraftStatus
from app.models.base import Base

MAX_STATUS_LENGTH = 30
MAX_CAMERA_PRESET_LENGTH = 30


class ProductImageDraft(Base):
    """Borrador en cola de revisión para generación de imagen y extracción de etiqueta.

    Almacena las referencias temporales en el bucket privado de GCS
    (`prodato-media-private-dev` / `prodato-media-private`) y el resultado intermedio
    de los Pasos A–D hasta su aprobación o descarte por un operador.
    """

    __tablename__ = "product_image_drafts"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    product_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(MAX_STATUS_LENGTH),
        nullable=False,
        default=DraftStatus.PENDING,
        server_default=text(f"'{DraftStatus.PENDING.value}'"),
    )
    camera_preset: Mapped[str | None] = mapped_column(
        String(MAX_CAMERA_PRESET_LENGTH),
        nullable=True,
    )

    # Lista de fotos fuente temporales en el bucket privado (claves GCS, metadatos y análisis)
    source_images: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    # Clave relativa del PNG RGBA generado en el bucket privado (ej. drafts/{draft_id}/generated.png)
    generated_object_key: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        unique=True,
    )
    # Resultado normalizado del Paso A (Decisions API) y borrador editable del Paso D (etiqueta)
    decision_payload: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    extracted_label: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    reviewed_by: Mapped[str | None] = mapped_column(
        String(MAX_USER_UID_LENGTH),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            f"status IN ({', '.join(repr(status.value) for status in DraftStatus)})",
            name="status_valid",
        ),
        CheckConstraint(
            "camera_preset IS NULL OR "
            "camera_preset IN "
            f"({', '.join(repr(preset.value) for preset in CameraPreset)})",
            name="camera_preset_valid",
        ),
        CheckConstraint(
            "jsonb_typeof(source_images) = 'array'",
            name="source_images_is_array",
        ),
        CheckConstraint(
            "generated_object_key IS NULL OR btrim(generated_object_key) <> ''",
            name="generated_object_key_not_blank",
        ),
        CheckConstraint(
            "decision_payload IS NULL OR jsonb_typeof(decision_payload) = 'object'",
            name="decision_payload_is_object",
        ),
        CheckConstraint(
            "extracted_label IS NULL OR jsonb_typeof(extracted_label) = 'object'",
            name="extracted_label_is_object",
        ),
        CheckConstraint(
            "error_message IS NULL OR btrim(error_message) <> ''",
            name="error_message_not_blank",
        ),
        CheckConstraint(
            "review_notes IS NULL OR btrim(review_notes) <> ''",
            name="review_notes_not_blank",
        ),
        CheckConstraint(
            "reviewed_by IS NULL OR btrim(reviewed_by) <> ''",
            name="reviewed_by_not_blank",
        ),
        Index(
            "ix_product_image_drafts_status_created_at",
            "status",
            "created_at",
        ),
    )
