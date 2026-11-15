from datetime import date, datetime

from billing.mailer import Mailer
from billing.money import format_rub, parse_amount
from billing.periods import InvoiceWindow, Month, months_of_year_until
from billing.runner import run_backfill, run_month
from billing.sheets import row_values
from tests.conftest import D, FakeMailbox, FakePdf, bill_text, dt, make_bill_item, make_receipt_item, receipt_html

NOW = datetime(2026, 11, 15, 9, 0)


class RecordingMailer(Mailer):
    def __init__(self):
        super().__init__("h", 0, "u", "p", "f")
        self.sent = []

    def send(self, to, subject, body):
        self.sent.append((to, subject, body))


class FakeSheets:
    def __init__(self, conflict=False):
        self.rows = {}
        self._conflict = conflict

    def upsert(self, calc, calculated_at):
        self.rows[calc.invoice_month.key()] = row_values(calc, calculated_at)
        return ("конфликт", True) if self._conflict else ("ok", False)


def _negative_bill():
    return bill_text("2026-09").replace(
        "Электроснабжение кВтч 96,58 (2) 4,02 388,26 388,26",
        "Электроснабжение кВтч 96,58 (2) 4,02 388,26 -900,00 -511,74",
    )


def test_shouldBillUtilitiesPlusInternet(cfg):
    pdf = FakePdf({"sep": bill_text("2026-09")})
    mailbox = FakeMailbox([make_bill_item("sep", dt("2026-10-05")), make_receipt_item(receipt_html(), dt("2026-10-13"))])
    mailer, sheets = RecordingMailer(), FakeSheets()

    outcome = run_month(Month(2026, 10), cfg, mailbox, sheets, mailer, pdf, NOW)

    assert outcome.calculation.invoice_total == D("2024.80")
    to, subject, body = mailer.sent[0]
    assert to == cfg.report_to
    assert "2 024,80" in subject
    assert sheets.rows["2026-10"][9] == 2024.80


def test_shouldBillOnlyInternetWhenUtilitiesNegative(cfg):
    pdf = FakePdf({"sep": _negative_bill()})
    mailbox = FakeMailbox([make_bill_item("sep", dt("2026-10-05")), make_receipt_item(receipt_html(), dt("2026-10-13"))])
    mailer, sheets = RecordingMailer(), FakeSheets()

    outcome = run_month(Month(2026, 10), cfg, mailbox, sheets, mailer, pdf, NOW)

    assert outcome.calculation.invoice_total == D("1470.00")
    assert sheets.rows["2026-10"][7] == -345.20
    assert sheets.rows["2026-10"][10] == "да"
    _, subject, body = mailer.sent[0]
    assert "1 470,00" in subject
    assert "отрицательная" in body


def test_shouldNotInvoiceWhenNegativeAndNoInternet(cfg):
    pdf = FakePdf({"sep": _negative_bill()})
    mailbox = FakeMailbox([make_bill_item("sep", dt("2026-10-05"))])
    mailer = RecordingMailer()

    outcome = run_month(Month(2026, 10), cfg, mailbox, FakeSheets(), mailer, pdf, NOW)

    assert outcome.calculation.invoice_total == D("0")
    assert "не выставлять" in mailer.sent[0][1]


def test_shouldAlertWhenBillMissing(cfg):
    mailer, sheets = RecordingMailer(), FakeSheets()

    outcome = run_month(Month(2026, 10), cfg, FakeMailbox([]), sheets, mailer, FakePdf({}), NOW)

    assert outcome.errors
    assert mailer.sent[0][0] == cfg.alert_to
    assert sheets.rows == {}


def test_shouldAlertWhenPaidRowChanged(cfg):
    pdf = FakePdf({"sep": bill_text("2026-09")})
    mailbox = FakeMailbox([make_bill_item("sep", dt("2026-10-05"))])
    mailer = RecordingMailer()

    run_month(Month(2026, 10), cfg, mailbox, FakeSheets(conflict=True), mailer, pdf, NOW)

    assert mailer.sent[0][0] == cfg.alert_to


def test_shouldBackfillYearWithSingleEmail(cfg):
    texts = {p: bill_text(p) for p in ("2026-06", "2026-08", "2026-09", "2026-10")}
    received = {"2026-06": "2026-07-05", "2026-08": "2026-09-03", "2026-09": "2026-10-05", "2026-10": "2026-11-05"}
    items = [make_bill_item(p, dt(received[p])) for p in texts]
    items.append(make_receipt_item(receipt_html(), dt("2026-10-13")))
    mailer, sheets = RecordingMailer(), FakeSheets()

    outcomes = run_backfill(2026, cfg, FakeMailbox(items), sheets, mailer, FakePdf(texts), NOW)

    assert [str(o.invoice_month) for o in outcomes] == [f"2026-{m:02d}" for m in range(1, 12)]
    totals = {str(o.invoice_month): o.calculation.invoice_total for o in outcomes if o.calculation}
    assert totals == {"2026-07": D("560.34"), "2026-09": D("910.16"), "2026-10": D("2024.80"), "2026-11": D("648.91")}
    assert len(mailer.sent) == 1
    assert mailer.sent[0][0] == cfg.alert_to  # за месяцы без платёжек — ошибки


def test_windowAndMoney():
    window = InvoiceWindow(Month(2026, 1))
    assert (window.start, window.end, window.bill_period) == (date(2025, 12, 16), date(2026, 1, 15), Month(2025, 12))
    assert months_of_year_until(2026, date(2026, 11, 14))[-1] == Month(2026, 10)
    assert months_of_year_until(2026, date(2026, 11, 15))[-1] == Month(2026, 11)
    assert parse_amount("2 417,77") == D("2417.77")
    assert format_rub(D("-1234567.5")) == "-1 234 567,50"
