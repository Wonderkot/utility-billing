from collections.abc import Callable
from datetime import date, datetime
from typing import Protocol
import logging

from billing.calc import calculate
from billing.config import Config
from billing.internet_receipt import ReceiptParseError
from billing.mail_item import MailItem
from billing.mailer import Mailer
from billing.outcome import MonthOutcome
from billing.periods import InvoiceWindow, Month, months_of_year_until
from billing.report import backfill_body, backfill_subject, month_body, month_subject
from billing.sources import SourceError, find_internet, find_utility_bill
from billing.utility_bill import BillParseError

log = logging.getLogger(__name__)


class Mailbox(Protocol):
    def fetch(self, since: date, until: date, senders: tuple[str, ...]) -> list[MailItem]: ...


class SheetSink(Protocol):
    def upsert(self, calc, calculated_at: datetime) -> tuple[str, bool]: ...


def process_month(
    month: Month,
    mailbox: Mailbox,
    cfg: Config,
    pdf_to_text: Callable[[bytes], str],
) -> MonthOutcome:
    """Расчёт одного месяца счёта без побочных эффектов (кроме чтения почты)."""
    outcome = MonthOutcome(invoice_month=month)
    window = InvoiceWindow(month)
    try:
        uk_items = mailbox.fetch(window.start, window.end, cfg.uk_senders)
        bill = find_utility_bill(uk_items, window, cfg.uk_senders, cfg.uk_account, pdf_to_text)
        internet_items = mailbox.fetch(window.start, window.end, cfg.internet_senders)
        internet = find_internet(internet_items, cfg.internet_senders, cfg.internet_seller_inn, cfg.internet_max_amount)
    except (SourceError, BillParseError, ReceiptParseError) as e:
        outcome.errors.append(str(e))
        return outcome
    outcome.notes += internet.notes
    outcome.calculation = calculate(month, bill, internet.amount)
    return outcome


def store(outcome: MonthOutcome, sheets: SheetSink | None, now: datetime) -> None:
    if sheets is None or outcome.calculation is None:
        return
    try:
        status, conflict = sheets.upsert(outcome.calculation, now)
    except Exception as e:  # noqa: BLE001 — ошибка таблицы не должна терять расчёт, он уйдёт в письме
        log.exception("Ошибка записи в Google-таблицу")
        outcome.errors.append(f"Ошибка записи в Google-таблицу: {e}")
        return
    if conflict:
        outcome.errors.append(status)
    else:
        outcome.sheet_status = status


def run_month(
    month: Month,
    cfg: Config,
    mailbox: Mailbox,
    sheets: SheetSink | None,
    mailer: Mailer,
    pdf_to_text: Callable[[bytes], str],
    now: datetime,
) -> MonthOutcome:
    outcome = process_month(month, mailbox, cfg, pdf_to_text)
    store(outcome, sheets, now)
    recipient = cfg.alert_to if outcome.errors else cfg.report_to
    mailer.send(recipient, month_subject(outcome), month_body(outcome))
    return outcome


def run_backfill(
    year: int,
    cfg: Config,
    mailbox: Mailbox,
    sheets: SheetSink | None,
    mailer: Mailer,
    pdf_to_text: Callable[[bytes], str],
    now: datetime,
) -> list[MonthOutcome]:
    outcomes = []
    for month in months_of_year_until(year, now.date()):
        log.info("Бэкфилл: %s", month)
        outcome = process_month(month, mailbox, cfg, pdf_to_text)
        store(outcome, sheets, now)
        outcomes.append(outcome)
    recipient = cfg.alert_to if any(o.errors for o in outcomes) else cfg.report_to
    mailer.send(recipient, backfill_subject(year, outcomes), backfill_body(year, outcomes))
    return outcomes
