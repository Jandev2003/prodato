from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ProductAlias(Base):
    """Sinónimo o apodo de búsqueda asociado a un producto, opcionalmente por país."""

    __tablename__ = "product_aliases"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    product_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    alias: Mapped[str] = mapped_column(String(100), nullable=False)
    country_code: Mapped[str | None] = mapped_column(CHAR(2), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "btrim(alias) <> ''",
            name="ck_product_aliases_alias_not_blank",
        ),
        CheckConstraint(
            "country_code IS NULL OR country_code ~ '^[A-Z]{2}$'",
            name="ck_product_aliases_country_code_format",
        ),
        # Unicidad insensible a mayúsculas por producto y país (NULL cuenta como global)
        Index(
            "uq_product_aliases_product_alias_country",
            "product_id",
            func.lower(alias),
            func.coalesce(country_code, ""),
            unique=True,
        ),
    )
