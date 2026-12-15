from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, DateTime, String, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

MAX_BRAND_NAME_LENGTH = 150
MAX_BRAND_SLUG_LENGTH = 150


class Brand(Base):
    """Marca comercial normalizada del catálogo."""

    __tablename__ = "brands"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(
        String(MAX_BRAND_NAME_LENGTH),
        nullable=False,
        unique=True,
    )
    slug: Mapped[str] = mapped_column(
        String(MAX_BRAND_SLUG_LENGTH),
        nullable=False,
        unique=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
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
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
        CheckConstraint("btrim(slug) <> ''", name="slug_not_blank"),
    )
