from datetime import date, datetime, timedelta, timezone
from email import message_from_bytes, policy
from email.utils import parsedate_to_datetime
import base64
import imaplib
import logging

from billing.mail_item import MailItem, sender_address, sender_matches

log = logging.getLogger(__name__)

_IMAP_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class MailboxError(Exception):
    pass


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


class YandexMailbox:
    def __init__(self, host: str, port: int, user: str, password: str, folders: tuple[str, ...]):
        self._host = host
        self._port = port
        self._user = user
        self._password = password
        self._folders = folders
        self._conn: imaplib.IMAP4_SSL | None = None

    def __enter__(self) -> "YandexMailbox":
        self._conn = imaplib.IMAP4_SSL(self._host, self._port)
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
        criteria = [
            "SINCE", imap_date(since),
            "BEFORE", imap_date(until + timedelta(days=1)),
            *_from_criteria(senders),
        ]
        items = []
        for folder in self._folders:
            status, _ = self._conn.select(encode_folder(folder), readonly=True)
            if status != "OK":
                raise MailboxError(f"Не удалось открыть папку {folder!r}")
            status, data = self._conn.uid("SEARCH", None, *criteria)
            if status != "OK":
                raise MailboxError(f"IMAP SEARCH вернул {status}")
            uids = data[0].split() if data and data[0] else []
            log.info("Папка %s: найдено %d писем (%s .. %s, %s)", folder, len(uids), since, until, ",".join(senders))
            for uid in uids:
                item = self._fetch_one(uid)
                if sender_matches(item.sender, senders):
                    items.append(item)
        return items

    def _fetch_one(self, uid: bytes) -> MailItem:
        status, data = self._conn.uid("FETCH", uid, "(BODY.PEEK[])")
        if status != "OK" or not data or not isinstance(data[0], tuple):
            raise MailboxError(f"Не удалось получить письмо uid={uid!r}")
        message = message_from_bytes(data[0][1], policy=policy.default)
        return MailItem(
            received_at=_message_date(message),
            sender=sender_address(str(message.get("From", ""))),
            subject=str(message.get("Subject", "")),
            message=message,
        )


def _message_date(message) -> datetime:
    raw = message.get("Date")
    if raw:
        try:
            return parsedate_to_datetime(str(raw))
        except (TypeError, ValueError):
            pass
    return datetime.now(timezone.utc)
