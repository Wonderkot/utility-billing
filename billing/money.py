from decimal import Decimal, InvalidOperation
import re

_SPACES = re.compile(r"[\s  ]+")


def parse_amount(raw: str) -> Decimal:
    """Parse '1 234,56', '-856,80', '1470.00' into Decimal."""
    cleaned = _SPACES.sub("", raw).replace(",", ".")
    try:
        return Decimal(cleaned)
    except InvalidOperation as e:
        raise ValueError(f"Не удалось разобрать сумму: {raw!r}") from e


def format_rub(value: Decimal) -> str:
    """Decimal('2024.8') -> '2 024,80'."""
    sign = "-" if value < 0 else ""
    quantized = abs(value).quantize(Decimal("0.01"))
    integer, fraction = f"{quantized:.2f}".split(".")
    groups = []
    while integer:
        groups.insert(0, integer[-3:])
        integer = integer[:-3]
    return f"{sign}{' '.join(groups)},{fraction}"
