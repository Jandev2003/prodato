from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

MAX_ALLERGEN_CODE_LENGTH = 30


class ProductLabel(Base):
    """Datos estructurados de etiqueta nutricional e ingredientes (relación 1 : 0..1)."""

    __tablename__ = "product_labels"

    product_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("products.id", ondelete="CASCADE"),
        primary_key=True,
    )
    ingredients_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    allergens: Mapped[list[str] | None] = mapped_column(
        ARRAY(String(MAX_ALLERGEN_CODE_LENGTH)),
        nullable=True,
    )
    traces: Mapped[list[str] | None] = mapped_column(
        ARRAY(String(MAX_ALLERGEN_CODE_LENGTH)),
        nullable=True,
    )
    nutrition_table: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    extraction_metadata: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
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
            "ingredients_text IS NULL OR btrim(ingredients_text) <> ''",
            name="ingredients_text_not_blank",
        ),
        CheckConstraint(
            "allergens IS NULL OR array_position(allergens, NULL) IS NULL",
            name="allergens_no_nulls",
        ),
        CheckConstraint(
            "traces IS NULL OR array_position(traces, NULL) IS NULL",
            name="traces_no_nulls",
        ),
        CheckConstraint(
            "nutrition_table IS NULL OR jsonb_typeof(nutrition_table) = 'object'",
            name="nutrition_table_is_object",
        ),
        CheckConstraint(
            "extraction_metadata IS NULL OR jsonb_typeof(extraction_metadata) = 'object'",
            name="extraction_metadata_is_object",
        ),
    )
