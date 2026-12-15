from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.product import COUNTRY_CODE_LENGTH
from app.models.base import Base

MAX_WARNING_CODE_LENGTH = 50
MAX_WARNING_CATEGORY_LENGTH = 30
MAX_WARNING_LABEL_LENGTH = 120


class RegulatoryWarning(Base):
    """Catálogo maestro de sellos y advertencias regulatorias por país."""

    __tablename__ = "regulatory_warnings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    country_code: Mapped[str] = mapped_column(
        CHAR(COUNTRY_CODE_LENGTH),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(
        String(MAX_WARNING_CODE_LENGTH),
        nullable=False,
    )
    category: Mapped[str] = mapped_column(
        String(MAX_WARNING_CATEGORY_LENGTH),
        nullable=False,
    )
    label_text: Mapped[str] = mapped_column(
        String(MAX_WARNING_LABEL_LENGTH),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    __table_args__ = (
        UniqueConstraint("country_code", "code"),
        CheckConstraint(
            "country_code ~ '^[A-Z]{2}$'",
            name="country_code_format",
        ),
        CheckConstraint("btrim(code) <> ''", name="code_not_blank"),
        CheckConstraint("btrim(category) <> ''", name="category_not_blank"),
        CheckConstraint("btrim(label_text) <> ''", name="label_text_not_blank"),
    )
