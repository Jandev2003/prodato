from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ProductImage(Base):
    """Imagen de producto con original en bucket privado y variantes WebP en bucket público."""

    __tablename__ = "product_images"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    product_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    display_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    alt_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    has_transparency: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    # Artefacto original en bucket privado de GCS (alta calidad / re-procesamiento)
    original_object_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    original_mime_type: Mapped[str] = mapped_column(String(50), nullable=False)
    original_width: Mapped[int] = mapped_column(Integer, nullable=False)
    original_height: Mapped[int] = mapped_column(Integer, nullable=False)
    original_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)

    # Variante pública para detalle/catálogo (WebP <= 1200 px)
    webp_object_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    webp_width: Mapped[int] = mapped_column(Integer, nullable=False)
    webp_height: Mapped[int] = mapped_column(Integer, nullable=False)
    webp_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)

    # Variante pública para listados/POS (WebP <= 400 px)
    thumb_object_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    thumb_width: Mapped[int] = mapped_column(Integer, nullable=False)
    thumb_height: Mapped[int] = mapped_column(Integer, nullable=False)
    thumb_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)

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
            "display_order >= 0",
            name="ck_product_images_display_order_non_negative",
        ),
        CheckConstraint(
            "alt_text IS NULL OR btrim(alt_text) <> ''",
            name="ck_product_images_alt_text_not_blank",
        ),
        CheckConstraint(
            "btrim(original_object_key) <> ''",
            name="ck_product_images_original_key_not_blank",
        ),
        CheckConstraint(
            "original_mime_type IN ('image/png', 'image/jpeg', 'image/webp')",
            name="ck_product_images_original_mime_type",
        ),
        CheckConstraint(
            "original_width > 0 AND original_height > 0 AND original_size_bytes > 0",
            name="ck_product_images_original_metrics_positive",
        ),
        CheckConstraint(
            "btrim(webp_object_key) <> ''",
            name="ck_product_images_webp_key_not_blank",
        ),
        CheckConstraint(
            "webp_width > 0 AND webp_height > 0 AND webp_size_bytes > 0",
            name="ck_product_images_webp_metrics_positive",
        ),
        CheckConstraint(
            "btrim(thumb_object_key) <> ''",
            name="ck_product_images_thumb_key_not_blank",
        ),
        CheckConstraint(
            "thumb_width > 0 AND thumb_height > 0 AND thumb_size_bytes > 0",
            name="ck_product_images_thumb_metrics_positive",
        ),
        # Garantiza como máximo una imagen principal por producto sin exigir transparencia obligatoria
        Index(
            "uq_product_images_primary_per_product",
            "product_id",
            unique=True,
            postgresql_where=text("is_primary = true"),
        ),
        Index(
            "ix_product_images_product_order",
            "product_id",
            "display_order",
        ),
    )
