from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from app.domain.barcode import Barcode

MAX_NAME_LENGTH = 255
MAX_SHORT_NAME_LENGTH = 40
MAX_PACKAGING_LENGTH = 30
MAX_ALIAS_LENGTH = 100
COUNTRY_CODE_LENGTH = 2


class NetContentUnit(StrEnum):
    ML = "ml"
    L = "l"
    G = "g"
    KG = "kg"
    UNIT = "unit"


class PackagingType(StrEnum):
    """Catálogo cerrado de códigos de envase físico del dominio."""

    CAN = "can"
    PET_BOTTLE = "pet_bottle"
    GLASS_BOTTLE = "glass_bottle"
    BAG = "bag"
    POUCH = "pouch"
    BOX = "box"
    CARTON = "carton"
    JAR = "jar"
    TUB = "tub"
    OTHER = "other"


class InvalidProductError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass
class ProductAlias:
    product_id: UUID
    alias: str
    country_code: str | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=_now)

    def __post_init__(self) -> None:
        self.alias = self.alias.strip()
        if self.country_code is not None:
            self.country_code = self.country_code.strip().upper()
        self._validate()

    def _validate(self) -> None:
        if not self.alias or len(self.alias) > MAX_ALIAS_LENGTH:
            raise InvalidProductError(
                f"alias: obligatorio, máx. {MAX_ALIAS_LENGTH} caracteres"
            )
        if self.country_code is None:
            return
        if (
            len(self.country_code) != COUNTRY_CODE_LENGTH
            or not self.country_code.isascii()
            or not self.country_code.isalpha()
        ):
            raise InvalidProductError(
                "country_code: código ISO 3166-1 alpha-2 de 2 letras"
            )


@dataclass
class ProductBarcode:
    """Código de barras GTIN-14 asociado a una presentación de producto."""

    product_id: UUID
    barcode: Barcode
    is_primary: bool = False
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=_now)

    def mark_as_primary(self) -> None:
        """Marca el código de barras como principal del producto."""
        self.is_primary = True

    def unmark_as_primary(self) -> None:
        """Quita la marca de código de barras principal."""
        self.is_primary = False


@dataclass
class Product:
    name: str
    id: UUID = field(default_factory=uuid4)
    short_name: str | None = None
    brand_id: UUID | None = None
    category_id: UUID | None = None
    net_content_value: Decimal | None = None
    net_content_unit: NetContentUnit | None = None
    packaging: PackagingType | None = None
    created_at: datetime = field(default_factory=_now)
    updated_at: datetime = field(default_factory=_now)

    def __post_init__(self) -> None:
        self.name = self.name.strip()
        if self.short_name is not None:
            self.short_name = self.short_name.strip()
        if self.packaging is not None and not isinstance(self.packaging, PackagingType):
            normalized_packaging = self.packaging.strip().lower()
            try:
                self.packaging = PackagingType(normalized_packaging)
            except ValueError as exc:
                raise InvalidProductError(
                    f"packaging inválido: {self.packaging!r}"
                ) from exc
        self._validate()

    def _validate(self) -> None:
        if not self.name or len(self.name) > MAX_NAME_LENGTH:
            raise InvalidProductError(
                f"name: obligatorio, máx. {MAX_NAME_LENGTH} caracteres"
            )
        if self.short_name is not None and (
            not self.short_name or len(self.short_name) > MAX_SHORT_NAME_LENGTH
        ):
            raise InvalidProductError(
                f"short_name: no puede estar vacío, máx. {MAX_SHORT_NAME_LENGTH} caracteres"
            )
        if self.packaging is not None and len(self.packaging) > MAX_PACKAGING_LENGTH:
            raise InvalidProductError(
                f"packaging: máx. {MAX_PACKAGING_LENGTH} caracteres"
            )
        if (self.net_content_value is None) != (self.net_content_unit is None):
            raise InvalidProductError(
                "net_content_value y net_content_unit van juntos o ninguno"
            )
        if (
            self.net_content_value is not None
            and self.net_content_value.is_finite()
            and self.net_content_value <= 0
        ):
            raise InvalidProductError("net_content_value debe ser > 0")

    def rename(self, name: str) -> None:
        normalized_name = name.strip()
        if not normalized_name or len(normalized_name) > MAX_NAME_LENGTH:
            raise InvalidProductError(
                f"name: obligatorio, máx. {MAX_NAME_LENGTH} caracteres"
            )

        self.name = normalized_name
        self._touch()

    def set_short_name(self, short_name: str | None) -> None:
        """Asigna o limpia el nombre corto para tickets y pantallas POS."""
        if short_name is None:
            self.short_name = None
            self._touch()
            return

        normalized_short_name = short_name.strip()
        if (
            not normalized_short_name
            or len(normalized_short_name) > MAX_SHORT_NAME_LENGTH
        ):
            raise InvalidProductError(
                f"short_name: no puede estar vacío, máx. {MAX_SHORT_NAME_LENGTH} caracteres"
            )

        self.short_name = normalized_short_name
        self._touch()

    def _touch(self) -> None:
        self._validate()
        self.updated_at = _now()
