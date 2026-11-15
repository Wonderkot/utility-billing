from dataclasses import dataclass
from decimal import Decimal

from billing.periods import Month
from billing.utility_bill import UtilityBill

ZERO = Decimal("0")


@dataclass(frozen=True)
class Calculation:
    invoice_month: Month
    bill_period: Month
    lines: dict[str, Decimal]
    utilities: Decimal
    internet: Decimal
    invoice_total: Decimal

    @property
    def utilities_negative(self) -> bool:
        return self.utilities < ZERO

    @property
    def should_invoice(self) -> bool:
        return self.invoice_total > ZERO


def calculate(invoice_month: Month, bill: UtilityBill, internet: Decimal) -> Calculation:
    utilities = bill.total
    # Отрицательная коммуналка не уменьшает счёт: УК пересчитает её в следующем месяце.
    billable_utilities = utilities if utilities > ZERO else ZERO
    return Calculation(
        invoice_month=invoice_month,
        bill_period=bill.header.period,
        lines=dict(bill.lines),
        utilities=utilities,
        internet=internet,
        invoice_total=billable_utilities + internet,
    )
