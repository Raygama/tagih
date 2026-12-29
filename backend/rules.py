"""Money rules from docs/SPEC.md. Pure functions over plain dicts; no database, no model."""

from datetime import date, timedelta
from statistics import median

BUCKETS = ["Belum jatuh tempo", "1–30", "31–60", "61–90", "91–180", "> 180"]
HOLD_AFTER_DAYS = 30
FORECAST_WEEKS = 13


def day(value: str) -> date:
    return date.fromisoformat(value)


def rupiah(amount: int) -> str:
    return "Rp" + f"{amount:,}".replace(",", ".")


def with_balances(invoices: list[dict], payments: list[dict], today: date) -> list[dict]:
    """Invoices with balance, days overdue and, once fully paid, the settlement date."""
    by_invoice: dict[str, list[dict]] = {}
    for p in payments:
        if day(p["payment_date"]) <= today:
            by_invoice.setdefault(p["invoice_id"], []).append(p)
    out = []
    for inv in invoices:
        paid = sorted(by_invoice.get(inv["invoice_id"], []), key=lambda p: p["payment_date"])
        balance = max(0, inv["amount"] - sum(p["amount"] for p in paid))
        out.append({
            **inv,
            "balance": balance,
            "days_overdue": max(0, (today - day(inv["due_date"])).days) if balance else 0,
            "paid_on": paid[-1]["payment_date"] if paid and not balance else None,
        })
    return out


def bucket_of(days_overdue: int) -> int:
    for index, upper in enumerate([0, 30, 60, 90, 180]):
        if days_overdue <= upper:
            return index
    return 5


def ageing(invoices: list[dict]) -> list[dict]:
    totals = [0] * len(BUCKETS)
    for inv in invoices:
        totals[bucket_of(inv["days_overdue"])] += inv["balance"]
    return [{"label": label, "amount": amount} for label, amount in zip(BUCKETS, totals)]


def median_delay(invoices: list[dict]) -> int:
    """Median days late across settled invoices; early payment counts as on time."""
    delays = [max(0, (day(i["paid_on"]) - day(i["due_date"])).days) for i in invoices if i["paid_on"]]
    return round(median(delays)) if delays else 0


def score(customer: dict, invoices: list[dict], today: date) -> dict:
    """Risk score 0-100 in its three parts."""
    oldest = max((i["days_overdue"] for i in invoices if not i["disputed"]), default=0)
    year_ago = today - timedelta(days=365)
    due = [i for i in invoices if year_ago <= day(i["due_date"]) < today]
    late = [i for i in due if i["balance"] or day(i["paid_on"]) > day(i["due_date"])]
    owed = sum(i["balance"] for i in invoices)
    limit = customer["credit_limit"]
    lateness = 40 * min(1, oldest / 90)
    habit = 35 * (len(late) / len(due)) if due else 0
    exposure = 25 * min(1, owed / limit) if limit > 0 else (25 if owed else 0)
    total = round(lateness + habit + exposure)
    return {
        "total": total,
        "band": "Tinggi" if total >= 60 else "Sedang" if total >= 30 else "Rendah",
        "parts": [
            {"label": "Keterlambatan", "points": round(lateness), "max": 40,
             "why": f"Faktur tertua lewat {oldest} hari" if oldest else "Tidak ada faktur lewat jatuh tempo"},
            {"label": "Kebiasaan bayar", "points": round(habit), "max": 35,
             "why": f"{len(late)} dari {len(due)} faktur setahun terakhir terlambat"},
            {"label": "Pemakaian limit", "points": round(exposure), "max": 25,
             "why": f"Piutang {rupiah(owed)} dari limit {rupiah(limit)}"},
        ],
    }


