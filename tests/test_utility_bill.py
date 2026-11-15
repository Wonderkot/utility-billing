import pytest

from billing.periods import Month
from billing.utility_bill import BillParseError, SERVICES, parse_utility_bill
from tests.conftest import ACCOUNT, D, bill_text

EXPECTED = {
    "2026-06": ["18.79", "46.97", "47.58", "386.86", "60.14", "560.34"],
    "2026-08": ["0.00", "47.60", "34.44", "828.12", "0.00", "910.16"],
    "2026-09": ["19.99", "39.51", "43.05", "388.26", "63.99", "554.80"],
    "2026-10": ["24.09", "48.17", "52.27", "450.70", "73.68", "648.91"],
}


@pytest.mark.parametrize("period", sorted(EXPECTED))
def test_shouldParseRealBills(period):
    bill = parse_utility_bill(bill_text(period))

    *lines, total = EXPECTED[period]
    assert bill.header.account == ACCOUNT
    assert bill.header.period == Month.parse(period)
    assert [bill.lines[s] for s in SERVICES] == [D(v) for v in lines]
    assert bill.total == D(total)


def test_shouldIgnoreHeatingAndReferenceTable():
    # В октябре есть «Отопление», а «Холодное водоснабжение»/«Электроснабжение» повторяются в справочной таблице.
    bill = parse_utility_bill(bill_text("2026-10"))

    assert set(bill.lines) == set(SERVICES)
    assert bill.lines["Холодное водоснабжение"] == D("48.17")


def test_shouldReadNegativeRecalculation():
    text = bill_text("2026-09").replace(
        "Электроснабжение кВтч 96,58 (2) 4,02 388,26 388,26",
        "Электроснабжение кВтч 96,58 (2) 4,02 388,26 -900,00 -511,74",
    )

    bill = parse_utility_bill(text)

    assert bill.lines["Электроснабжение"] == D("-511.74")
    assert bill.total == D("-345.20")


def test_shouldFailWhenServiceMissing():
    text = "\n".join(line for line in bill_text("2026-09").splitlines() if not line.startswith("Водоотведение"))

    with pytest.raises(BillParseError, match="Водоотведение"):
        parse_utility_bill(text)


def test_shouldFailWhenAmountUnreadable():
    text = bill_text("2026-09").replace("Водоотведение м3 1,25 (2) 34,44 43,05 43,05", "Водоотведение м3 1,25 (2) 34,44 43,05 ---")

    with pytest.raises(BillParseError, match="Водоотведение"):
        parse_utility_bill(text)
