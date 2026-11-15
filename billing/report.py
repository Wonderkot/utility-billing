from billing.calc import Calculation
from billing.money import format_rub
from billing.outcome import MonthOutcome


def _calculation_block(calc: Calculation) -> list[str]:
    lines = [f"Платёжка за {calc.bill_period}:"]
    for service, amount in calc.lines.items():
        lines.append(f"  {service}: {format_rub(amount)}")
    lines.append(f"Коммуналка итого: {format_rub(calc.utilities)}")
    if calc.utilities_negative:
        lines.append("  ⚠ Коммуналка отрицательная — в счёт не включена (УК пересчитает в следующем месяце)")
    lines.append(f"Интернет: {format_rub(calc.internet)}")
    lines.append("")
    if calc.should_invoice:
        lines.append(f"К ВЫСТАВЛЕНИЮ: {format_rub(calc.invoice_total)} ₽")
    else:
        lines.append("Счёт НЕ выставлять (сумма 0)")
    return lines


def month_subject(outcome: MonthOutcome) -> str:
    calc = outcome.calculation
    if calc is None:
        return f"[Коммуналка] ОШИБКА расчёта за {outcome.invoice_month}"
    if calc.should_invoice:
        suffix = " (коммуналка < 0)" if calc.utilities_negative else ""
        return f"[Коммуналка] {outcome.invoice_month}: выставить {format_rub(calc.invoice_total)} ₽{suffix}"
    return f"[Коммуналка] {outcome.invoice_month}: счёт не выставлять"


def month_body(outcome: MonthOutcome) -> str:
    lines = [f"Счёт за {outcome.invoice_month}", ""]
    if outcome.calculation is not None:
        lines += _calculation_block(outcome.calculation)
    if outcome.errors:
        lines += ["", "Ошибки:"] + [f"  • {e}" for e in outcome.errors]
    if outcome.notes:
        lines += ["", "Заметки:"] + [f"  • {n}" for n in outcome.notes]
    if outcome.sheet_status:
        lines += ["", f"Google-таблица: {outcome.sheet_status}"]
    return "\n".join(lines)


def backfill_subject(year: int, outcomes: list[MonthOutcome]) -> str:
    failed = sum(1 for o in outcomes if o.errors)
    status = f"ошибок: {failed}" if failed else "без ошибок"
    return f"[Коммуналка] Расчёт за {year} год — {len(outcomes)} мес., {status}"


def backfill_body(year: int, outcomes: list[MonthOutcome]) -> str:
    lines = [f"Расчёт по месяцам счёта за {year} год", ""]
    lines.append(f"{'Месяц':<8} {'Коммуналка':>12} {'Интернет':>10} {'К выставл.':>12}")
    for o in outcomes:
        calc = o.calculation
        if calc is None:
            lines.append(f"{str(o.invoice_month):<8} {'ошибка':>12}")
            continue
        mark = " ⚠<0" if calc.utilities_negative else ""
        lines.append(
            f"{str(o.invoice_month):<8} {format_rub(calc.utilities):>12} {format_rub(calc.internet):>10} "
            f"{format_rub(calc.invoice_total):>12}{mark}"
        )
    details = [o for o in outcomes if o.errors or o.notes or o.sheet_status]
    if details:
        lines += ["", "Подробности:"]
        for o in details:
            for e in o.errors:
                lines.append(f"  {o.invoice_month} ОШИБКА: {e}")
            for n in o.notes:
                lines.append(f"  {o.invoice_month}: {n}")
            if o.sheet_status:
                lines.append(f"  {o.invoice_month} таблица: {o.sheet_status}")
    return "\n".join(lines)
