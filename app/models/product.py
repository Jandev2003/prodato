from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Product(Base):
    __tablename__ = "products"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    barcode: Mapped[str] = mapped_column(String(14), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    short_name: Mapped[str | None] = mapped_column(String(40), nullable=True)
    brand_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("brands.id"), nullable=True
    )
    category_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("categories.id"), nullable=True
    )
    net_content_value: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 3), nullable=True
    )
    net_content_unit: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
    )
    packaging: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "barcode ~ '^[0-9]{14}$'",
            name="ck_products_barcode_format",
        ),
        CheckConstraint(
            "short_name IS NULL OR btrim(short_name) <> ''",
            name="ck_products_short_name_not_blank",
        ),
        CheckConstraint(
            "(net_content_value IS NULL) = (net_content_unit IS NULL)",
            name="ck_products_net_content_pair",
        ),
        CheckConstraint(
            "net_content_value > 0",
            name="ck_products_net_content_positive",
        ),
    )
