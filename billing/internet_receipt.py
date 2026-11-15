from decimal import Decimal
import html as html_lib
import re

from billing.money import parse_amount

_TAGS = re.compile(r"<[^>]+>")
_STYLE = re.compile(r"<style\b.*?</style>", re.IGNORECASE | re.DOTALL)
_WS = re.compile(r"\s+")
# Регистр важен: в скрытом прехедере есть «Итого 1470.00 руб», а нам нужна строка чека «ИТОГО».
_TOTAL = re.compile(r"ИТОГО\s+(\d[\d\s ]*[.,]\d{2})")
_SERVICE_MARKER = "Услуг связи"


class ReceiptParseError(Exception):
    pass


def html_to_text(html: str) -> str:
    text = _STYLE.sub(" ", html)
    text = _TAGS.sub(" ", text)
    return _WS.sub(" ", html_lib.unescape(text)).strip()


def parse_internet_receipt(html: str, seller_inn: str) -> Decimal | None:
    """Сумма чека за интернет или None, если это чек другого продавца/за другую услугу."""
    text = html_to_text(html)
    if f"ИНН {seller_inn}" not in text or _SERVICE_MARKER not in text:
        return None
    total = _TOTAL.search(text)
    if total is None:
        raise ReceiptParseError("В чеке за интернет не найдена строка «ИТОГО»")
    return parse_amount(total.group(1))