def broken_promise(notes: list[dict], payments: list[dict], overdue: int, today: date) -> dict | None:
    """The latest promise, if its date passed with no payment in between and money is still overdue."""
    promises = [n for n in notes if n["promise_date"]]
    if not promises or not overdue:
        return None
    latest = max(promises, key=lambda n: (n["created_on"], n["note_id"]))
    if day(latest["promise_date"]) >= today:
        return None
    paid = any(latest["created_on"] <= p["payment_date"] <= latest["promise_date"] for p in payments)
    return None if paid else latest


def summarise(customer: dict, invoices: list[dict], payments: list[dict], notes: list[dict], today: date) -> dict:
    overdue = sum(i["balance"] for i in invoices if i["days_overdue"] and not i["disputed"])
    scored = score(customer, invoices, today)
    broken = broken_promise(notes, payments, overdue, today)
    return {
        **customer,
        "owed": sum(i["balance"] for i in invoices),
        "overdue": overdue,
        "disputed": sum(i["balance"] for i in invoices if i["disputed"]),
        "oldest": max((i["days_overdue"] for i in invoices if not i["disputed"]), default=0),
        "score": scored,
        "broken_promise": broken["promise_date"] if broken else None,
        "priority": round(overdue * scored["total"] / 100),
    }


def worklist(summaries: list[dict]) -> list[dict]:
    """Customers to chase: missed promises first, then overdue amount weighted by risk."""
    chase = [s for s in summaries if s["overdue"] > 0]
    return sorted(chase, key=lambda s: (s["broken_promise"] is None, -s["priority"]))


def hold_check(customer: dict, invoices: list[dict], order_amount: int) -> dict:
    owed = sum(i["balance"] for i in invoices)
    oldest = max((i["days_overdue"] for i in invoices), default=0)
    reasons = []
    if oldest > HOLD_AFTER_DAYS:
        reasons.append(f"Ada faktur lewat jatuh tempo {oldest} hari (batas {HOLD_AFTER_DAYS} hari)")
    if owed + order_amount > customer["credit_limit"]:
        reasons.append(
            f"Piutang {rupiah(owed)} ditambah pesanan {rupiah(order_amount)} "
            f"melebihi limit {rupiah(customer['credit_limit'])}"
        )
    return {"hold": bool(reasons), "reasons": reasons, "owed": owed}


def forecast(invoices_by_customer: dict[str, list[dict]], today: date) -> dict:
    """Expected collections per week; disputed and very old debt is reported separately."""
    weeks = [0] * FORECAST_WEEKS
    excluded = 0
    for invoices in invoices_by_customer.values():
        delay = median_delay(invoices)
        for inv in invoices:
            if not inv["balance"]:
                continue
            if inv["disputed"] or inv["days_overdue"] > 180:
                excluded += inv["balance"]
                continue
            expected = max(today, day(inv["due_date"]) + timedelta(days=delay))
            week = (expected - today).days // 7
            if week < FORECAST_WEEKS:
                weeks[week] += inv["balance"]
    return {
        "weeks": [{"start": (today + timedelta(weeks=n)).isoformat(), "amount": a} for n, a in enumerate(weeks)],
        "excluded": excluded,
    }


def reminder(customer: dict, invoices: list[dict]) -> str:
    """Polite reminder for overdue, undisputed invoices; empty when there is nothing to chase."""
    due = sorted((i for i in invoices if i["days_overdue"] and not i["disputed"]), key=lambda i: i["due_date"])
    if not due:
        return ""
    lines = [
        f"- {i['invoice_id']}: {rupiah(i['balance'])} (jatuh tempo {day(i['due_date']):%d/%m/%Y})" for i in due
    ]
    return (
        f"Yth. {customer['name']},\n\n"
        "Semoga usaha Bapak/Ibu lancar. Kami ingin mengingatkan tagihan yang sudah lewat jatuh tempo:\n\n"
        + "\n".join(lines)
        + f"\n\nTotal: {rupiah(sum(i['balance'] for i in due))}\n\n"
        "Mohon informasi tanggal pembayarannya. Bila sudah dibayar, mohon kirimkan bukti transfer. "
        "Terima kasih atas kerja samanya."
    )
