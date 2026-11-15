from datetime import datetime, timedelta, timezone
from decimal import Decimal
from email.message import EmailMessage
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from billing.config import Config  # noqa: E402
from billing.mail_item import MailItem  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
ACCOUNT = "100000001"
MSK = timezone(timedelta(hours=3))


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def bill_text(period: str) -> str:
    return fixture_text(f"bill_{period}.txt")


def receipt_html() -> str:
    return fixture_text("receipt_internet_2026-10-13.html")


def make_bill_item(text_key: str, received: datetime, sender="platezhka@ric018.ru", filename=None) -> MailItem:
    message = EmailMessage()
    message["From"] = sender
    message["Subject"] = "Платёжный документ"
    message.set_content("см. вложение")
    message.add_attachment(
        text_key.encode("utf-8"),
        maintype="application",
        subtype="pdf",
        filename=filename or f"20261001_{ACCOUNT}.PDF",
    )
    return MailItem(received_at=received, sender=sender, subject="Платёжный документ", message=message)


def make_receipt_item(html: str, received: datetime, sender="noreply@saby.ru") -> MailItem:
    message = EmailMessage()
    message["From"] = sender
    message["Subject"] = "Чек"
    message.set_content(html, subtype="html")
    return MailItem(received_at=received, sender=sender, subject="Чек", message=message)


class FakePdf:
    """pdf_to_text для тестов: «PDF» — это ключ, по которому возвращается текст."""

    def __init__(self, texts: dict[str, str]):
        self._texts = texts

    def __call__(self, payload: bytes) -> str:
        return self._texts[payload.decode("utf-8")]


class FakeMailbox:
    def __init__(self, items: list[MailItem]):
        self._items = items

    def fetch(self, since, until, senders):
        return [i for i in self._items if since <= i.received_at.date() <= until]


@pytest.fixture
def cfg() -> Config:
    return Config.from_env({
        "MAIL_USER": "user",
        "MAIL_APP_PASSWORD": "secret",
        "MAIL_FROM": "user@yandex.ru",
        "REPORT_TO": "report@ya.ru",
        "ALERT_TO": "alert@ya.ru",
        "GOOGLE_SA_FILE": "/dev/null",
        "GSHEET_ID": "sheet",
        "UK_ACCOUNT": ACCOUNT,
    })


def dt(day: str) -> datetime:
    return datetime.strptime(day, "%Y-%m-%d").replace(hour=10, tzinfo=MSK)


D = Decimal
