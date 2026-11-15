import argparse
import logging
import sys
import traceback
from datetime import datetime

from billing.config import Config, ConfigError
from billing.mailbox import YandexMailbox
from billing.mailer import Mailer
from billing.pdf_text import pdf_to_text
from billing.periods import Month
from billing.runner import run_backfill, run_month

log = logging.getLogger("utility-billing")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Расчёт счёта за коммуналку и интернет для жильца")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--period", help="Месяц счёта YYYY-MM (по умолчанию — текущий месяц)")
    mode.add_argument("--backfill", type=int, metavar="YEAR", help="Пересчитать все месяцы счёта за год")
    parser.add_argument("--dry-run", action="store_true", help="Не писать в таблицу, письмо вывести в консоль")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = parse_args(argv)
    try:
        cfg = Config.from_env()
    except ConfigError as e:
        log.error("%s", e)
        return 2

    mailer = Mailer(cfg.smtp_host, cfg.smtp_port, cfg.mail_user, cfg.mail_password, cfg.mail_from, args.dry_run)
    now = datetime.now()
    try:
        sheets = None
        if not args.dry_run:
            from billing.sheets import SheetsWriter

            sheets = SheetsWriter(cfg.google_sa_file, cfg.gsheet_id, cfg.gsheet_worksheet, cfg.gsheet_summary_worksheet)
        with YandexMailbox(cfg.imap_host, cfg.imap_port, cfg.mail_user, cfg.mail_password, cfg.imap_folders) as mailbox:
            if args.backfill:
                outcomes = run_backfill(args.backfill, cfg, mailbox, sheets, mailer, pdf_to_text, now)
                failed = any(o.errors for o in outcomes)
            else:
                month = Month.parse(args.period) if args.period else Month.of(now.date())
                failed = bool(run_month(month, cfg, mailbox, sheets, mailer, pdf_to_text, now).errors)
        return 1 if failed else 0
    except Exception:  # noqa: BLE001 — любой сбой должен дойти до алерта
        details = traceback.format_exc()
        log.error("Сбой выполнения:\n%s", details)
        try:
            mailer.send(cfg.alert_to, "[Коммуналка] СБОЙ скрипта", details)
        except Exception:  # noqa: BLE001
            log.exception("Не удалось отправить алерт")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
