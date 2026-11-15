from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from email.utils import parseaddr


@dataclass(frozen=True)
class MailItem:
    received_at: datetime
    sender: str
    subject: str
    message: EmailMessage

    def pdf_attachments(self) -> list[tuple[str, bytes]]:
        result = []
        for part in self.message.iter_attachments():
            filename = part.get_filename() or ""
            is_pdf = part.get_content_type() == "application/pdf" or filename.lower().endswith(".pdf")
            if is_pdf:
                result.append((filename, part.get_payload(decode=True) or b""))
        return result

    def html_body(self) -> str | None:
        body = self.message.get_body(("html",))
        if body is None:
            return None
        return body.get_content()


def sender_address(raw_from: str) -> str:
    return parseaddr(raw_from)[1].strip().lower()


def sender_matches(address: str, patterns: tuple[str, ...]) -> bool:
    """Шаблон с «@» — точный адрес, без «@» — домен (включая поддомены)."""
    address = address.lower()
    domain = address.rpartition("@")[2]
    for pattern in patterns:
        if "@" in pattern:
            if address == pattern:
                return True
        elif domain == pattern or domain.endswith("." + pattern):
            return True
    return False
