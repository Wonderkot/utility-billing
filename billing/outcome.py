from dataclasses import dataclass, field

from billing.calc import Calculation
from billing.periods import Month


@dataclass
class MonthOutcome:
    invoice_month: Month
    calculation: Calculation | None = None
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    sheet_status: str = ""
