from datetime import date, datetime, timedelta, timezone
from email import message_from_bytes, policy
from email.parser import BytesHeaderParser
from email.utils import parsedate_to_datetime
import base64
import imaplib
import logging
import re

from billing.mail_item import MailItem, sender_address, sender_matches

log = logging.getLogger(__name__)

_IMAP_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_FETCH_TOKEN = re.compile(rb'"(?:[^"\\]|\\["\\])*"|[()"]|[^() "]+')
_LITERAL_SIZE = re.compile(rb"\{\d+\}")
_STATUS_DATA_CODE = re.compile(rb"^\S+ (?:OK|NO|BAD) \[(SEARCH|FETCH)(?: .*)?\]")


class MailboxError(Exception):
    pass


class _MailboxIMAP(imaplib.IMAP4_SSL):
    def _get_response(self):
        response = super()._get_response()
        code = _STATUS_DATA_CODE.match(response) if response else None
        if code:
            # imaplib 3.12 кладёт коды статуса и данные команды в общий буфер.
            # Запись из квадратных скобок в строке статуса не является результатом команды.
            name = code[1].decode("ascii")
            bucket = self.untagged_responses.get(name)
            if bucket:
                bucket.pop()
                if not bucket:
                    del self.untagged_responses[name]
        return response


def imap_date(day: date) -> str:
    return f"{day.day:02d}-{_IMAP_MONTHS[day.month - 1]}-{day.year}"


def encode_folder(name: str) -> str:
    """Имя папки в modified UTF-7 (RFC 3501), нужно для кириллических папок."""
    result = []
    buffer = []

    def flush():
        if buffer:
            raw = "".join(buffer).encode("utf-16-be")
            result.append("&" + base64.b64encode(raw).decode("ascii").rstrip("=").replace("/", ",") + "-")
            buffer.clear()

    for ch in name:
        if 0x20 <= ord(ch) <= 0x7E:
            flush()
            result.append("&-" if ch == "&" else ch)
        else:
            buffer.append(ch)
    flush()
    return "".join(result)


def _from_criteria(patterns: tuple[str, ...]) -> list[str]:
    criteria: list[str] = []
    for i, pattern in enumerate(patterns):
        if i < len(patterns) - 1:
            criteria.append("OR")
        criteria += ["FROM", f'"{pattern}"']
    return criteria


def _fetch_section(metadata: bytes, literals: list[bytes], uid: bytes, attribute: bytes) -> tuple[bytes | None] | None:
    number, _, attributes = metadata.partition(b" ")
    if not number.isdigit() or not attributes.startswith(b"(") or not attributes.endswith(b")"):
        return None

    # Сопоставляем пары атрибут-значение на верхнем уровне. FLAGS и ENVELOPE могут содержать UID в своих значениях.
    fields: list[bytes | tuple[bytes] | None] = []
    remaining_literals = iter(literals)
    depth = 0
    for token in _FETCH_TOKEN.findall(attributes[1:-1]):
        if token == b"(":
            if depth == 0:
                fields.append(None)
            depth += 1
        elif token == b")":
            depth -= 1
            if depth < 0:
                return None
        elif token == b'"':
            return None
        elif _LITERAL_SIZE.fullmatch(token):
            literal = next(remaining_literals, None)
            if literal is None:
                return None
            if depth == 0:
                fields.append((literal,))
        elif depth == 0:
            fields.append(token)

    if depth or len(fields) % 2 or next(remaining_literals, None) is not None:
        return None
    values = {}
    for key, value in zip(fields[::2], fields[1::2]):
        if not isinstance(key, bytes) or key.upper() in values:
            return None
        values[key.upper()] = value
    if values.get(b"UID") != uid:
        return None
    value = values.get(attribute)
    if isinstance(value, tuple):
        body = value[0]
    elif isinstance(value, bytes) and value.startswith(b'"'):
        body = re.sub(rb'\\(["\\])', rb'\1', value[1:-1])
    elif attribute in values:
        return (None,)
    else:
        return None
    if attribute == b"BODY[]" and b"RFC822.SIZE" in values:
        size = values[b"RFC822.SIZE"]
        if not isinstance(size, bytes) or not size.isdigit() or int(size) != len(body):
            return (None,)
    return (body,)


