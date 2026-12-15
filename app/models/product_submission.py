from datetime import datetime
from enum import StrEnum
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

from app.models.base import Base
from app.models.product_barcode import GTIN14_LENGTH

MAX_SUBMISSION_STATUS_LENGTH = 20


class SubmissionStatus(StrEnum):
    """Estados de moderación para propuestas externas de productos (Fase 2)."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


ALLOWED_SUBMISSION_STATUSES_SQL = ", ".join(
    repr(status.value) for status in SubmissionStatus
)


class ProductSubmission(Base):
    """Propuesta de alta o corrección de producto para moderación (Fase 2)."""

    __tablename__ = "product_submissions"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    product_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    barcode: Mapped[str] = mapped_column(String(GTIN14_LENGTH), nullable=False)
    proposed_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(MAX_SUBMISSION_STATUS_LENGTH),
        nullable=False,
        default=SubmissionStatus.PENDING,
        server_default=text(f"'{SubmissionStatus.PENDING.value}'"),
    )
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint(
            "barcode ~ '^[0-9]{14}$'",
            name="barcode_format",
        ),
        CheckConstraint(
            "jsonb_typeof(proposed_data) = 'object'",
            name="proposed_data_is_object",
        ),
        CheckConstraint(
            f"status IN ({ALLOWED_SUBMISSION_STATUSES_SQL})",
            name="status_valid",
        ),
        CheckConstraint(
            "review_notes IS NULL OR btrim(review_notes) <> ''",
            name="review_notes_not_blank",
        ),
        Index(
            "ix_product_submissions_status_created_at",
            "status",
            "created_at",
        ),
    )
