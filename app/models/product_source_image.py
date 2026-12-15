from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.product_image import (
    ALLOWED_ORIGINAL_MIME_TYPES,
    MAX_MIME_TYPE_LENGTH,
    SourceImageRole,
)
from app.models.base import Base

MAX_ROLE_LENGTH = 20
ALLOWED_MIME_TYPES_SQL = ", ".join(
    repr(mime) for mime in sorted(ALLOWED_ORIGINAL_MIME_TYPES)
)
ALLOWED_ROLES_SQL = ", ".join(repr(role.value) for role in SourceImageRole)


class ProductSourceImage(Base):
    """Foto fuente archivada en bucket privado tras aprobar un borrador de ingesta."""

    __tablename__ = "product_source_images"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    product_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    object_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    mime_type: Mapped[str] = mapped_column(
        String(MAX_MIME_TYPE_LENGTH),
        nullable=False,
    )
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(MAX_ROLE_LENGTH), nullable=False)
    has_nutrition_table: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    has_ingredients: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    quality_score: Mapped[Decimal | None] = mapped_column(
        Numeric(3, 2),
        nullable=True,
    )
    decision_metadata: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "btrim(object_key) <> ''",
            name="object_key_not_blank",
        ),
        CheckConstraint(
            f"mime_type IN ({ALLOWED_MIME_TYPES_SQL})",
            name="mime_type_valid",
        ),
        CheckConstraint(
            "width > 0 AND height > 0 AND size_bytes > 0",
            name="metrics_positive",
        ),
        CheckConstraint(
            f"role IN ({ALLOWED_ROLES_SQL})",
            name="role_valid",
        ),
        CheckConstraint(
            "quality_score IS NULL OR (quality_score >= 0 AND quality_score <= 2)",
            name="quality_score_range",
        ),
        CheckConstraint(
            "decision_metadata IS NULL OR jsonb_typeof(decision_metadata) = 'object'",
            name="decision_metadata_is_object",
        ),
    )
