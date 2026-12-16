from dataclasses import dataclass
from decimal import Decimal
import os


class ConfigError(Exception):
    pass


def _csv(value: str) -> tuple[str, ...]:
    return tuple(item.strip().lower() for item in value.split(",") if item.strip())


@dataclass(frozen=True)
class Config:
    imap_host: str
    imap_port: int
    imap_folders: tuple[str, ...]
    smtp_host: str
    smtp_port: int
    mail_user: str
    mail_password: str
    mail_from: str
    report_to: str
    alert_to: str
    google_sa_file: str
    gsheet_id: str
    gsheet_worksheet: str
    gsheet_summary_worksheet: str
    uk_senders: tuple[str, ...]
    uk_account: str
    internet_senders: tuple[str, ...]
    internet_seller_inn: str
    internet_max_amount: Decimal

    @staticmethod
    def from_env(env: dict[str, str] | None = None) -> "Config":
        env = dict(os.environ if env is None else env)
        required = [
            "MAIL_USER", "MAIL_APP_PASSWORD", "MAIL_FROM", "REPORT_TO",
            "GSHEET_ID", "UK_ACCOUNT",
        ]
        missing = [name for name in required if not env.get(name)]
        if missing:
            raise ConfigError("Не заданы переменные окружения: " + ", ".join(missing))
        report_to = env["REPORT_TO"]
        return Config(
            imap_host=env.get("IMAP_HOST", "imap.yandex.ru"),
            imap_port=int(env.get("IMAP_PORT", "993")),
            imap_folders=tuple(f.strip() for f in env.get("IMAP_FOLDERS", "billing").split(",") if f.strip()),
            smtp_host=env.get("SMTP_HOST", "smtp.yandex.ru"),
            smtp_port=int(env.get("SMTP_PORT", "465")),
            mail_user=env["MAIL_USER"],
            mail_password=env["MAIL_APP_PASSWORD"],
            mail_from=env["MAIL_FROM"],
            report_to=report_to,
            alert_to=env.get("ALERT_TO") or report_to,
            google_sa_file=env.get("GOOGLE_SA_FILE", "/secrets/sa.json"),
            gsheet_id=env["GSHEET_ID"],
            gsheet_worksheet=env.get("GSHEET_WORKSHEET", "Коммуналка"),
            gsheet_summary_worksheet=env.get("GSHEET_SUMMARY_WORKSHEET", "Итоги"),
            uk_senders=_csv(env.get("UK_SENDERS", "ric018.ru,platezhkaric018@mail.ru")),
            uk_account=env["UK_ACCOUNT"],
            internet_senders=_csv(env.get("INTERNET_SENDERS", "saby.ru")),
            internet_seller_inn=env.get("INTERNET_SELLER_INN", "1831135633"),
            internet_max_amount=Decimal(env.get("INTERNET_MAX_AMOUNT", "5000")),
        )
