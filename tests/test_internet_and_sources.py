import pytest

from billing.internet_receipt import parse_internet_receipt
from billing.periods import InvoiceWindow, Month
from billing.sources import SourceError, find_internet, find_utility_bill
from tests.conftest import ACCOUNT, D, FakePdf, bill_text, dt, make_bill_item, make_receipt_item, receipt_html

INN = "1831135633"
UK = ("ric018.ru", "platezhkaric018@mail.ru")


def test_shouldParseInternetReceipt():
    assert parse_internet_receipt(receipt_html(), INN) == D("1470.00")


def test_shouldIgnoreReceiptOfOtherSeller():
    assert parse_internet_receipt(receipt_html(), "0000000000") is None


def test_shouldSkipExpensiveHomeInternetReceipt():
    home = receipt_html().replace("1 470.00", "6 300.00")
    items = [make_receipt_item(home, dt("2026-10-02")), make_receipt_item(receipt_html(), dt("2026-10-13"))]

    result = find_internet(items, ("saby.ru",), INN, D("5000"))

    assert result.amount == D("1470.00")
    assert any("6 300,00" in n for n in result.notes)


def test_shouldReturnZeroWhenNoInternetReceipt():
    result = find_internet([], ("saby.ru",), INN, D("5000"))

    assert result.amount == D("0")


def test_shouldPickLatestBillForPeriod():
    corrected = bill_text("2026-09").replace("Водоотведение м3 1,25 (2) 34,44 43,05 43,05", "Водоотведение м3 1,25 (2) 34,44 43,05 1,00 44,05")
    pdf = FakePdf({"first": bill_text("2026-09"), "second": corrected, "old": bill_text("2026-08")})
    items = [
        make_bill_item("old", dt("2026-09-20"), sender="sql@ric018.ru"),
        make_bill_item("first", dt("2026-10-05"), sender="platezhkaric018@mail.ru"),
        make_bill_item("second", dt("2026-10-09")),
    ]

    bill = find_utility_bill(items, InvoiceWindow(Month(2026, 10)), UK, ACCOUNT, pdf)

    assert bill.header.period == Month(2026, 9)
    assert bill.lines["Водоотведение"] == D("44.05")


def test_shouldIgnoreForeignSenderAndAttachment():
    pdf = FakePdf({"bill": bill_text("2026-09")})
    items = [
        make_bill_item("bill", dt("2026-10-05"), sender="fake@example.com"),
        make_bill_item("bill", dt("2026-10-05"), filename="20261001_999.PDF"),
    ]

    with pytest.raises(SourceError, match="не найдена"):
        find_utility_bill(items, InvoiceWindow(Month(2026, 10)), UK, ACCOUNT, pdf)


def test_shouldReportOtherPeriodsWhenBillMissing():
    pdf = FakePdf({"old": bill_text("2026-08")})
    items = [make_bill_item("old", dt("2026-10-01"))]

    with pytest.raises(SourceError, match="2026-08"):
        find_utility_bill(items, InvoiceWindow(Month(2026, 10)), UK, ACCOUNT, pdf)
