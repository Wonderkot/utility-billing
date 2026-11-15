from dataclasses import dataclass
from datetime import date
import re

WINDOW_DAY = 15

RU_MONTHS = {
    "январь": 1, "февраль": 2, "март": 3, "апрель": 4, "май": 5, "июнь": 6,
    "июль": 7, "август": 8, "сентябрь": 9, "октябрь": 10, "ноябрь": 11, "декабрь": 12,
}


@dataclass(frozen=True, order=True)
class Month:
    year: int
    month: int

    @staticmethod
    def parse(value: str) -> "Month":
        match = re.fullmatch(r"(\d{4})-(\d{2})", value.strip())
        if match is None:
            raise ValueError(f"Ожидается формат YYYY-MM, получено {value!r}")
        month = Month(int(match.group(1)), int(match.group(2)))
        if not 1 <= month.month <= 12:
            raise ValueError(f"Некорректный месяц: {value!r}")
        return month

    @staticmethod
    def of(day: date) -> "Month":
        return Month(day.year, day.month)

    def previous(self) -> "Month":
        if self.month == 1:
            return Month(self.year - 1, 12)
        return Month(self.year, self.month - 1)

    def key(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"

    def __str__(self) -> str:
        return self.key()


@dataclass(frozen=True)
class InvoiceWindow:
    """Счёт за месяц M: платёжка за M-1 и письма с 16-го числа M-1 по 15-е число M включительно."""

    invoice_month: Month

    @property
    def bill_period(self) -> Month:
        return self.invoice_month.previous()

    @property
    def start(self) -> date:
        prev = self.invoice_month.previous()
        return date(prev.year, prev.month, WINDOW_DAY + 1)

    @property
    def end(self) -> date:
        return date(self.invoice_month.year, self.invoice_month.month, WINDOW_DAY)

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end


def months_of_year_until(year: int, today: date) -> list[Month]:
    """Все месяцы счёта года, окно которых уже закрылось (15-е число наступило)."""
    result = []
    for m in range(1, 13):
        window = InvoiceWindow(Month(year, m))
        if window.end <= today:
            result.append(window.invoice_month)
    return result


def parse_ru_period(name: str, year: str) -> Month:
    month = RU_MONTHS.get(name.strip().lower())
    if month is None:
        raise ValueError(f"Неизвестный месяц в платёжке: {name!r}")
    return Month(int(year), month)
