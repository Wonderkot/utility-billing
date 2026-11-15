from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import Decimal
import re

from billing.internet_receipt import parse_internet_receipt
from billing.mail_item import MailItem, sender_matches
from billing.money import format_rub
from billing.periods import InvoiceWindow
from billing.utility_bill import UtilityBill, parse_header, parse_lines


class SourceError(Exception):
    pass


@dataclass
class InternetResult:
    amount: Decimal
    notes: list[str] = field(default_factory=list)


def find_utility_bill(
    items: Iterable[MailItem],
    window: InvoiceWindow,
    senders: tuple[str, ...],
    account: str,
    pdf_to_text: Callable[[bytes], str],
) -> UtilityBill:
    """Самая поздняя платёжка за период window.bill_period по нужному лицевому счёту."""
    filename_pattern = re.compile(rf"^\d{{8}}_{re.escape(account)}\.pdf$", re.IGNORECASE)
    candidates = []
    other_periods = set()
    for item in items:
        if not sender_matches(item.sender, senders):
            continue
        for filename, payload in item.pdf_attachments():
            if filename_pattern.match(filename) is None:
                continue
            text = pdf_to_text(payload)
            header = parse_header(text)
            if header.account != account:
                continue
            if header.period == window.bill_period:
                candidates.append((item.received_at, text, header))
            else:
                other_periods.add(str(header.period))
    if not candidates:
        hint = f" (найдены платёжки за: {', '.join(sorted(other_periods))})" if other_periods else ""
        raise SourceError(
            f"Платёжка за {window.bill_period} не найдена в письмах с {window.start} по {window.end}{hint}"
        )
    _, text, header = max(candidates, key=lambda c: c[0])
    return UtilityBill(header=header, lines=parse_lines(text))


def find_internet(
    items: Iterable[MailItem],
    senders: tuple[str, ...],
    seller_inn: str,
    max_amount: Decimal,
) -> InternetResult:
    """Чек за интернет съёмной квартиры. Чеки дороже max_amount — домашний интернет, пропускаются."""
    found = []
    notes = []
    for item in items:
        if not sender_matches(item.sender, senders):
            continue
        html = item.html_body()
        if html is None:
            continue
        amount = parse_internet_receipt(html, seller_inn)
        if amount is None:
            continue
        if amount > max_amount:
            notes.append(
                f"Пропущен чек за интернет на {format_rub(amount)} от {item.received_at:%d.%m.%Y} "
                f"(больше {format_rub(max_amount)} — домашний интернет)"
            )
            continue
        found.append((item.received_at, amount))
    if not found:
        return InternetResult(Decimal("0"), notes)
    if len(found) > 1:
        dates = ", ".join(f"{d:%d.%m.%Y} — {format_rub(a)}" for d, a in sorted(found))
        notes.append(f"Найдено несколько чеков за интернет ({dates}), взят последний")
    _, amount = max(found, key=lambda f: f[0])
    return InternetResult(amount, notes)
