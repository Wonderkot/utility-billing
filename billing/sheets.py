from datetime import datetime
from decimal import Decimal
import logging

from billing.calc import Calculation
from billing.money import format_rub
from billing.utility_bill import SERVICES

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
HEADER = [
    "Месяц счёта", "Период платёжки", *SERVICES,
    "Коммуналка", "Интернет", "К выставлению", "Коммуналка < 0", "Рассчитано", "Оплачено",
]
# Колонки, которые пишет скрипт: A..L. Колонка M («Оплачено») — только для ручных отметок.
LAST_DATA_COLUMN = "L"
TOTAL_INDEX = HEADER.index("К выставлению")
PAID_INDEX = HEADER.index("Оплачено")
CHECKBOX_ROWS = 1000


def _number(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.01")))


# Локали, где в числах десятичная точка — в формулах там разделитель аргументов «,».
# В остальных (ru_RU, de_DE, ...) десятичная запятая, и аргументы разделяются «;».
_COMMA_ARGUMENT_LOCALES = ("en", "ja", "zh", "ko", "th", "he", "iw", "hi", "ms", "fil", "tl")


def argument_separator(locale: str | None) -> str:
    language = (locale or "en").split("_")[0].lower()
    return "," if language in _COMMA_ARGUMENT_LOCALES else ";"


def summary_values(data_sheet: str, year: int, sep: str) -> list[list]:
    data = f"'{data_sheet}'"
    by_year = f'{data}!A:A{sep}B1&"-*"'
    return [
        ["Год", year],
        ["", ""],
        ["Выставлено", f"=SUMIFS({data}!J:J{sep}{by_year})"],
        ["Оплачено", f"=SUMIFS({data}!J:J{sep}{by_year}{sep}{data}!M:M{sep}TRUE)"],
        ["Не оплачено", "=B3-B4"],
        ["", ""],
        ["Коммуналка (со знаком)", f"=SUMIFS({data}!H:H{sep}{by_year})"],
        ["Интернет", f"=SUMIFS({data}!I:I{sep}{by_year})"],
    ]


def row_values(calc: Calculation, calculated_at: datetime) -> list:
    return [
        calc.invoice_month.key(),
        calc.bill_period.key(),
        *[_number(calc.lines[s]) for s in SERVICES],
        _number(calc.utilities),
        _number(calc.internet),
        _number(calc.invoice_total),
        "да" if calc.utilities_negative else "",
        calculated_at.strftime("%Y-%m-%d %H:%M"),
    ]


class SheetsWriter:
    def __init__(self, sa_file: str, spreadsheet_id: str, worksheet: str, summary_worksheet: str):
        import gspread

        self._gspread = gspread
        client = gspread.service_account(filename=sa_file, scopes=SCOPES)
        self._spreadsheet = client.open_by_key(spreadsheet_id)
        self._worksheet_name = worksheet
        self._summary_name = summary_worksheet
        self._ws = None

    def _worksheet(self):
        if self._ws is not None:
            return self._ws
        try:
            self._ws = self._spreadsheet.worksheet(self._worksheet_name)
        except self._gspread.exceptions.WorksheetNotFound:
            self._ws = self._create_data_sheet()
        # Лист итогов пересоздаётся, если его удалили (например, чтобы обновить формулы).
        self._create_summary_sheet()
        return self._ws

    def _create_data_sheet(self):
        log.info("Создаю лист %s", self._worksheet_name)
        ws = self._spreadsheet.add_worksheet(title=self._worksheet_name, rows=CHECKBOX_ROWS, cols=len(HEADER))
        ws.update(values=[HEADER], range_name="A1", value_input_option="RAW")
        ws.freeze(rows=1)
        self._spreadsheet.batch_update({"requests": [{
            "setDataValidation": {
                "range": {
                    "sheetId": ws.id,
                    "startRowIndex": 1,
                    "endRowIndex": CHECKBOX_ROWS,
                    "startColumnIndex": PAID_INDEX,
                    "endColumnIndex": PAID_INDEX + 1,
                },
                "rule": {"condition": {"type": "BOOLEAN"}, "showCustomUi": True},
            }
        }]})
        return ws

    def _create_summary_sheet(self):
        try:
            self._spreadsheet.worksheet(self._summary_name)
            return
        except self._gspread.exceptions.WorksheetNotFound:
            pass
        log.info("Создаю лист %s", self._summary_name)
        ws = self._spreadsheet.add_worksheet(title=self._summary_name, rows=20, cols=2)
        ws.update(
            values=summary_values(self._worksheet_name, datetime.now().year, argument_separator(self._spreadsheet.locale)),
            range_name="A1",
            value_input_option="USER_ENTERED",
        )

    def upsert(self, calc: Calculation, calculated_at: datetime) -> tuple[str, bool]:
        """Возвращает (статус, конфликт). Конфликт — оплаченная строка, сумма которой изменилась."""
        ws = self._worksheet()
        key = calc.invoice_month.key()
        keys = ws.col_values(1)
        values = row_values(calc, calculated_at)
        if key in keys:
            row = keys.index(key) + 1
            existing = ws.get(f"A{row}:M{row}", value_render_option="UNFORMATTED_VALUE")
            existing = existing[0] if existing else []
            paid = len(existing) > PAID_INDEX and existing[PAID_INDEX] is True
            if paid:
                old_total = existing[TOTAL_INDEX] if len(existing) > TOTAL_INDEX else None
                if old_total == values[TOTAL_INDEX]:
                    return "строка уже отмечена оплаченной, не изменялась", False
                return (
                    f"ВНИМАНИЕ: строка отмечена оплаченной, но пересчёт дал {format_rub(calc.invoice_total)} "
                    f"вместо {old_total} — строка НЕ перезаписана"
                ), True
            status = f"строка {row} обновлена"
        else:
            row = len(keys) + 1
            status = f"добавлена строка {row}"
        ws.update(values=[values], range_name=f"A{row}:{LAST_DATA_COLUMN}{row}", value_input_option="RAW")
        return status, False
