from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.product import COUNTRY_CODE_LENGTH
from app.models.base import Base


class ProductCountryCompliance(Base):
    """Estado de evaluación regulatoria nutricional de un producto por país."""

    __tablename__ = "product_country_compliance"

    product_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("products.id", ondelete="CASCADE"),
        primary_key=True,
    )
    country_code: Mapped[str] = mapped_column(
        CHAR(COUNTRY_CODE_LENGTH),
        primary_key=True,
    )
    is_applicable: Mapped[bool] = mapped_column(Boolean, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "country_code ~ '^[A-Z]{2}$'",
            name="country_code_format",
        ),
    )
