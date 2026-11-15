from dataclasses import dataclass
from decimal import Decimal
import re

from billing.money import parse_amount
from billing.periods import Month, parse_ru_period

# Строки платёжки, которые перевыставляются жильцу. Всё остальное (отопление, ТКО,
# содержание, ОДН и т.д.) игнорируется.
SERVICES: tuple[str, ...] = (
    "ХВС для нужд ГВС",
    "Холодное водоснабжение",
    "Водоотведение",
    "Электроснабжение",
    "Нагрев ХВС для ГВС",
)

_SECTION_START = re.compile(r"^\s*Коммунальные услуги\s*$")
_SECTION_END = re.compile(r"^\s*Итого за\b")
_PERIOD = re.compile(r"Период:\s*([А-Яа-яЁё]+)\s+(\d{4})")
_ACCOUNT = re.compile(r"Лиц\./счет:\s*(\d+)")
# Колонка «Всего» — последнее число в строке. В строках услуг суммы печатаются без
# разделителя тысяч, поэтому достаточно взять последний токен.
_AMOUNT_TOKEN = re.compile(r"^-?\d+,\d{2}$")


class BillParseError(Exception):
    pass


@dataclass(frozen=True)
class BillHeader:
    account: str
    period: Month


@dataclass(frozen=True)
class UtilityBill:
    header: BillHeader
    lines: dict[str, Decimal]

    @property
    def total(self) -> Decimal:
        return sum(self.lines.values(), Decimal("0"))


def parse_header(text: str) -> BillHeader:
    account = _ACCOUNT.search(text)
    if account is None:
        raise BillParseError("Не найден лицевой счёт («Лиц./счет:»)")
    period = _PERIOD.search(text)
    if period is None:
        raise BillParseError("Не найден период («Период:»)")
    try:
        month = parse_ru_period(period.group(1), period.group(2))
    except ValueError as e:
        raise BillParseError(str(e)) from e
    return BillHeader(account=account.group(1), period=month)


def _section_lines(text: str) -> list[str]:
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if _SECTION_START.match(line):
            start = i + 1
            break
    if start is None:
        raise BillParseError("Не найден блок «Коммунальные услуги»")
    section = []
    for line in lines[start:]:
        if _SECTION_END.match(line):
            return section
        section.append(line.strip())
    raise BillParseError("Не найден конец блока «Коммунальные услуги» («Итого за»)")


def parse_lines(text: str) -> dict[str, Decimal]:
    section = _section_lines(text)
    result: dict[str, Decimal] = {}
    missing = []
    for service in SERVICES:
        pattern = re.compile(rf"^{re.escape(service)}\s+\S")
        matches = [line for line in section if pattern.match(line)]
        if not matches:
            missing.append(service)
            continue
        if len(matches) > 1:
            raise BillParseError(f"Строка «{service}» встречается {len(matches)} раза")
        last = matches[0].split()[-1]
        if _AMOUNT_TOKEN.match(last) is None:
            raise BillParseError(f"В строке «{service}» не удалось прочитать сумму: {matches[0]!r}")
        result[service] = parse_amount(last)
    if missing:
        raise BillParseError("Не найдены строки: " + ", ".join(f"«{m}»" for m in missing))
    return result


def parse_utility_bill(text: str) -> UtilityBill:
    return UtilityBill(header=parse_header(text), lines=parse_lines(text))