class YandexMailbox:
    def __init__(self, host: str, port: int, user: str, password: str, folders: tuple[str, ...]):
        self._host = host
        self._port = port
        self._user = user
        self._password = password
        self._folders = folders
        self._conn: imaplib.IMAP4_SSL | None = None

    def __enter__(self) -> "YandexMailbox":
        self._conn = _MailboxIMAP(self._host, self._port)
        self._conn.login(self._user, self._password)
        return self

    def __exit__(self, *exc) -> None:
        if self._conn is not None:
            try:
                self._conn.logout()
            except (imaplib.IMAP4.error, OSError):
                log.warning("Не удалось корректно закрыть IMAP-соединение")
            self._conn = None

    def fetch(self, since: date, until: date, senders: tuple[str, ...]) -> list[MailItem]:
        """Письма от senders, полученные с since по until включительно. Письма не помечаются прочитанными."""
        if self._conn is None:
            raise MailboxError("IMAP-соединение не открыто")
        dates = [
            "SINCE", imap_date(since),
            "BEFORE", imap_date(until + timedelta(days=1)),
        ]
        from_criteria = _from_criteria(senders)
        items = []
        for folder in self._folders:
            status, _ = self._conn.select(encode_folder(folder), readonly=True)
            if status != "OK":
                raise MailboxError(f"Не удалось открыть папку {folder!r}")
            self._conn.response("SEARCH")
            status, data = self._conn.uid("SEARCH", *dates, *from_criteria)
            check_from_header = bool(from_criteria) and status == "NO"
            if check_from_header:
                log.warning("IMAP SEARCH по отправителям в папке %r вернул NO: %r. Повторяем поиск по датам", folder, data)
                # imaplib сохраняет нетегированные результаты SEARCH после NO.
                self._conn.response("SEARCH")
                status, data = self._conn.uid("SEARCH", *dates)
            if status != "OK":
                raise MailboxError(f"IMAP SEARCH в папке {folder!r} вернул {status}: {data!r}")
            if not data or len(data) != 1 or not isinstance(data[0], bytes):
                raise MailboxError(f"IMAP SEARCH в папке {folder!r} не вернул однозначный результат")
            uids = data[0].split()
            if any(not uid.isdigit() or uid.startswith(b"0") for uid in uids):
                raise MailboxError(f"IMAP SEARCH в папке {folder!r} вернул некорректный UID")
            log.info("Папка %s: найдено %d кандидатов (%s .. %s)", folder, len(uids), since, until)
            for uid in uids:
                if check_from_header:
                    raw_header = self._fetch_body(folder, uid, "HEADER")
                    header = BytesHeaderParser(policy=policy.default).parsebytes(raw_header)
                    sender = _message_sender(header)
                    if not sender_matches(sender, senders):
                        continue
                item = self._fetch_one(folder, uid)
                if check_from_header and item.sender != sender:
                    raise MailboxError(f"IMAP FETCH в папке {folder!r} вернул разные заголовки From для uid={uid!r}")
                if sender_matches(item.sender, senders):
                    items.append(item)
        return items

    def _fetch_body(self, folder: str, uid: bytes, section: str) -> bytes:
        # imaplib может сохранить FETCH, полученный во время другой команды.
        self._conn.response("FETCH")
        status, data = self._conn.uid("FETCH", uid, f"(BODY.PEEK[{section}])")
        operation = f"IMAP FETCH BODY[{section}] в папке {folder!r} для uid={uid!r}"
        if status != "OK":
            raise MailboxError(f"{operation} вернул {status}: {data!r}")

        attribute = f"BODY[{section}]".encode("ascii")
        metadata: list[bytes] = []
        literals: list[bytes] = []
        matches: list[bytes | None] = []
        # Один ответ FETCH заканчивается строкой. Перед ней imaplib отдаёт пары из строки и литерала.
        for part in data or ():
            if isinstance(part, tuple):
                line, literal = part
                metadata.append(line)
                literals.append(literal)
                continue
            if isinstance(part, bytes):
                metadata.append(part)
                match = _fetch_section(b"".join(metadata), literals, uid, attribute)
                if match is not None:
                    matches.append(match[0])
            metadata.clear()
            literals.clear()
        if len(matches) != 1 or matches[0] is None:
            raise MailboxError(f"{operation} не вернул однозначные данные")
        return matches[0]

    def _fetch_one(self, folder: str, uid: bytes) -> MailItem:
        message = message_from_bytes(self._fetch_body(folder, uid, ""), policy=policy.default)
        return MailItem(
            received_at=_message_date(message),
            sender=_message_sender(message),
            subject=str(message.get("Subject", "")),
            message=message,
        )


def _message_sender(message) -> str:
    try:
        raw = str(message.get("From", ""))
    except Exception:  # noqa: BLE001 — структурированный парсер email может падать на повреждённом From.
        raw = next((value for name, value in message.raw_items() if name.lower() == "from"), "")
    return sender_address(raw)


def _message_date(message) -> datetime:
    raw = message.get("Date")
    if raw:
        try:
            return parsedate_to_datetime(str(raw))
        except (TypeError, ValueError):
            pass
    return datetime.now(timezone.utc)
