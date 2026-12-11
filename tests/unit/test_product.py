from decimal import Decimal
from uuid import uuid4

import pytest

from app.domain.barcode import Barcode, InvalidBarcodeError
from app.domain.product import (
    InvalidProductError,
    NetContentUnit,
    PackagingType,
    Product,
    ProductAlias,
    ProductBarcode,
)


def test_barcode_normalizes_ean13_to_gtin14() -> None:
    barcode = Barcode.parse(" 4006381333931 ")

    assert barcode.value == "04006381333931"
    assert str(barcode) == "04006381333931"


def test_barcode_rejects_invalid_check_digit() -> None:
    with pytest.raises(InvalidBarcodeError):
        Barcode.parse("4006381333932")


def test_product_barcode_primary_toggle() -> None:
    product_barcode = ProductBarcode(
        product_id=uuid4(),
        barcode=Barcode.parse("4006381333931"),
    )

    assert product_barcode.is_primary is False

    product_barcode.mark_as_primary()
    assert product_barcode.is_primary is True

    product_barcode.unmark_as_primary()
    assert product_barcode.is_primary is False


def test_product_does_not_require_inline_barcode_and_validates_fields() -> None:
    product = Product(
        name="  Gaseosa Inca Kola Original 500 ml  ",
        short_name="  Inca Kola 500 ml ",
        net_content_value=Decimal(500),
        net_content_unit=NetContentUnit.ML,
        packaging=PackagingType.PET_BOTTLE,
    )

    assert product.name == "Gaseosa Inca Kola Original 500 ml"
    assert product.short_name == "Inca Kola 500 ml"
    assert product.packaging is PackagingType.PET_BOTTLE


def test_product_normalizes_and_validates_packaging() -> None:
    product = Product(
        name="Leche Evaporada Gloria 390 g",
        packaging="  CAN ",  # type: ignore[arg-type]
    )

    assert product.packaging is PackagingType.CAN

    with pytest.raises(InvalidProductError):
        Product(
            name="Yogur Gloria 150 g",
            packaging="cup",  # type: ignore[arg-type]
        )


def test_product_rejects_incomplete_net_content() -> None:
    with pytest.raises(InvalidProductError):
        Product(
            name="Gaseosa Inca Kola 500 ml",
            net_content_value=Decimal(500),
        )


def test_product_alias_normalizes_country_code() -> None:
    alias = ProductAlias(
        product_id=uuid4(),
        alias="  Inca Kola Personal ",
        country_code=" pe ",
    )

    assert alias.alias == "Inca Kola Personal"
    assert alias.country_code == "PE"
