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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.product import (
    MAX_NAME_LENGTH,
    MAX_PACKAGING_LENGTH,
    MAX_SHORT_NAME_LENGTH,
    MAX_STATUS_LENGTH,
    MAX_USER_UID_LENGTH,
    NetContentUnit,
    PackagingType,
    ProductStatus,
)
from app.models.base import Base

MAX_NET_CONTENT_UNIT_LENGTH = 10


class Product(Base):
    """Ficha canónica de una presentación específica de producto en el catálogo."""

    __tablename__ = "products"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(MAX_NAME_LENGTH), nullable=False)
    short_name: Mapped[str | None] = mapped_column(
        String(MAX_SHORT_NAME_LENGTH),
        nullable=True,
    )
    category_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("categories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    brand_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("brands.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    net_content_value: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 3),
        nullable=True,
    )
    net_content_unit: Mapped[str | None] = mapped_column(
        String(MAX_NET_CONTENT_UNIT_LENGTH),
        nullable=True,
    )
    packaging: Mapped[str | None] = mapped_column(
        String(MAX_PACKAGING_LENGTH),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(MAX_STATUS_LENGTH),
        nullable=False,
        default=ProductStatus.DRAFT,
        server_default=text(f"'{ProductStatus.DRAFT.value}'"),
        index=True,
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
    updated_by: Mapped[str | None] = mapped_column(
        String(MAX_USER_UID_LENGTH),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint(
            "btrim(name) <> ''",
            name="name_not_blank",
        ),
        CheckConstraint(
            "short_name IS NULL OR btrim(short_name) <> ''",
            name="short_name_not_blank",
        ),
        CheckConstraint(
            "(net_content_value IS NULL) = (net_content_unit IS NULL)",
            name="net_content_pair",
        ),
        CheckConstraint(
            "net_content_value > 0",
            name="net_content_positive",
        ),
        CheckConstraint(
            "net_content_unit IS NULL OR "
            "net_content_unit IN "
            f"({', '.join(repr(unit.value) for unit in NetContentUnit)})",
            name="net_content_unit_valid",
        ),
        CheckConstraint(
            "packaging IS NULL OR "
            "packaging IN "
            f"({', '.join(repr(item.value) for item in PackagingType)})",
            name="packaging_valid",
        ),
        CheckConstraint(
            f"status IN ({', '.join(repr(status.value) for status in ProductStatus)})",
            name="status_valid",
        ),
        CheckConstraint(
            "updated_by IS NULL OR btrim(updated_by) <> ''",
            name="updated_by_not_blank",
        ),
    )
