from email.message import EmailMessage
import logging
import smtplib

log = logging.getLogger(__name__)


class Mailer:
    def __init__(self, host: str, port: int, user: str, password: str, sender: str, dry_run: bool = False):
        self._host = host
        self._port = port
        self._user = user
        self._password = password
        self._sender = sender
        self._dry_run = dry_run

    def send(self, to: str, subject: str, body: str) -> None:
        if self._dry_run:
            print(f"--- [dry-run] письмо для {to}\nТема: {subject}\n\n{body}\n---")
            return
        message = EmailMessage()
        message["From"] = self._sender
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        with smtplib.SMTP_SSL(self._host, self._port) as smtp:
            smtp.login(self._user, self._password)
            smtp.send_message(message)
        log.info("Отправлено письмо %r на %s", subject, to)
