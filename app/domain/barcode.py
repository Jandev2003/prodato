from dataclasses import dataclass


class InvalidBarcodeError(ValueError):
    pass


@dataclass(frozen=True)
class Barcode:
    value: str  # siempre GTIN-14 normalizado

    @classmethod
    def parse(cls, raw: str) -> Barcode:
        digits = raw.strip()
        if (
            not digits.isascii()
            or not digits.isdigit()
            or len(digits) not in (8, 12, 13, 14)
        ):
            raise InvalidBarcodeError("GTIN debe tener 8, 12, 13 o 14 dígitos")

        # Normaliza el código: EAN-8 / UPC-A / EAN-13 → GTIN-14
        gtin14 = digits.zfill(14)

        if not cls.is_valid_ean14(gtin14):
            raise InvalidBarcodeError("dígito verificador inválido")

        return cls(gtin14)

    @staticmethod
    def is_valid_ean14(value: str) -> bool:
        """Valida el dígito de control módulo 10 de un GTIN de 14 dígitos."""
        if len(value) != 14 or not value.isascii() or not value.isdigit():
            return False

        total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(value[:13]))
        return (10 - total % 10) % 10 == int(value[13])

    def __str__(self) -> str:
        return self.value
