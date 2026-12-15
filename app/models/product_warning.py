from uuid import UUID

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.product import COUNTRY_CODE_LENGTH
from app.models.base import Base


class ProductWarning(Base):
    """Relación entre la evaluación regulatoria de un producto por país y sus sellos activos."""

    __tablename__ = "product_warnings"

    product_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    country_code: Mapped[str] = mapped_column(
        CHAR(COUNTRY_CODE_LENGTH),
        nullable=False,
    )
    warning_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("regulatory_warnings.id", ondelete="RESTRICT"),
        primary_key=True,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["product_id", "country_code"],
            [
                "product_country_compliance.product_id",
                "product_country_compliance.country_code",
            ],
            name="fk_product_warnings_compliance",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "country_code ~ '^[A-Z]{2}$'",
            name="country_code_format",
        ),
        Index(
            "ix_product_warnings_product_country",
            "product_id",
            "country_code",
        ),
        Index(
            "ix_product_warnings_warning_id",
            "warning_id",
        ),
    )
