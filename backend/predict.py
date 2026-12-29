"""Offline late-payment and payment-date predictor (FR-15).

Evaluates LightGBM ensembles exported to payment_model.json.gz in pure Python
(no ML runtime dependencies) and computes per-invoice tree-path contributions
for plain-language Bahasa Indonesia reasons.
"""

from __future__ import annotations

import gzip
import json
import math
import sqlite3
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from statistics import median

MODEL_PATH = Path(__file__).parent / "payment_model.json.gz"
MODEL_LABEL = "Dipelajari dari data sampel publik"

# Map fine-grained features to conceptual groups so top reasons don't repeat.
_REASON_GROUPS = {
    "cust_median_delay": "delay_history",
    "cust_mean_delay": "delay_history",
    "cust_recent3_mean_delay": "recent_delay",
    "cust_recent3_median_delay": "recent_delay",
    "cust_last_delay": "recent_delay",
    "cust_delay_trend": "delay_trend",
    "cust_late_rate": "late_habit",
    "cust_very_late_rate": "late_habit",
    "cust_std_delay": "delay_variability",
    "cust_max_delay": "delay_history",
    "cust_past_count": "history_depth",
    "cust_open_count": "open_load",
    "cust_overdue_open_count": "overdue_load",
    "term_days": "term",
    "amount_vs_portfolio_median": "amount_size",
    "amount_vs_cust_median": "amount_size",
    "due_day_of_week": "due_calendar",
    "due_day_of_month": "due_calendar",
    "due_month": "due_calendar",
}


@lru_cache(maxsize=1)
def load_model(path: Path = MODEL_PATH) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def is_model_enabled(path: Path = MODEL_PATH) -> bool:
    """FR-15: only show predictions if the model beat the baseline on public data."""
    if not path.is_file():
        return False
    m = load_model(path).get("metrics", {})
    return bool(
        m.get("delay_regression_test", {}).get("beats_baseline")
        and m.get("late_risk_classification_test", {}).get("beats_baseline")
    )


def _eval_trees(trees: list, x: list[float]) -> tuple[float, float, list[float]]:
    """Evaluate compact LightGBM trees and return (raw_sum, base_value, contribs)."""
    total = 0.0
    base = 0.0
    contribs = [0.0] * len(x)
    for node in trees:
        if not isinstance(node, list):
            base += node
            total += node
            continue
        base += node[3]
        cur = node
        while isinstance(cur, list):
            feat, thresh, miss_mode, cur_val, left, right = cur
            v = x[feat]
            if v is None or math.isnan(v):
                if miss_mode == 2:
                    nxt = left
                elif miss_mode == 3:
                    nxt = right
                else:
                    nxt = left if 0.0 <= thresh else right
            elif v <= thresh:
                nxt = left
            else:
                nxt = right
            nxt_val = nxt[3] if isinstance(nxt, list) else nxt
            contribs[feat] += nxt_val - cur_val
            cur = nxt
        total += cur
    return total, base, contribs


def _parse_date(val: str | date) -> date:
    return val if isinstance(val, date) else date.fromisoformat(val)


def _build_feature_dict(
    invoice: dict,
    past_closed: list[dict],
    other_open: list[dict],
    portfolio_median_amount: float,
    ref_date: date,
) -> dict[str, float]:
    inv_dt = _parse_date(invoice["invoice_date"])
    due_dt = _parse_date(invoice["due_date"])
    amount = float(invoice["amount"])
    term_days = float(max(0, (due_dt - inv_dt).days))

    # Only use past invoices strictly cleared before ref_date.
    past = sorted(
        (
            (_parse_date(r["clear_date"]), _parse_date(r["due_date"]), float(r["amount"]))
            for r in past_closed
            if _parse_date(r["clear_date"]) < ref_date
        ),
        key=lambda item: item[0],
    )

    if past:
        delays = [(clr - due).days for clr, due, _ in past]
        amounts = [a for _, _, a in past]
        n = len(delays)
        med_d = float(median(delays))
        mean_d = sum(delays) / n
        std_d = math.sqrt(sum((d - mean_d) ** 2 for d in delays) / n) if n >= 2 else 0.0
        last_d = float(delays[-1])
        rec3 = delays[-3:]
        rec3_mean = sum(rec3) / len(rec3)
        rec3_med = float(median(rec3))
        trend_d = rec3_mean - mean_d
        late_rate = sum(1 for d in delays if d > 0) / n
        vlate_rate = sum(1 for d in delays if d > 7) / n
        max_d = float(max(delays))
        cust_med_amt = float(median(amounts))
    else:
        n = 0
        med_d = mean_d = std_d = last_d = float("nan")
        rec3_mean = rec3_med = trend_d = float("nan")
        late_rate = vlate_rate = max_d = cust_med_amt = float("nan")

    open_cnt = 0
    overdue_open_cnt = 0
    for r in other_open:
        if _parse_date(r["invoice_date"]) <= ref_date:
            open_cnt += 1
            if _parse_date(r["due_date"]) < ref_date:
                overdue_open_cnt += 1

    port_med = portfolio_median_amount if portfolio_median_amount > 0 else max(amount, 1.0)
    amt_vs_port = math.log1p(max(amount, 0.0) / port_med)
    amt_vs_cust = (
        math.log1p(max(amount, 0.0) / cust_med_amt)
        if not math.isnan(cust_med_amt) and cust_med_amt > 0
        else amt_vs_port
    )

    return {
        "term_days": term_days,
        "due_month": float(due_dt.month),
        "due_day_of_week": float(due_dt.weekday()),
        "due_day_of_month": float(due_dt.day),
        "amount_vs_portfolio_median": amt_vs_port,
        "amount_vs_cust_median": amt_vs_cust,
        "cust_past_count": float(n),
        "cust_median_delay": med_d,
        "cust_mean_delay": mean_d,
        "cust_std_delay": std_d,
        "cust_last_delay": last_d,
        "cust_recent3_mean_delay": rec3_mean,
        "cust_recent3_median_delay": rec3_med,
        "cust_delay_trend": trend_d,
        "cust_late_rate": late_rate,
        "cust_very_late_rate": vlate_rate,
        "cust_max_delay": max_d,
        "cust_open_count": float(open_cnt),
        "cust_overdue_open_count": float(overdue_open_cnt),
    }


def _format_reason(group: str, feats: dict[str, float], direction: int) -> str:
    """Plain-language Bahasa Indonesia explanation for a top feature group."""
    up = direction > 0
    if group == "late_habit":
        pct = round(feats["cust_late_rate"] * 100) if not math.isnan(feats["cust_late_rate"]) else None
        if pct is None:
            return "Belum ada riwayat pembayaran sebelumnya"
        return (
            f"Sering bayar terlambat ({pct}% faktur sebelumnya lewat jatuh tempo)"
            if up
            else f"Riwayat bayar cukup disiplin ({pct}% faktur sebelumnya terlambat)"
        )
    if group == "delay_history":
        med = feats["cust_median_delay"]
        if math.isnan(med):
            return "Belum ada riwayat keterlambatan pelanggan"
        days = round(abs(med))
        if med > 0:
            return f"Biasanya membayar sekitar {days} hari setelah jatuh tempo"
        if med < 0:
            return f"Biasanya membayar sekitar {days} hari sebelum jatuh tempo"
        return "Biasanya membayar tepat pada tanggal jatuh tempo"
    if group == "recent_delay":
        rec = feats["cust_recent3_mean_delay"]
        if math.isnan(rec):
            return "Belum ada riwayat 3 faktur terakhir"
        days = round(abs(rec))
        return (
            f"3 faktur terakhir rata-rata terlambat {days} hari"
            if rec > 0
            else f"3 faktur terakhir dibayar tepat waktu/lebih awal"
        )
    if group == "delay_trend":
        return (
            "Pembayaran terbaru cenderung makin lambat dibanding rata-rata"
            if up
            else "Pembayaran terbaru cenderung lebih cepat dari rata-rata"
        )
    if group == "delay_variability":
        return (
            "Pola waktu pembayaran pelanggan tidak konsisten"
            if up
            else "Pola waktu pembayaran pelanggan stabil"
        )
    if group == "overdue_load":
        cnt = int(feats["cust_overdue_open_count"])
        return (
            f"Masih ada {cnt} faktur lain yang sudah lewat jatuh tempo"
            if cnt > 0
            else "Tidak ada faktur lain yang menunggak"
        )
    if group == "open_load":
        cnt = int(feats["cust_open_count"])
        return (
            f"Pelanggan memiliki {cnt} faktur terbuka lain sekaligus"
            if up and cnt > 0
            else "Jumlah faktur terbuka pelanggan masih rendah"
        )
    if group == "term":
        days = int(feats["term_days"])
        return (
            f"Termin pembayaran {days} hari memengaruhi risiko keterlambatan"
            if up
            else f"Termin pembayaran {days} hari mendukung pelunasan tepat waktu"
        )
    if group == "amount_size":
        return (
            "Nilai faktur relatif besar dibanding biasanya"
            if up
            else "Nilai faktur relatif kecil/wajar dibanding biasanya"
        )
    if group == "history_depth":
        cnt = int(feats["cust_past_count"])
        return (
            f"Riwayat transaksi masih terbatas ({cnt} faktur lunas)"
            if cnt < 5
            else f"Pelanggan sudah memiliki riwayat {cnt} faktur lunas"
        )
    return (
        "Jadwal tanggal jatuh tempo cenderung meningkatkan risiko telat"
        if up
        else "Jadwal tanggal jatuh tempo cenderung mendukung bayar tepat waktu"
    )


def _top_reasons(
    feature_names: list[str],
    feats: dict[str, float],
    late_contribs: list[float],
    delay_contribs: list[float],
    limit: int = 3,
) -> list[str]:
    # Aggregate contributions by conceptual group (prioritize late-risk log-odds + normalized delay).
    group_scores: dict[str, float] = {}
    for name, lc, dc in zip(feature_names, late_contribs, delay_contribs):
        grp = _REASON_GROUPS.get(name, name)
        group_scores[grp] = group_scores.get(grp, 0.0) + lc + (dc / 10.0)

    ranked = sorted(group_scores.items(), key=lambda kv: abs(kv[1]), reverse=True)
    reasons: list[str] = []
    for grp, score in ranked:
        if abs(score) < 0.02:
            continue
        reasons.append(_format_reason(grp, feats, 1 if score > 0 else -1))
        if len(reasons) >= limit:
            break
    if not reasons:
        reasons.append("Berdasarkan pola umum data sampel publik")
    return reasons


def predict_invoice(
    invoice: dict,
    past_closed: list[dict],
    other_open: list[dict],
    portfolio_median_amount: float,
    as_of_date: str | date | None = None,
    model_path: Path = MODEL_PATH,
) -> dict:
    """Predict payment date, late risk and main reasons for one open invoice."""
    bundle = load_model(model_path)
    feature_names = bundle["features"]
    ref_date = _parse_date(as_of_date) if as_of_date else _parse_date(invoice["invoice_date"])
    feats = _build_feature_dict(invoice, past_closed, other_open, portfolio_median_amount, ref_date)
    x_vec = [feats[name] for name in feature_names]

    delay_raw, _, delay_contribs = _eval_trees(bundle["delay_trees"], x_vec)
    late_logit, _, late_contribs = _eval_trees(bundle["late_trees"], x_vec)
    late_prob = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, late_logit))))

    delay_days = round(delay_raw)
    due_dt = _parse_date(invoice["due_date"])
    pred_date = (due_dt + timedelta(days=delay_days)).isoformat()

    if late_prob >= 0.60:
        band = "Tinggi"
    elif late_prob >= 0.30:
        band = "Sedang"
    else:
        band = "Rendah"

    return {
        "predicted_delay_days": delay_days,
        "predicted_delay_days_raw": round(delay_raw, 1),
        "predicted_payment_date": pred_date,
        "late_risk": round(late_prob, 3),
        "late_risk_band": band,
        "reasons": _top_reasons(feature_names, feats, late_contribs, delay_contribs),
        "label": MODEL_LABEL,
    }


def predict_open_invoices(
    conn: sqlite3.Connection,
    customer_id: str | None = None,
    as_of_date: str | date | None = None,
    model_path: Path = MODEL_PATH,
) -> dict[str, dict]:
    """Predict payment dates and late risk for open invoices in tagih.db."""
    if not is_model_enabled(model_path):
        return {}

    ref_dt = _parse_date(as_of_date) if as_of_date else date.today()

    # Portfolio median invoice amount across all invoices for scale-invariant sizing.
    all_amounts = [row[0] for row in conn.execute("SELECT amount FROM invoices WHERE amount > 0")]
    port_median = float(median(all_amounts)) if all_amounts else 1.0

    where = "WHERE i.customer_id = ?" if customer_id else ""
    params = (customer_id,) if customer_id else ()
    rows = conn.execute(
        f"""
        SELECT
            i.invoice_id,
            i.customer_id,
            i.invoice_date,
            i.due_date,
            i.amount,
            COALESCE(SUM(p.amount), 0) AS paid_amount,
            MAX(p.payment_date) AS last_payment_date
        FROM invoices i
        LEFT JOIN payments p ON p.invoice_id = i.invoice_id
        {where}
        GROUP BY i.invoice_id
        """,
        params,
    ).fetchall()

    closed_by_cust: dict[str, list[dict]] = {}
    open_by_cust: dict[str, list[dict]] = {}
    for inv_id, cid, inv_date, due_date, amount, paid_amount, last_pay_date in rows:
        rec = {
            "invoice_id": inv_id,
            "invoice_date": inv_date,
            "due_date": due_date,
            "amount": amount,
        }
        if paid_amount >= amount and last_pay_date:
            rec["clear_date"] = last_pay_date
            closed_by_cust.setdefault(cid, []).append(rec)
        else:
            open_by_cust.setdefault(cid, []).append(rec)

    results: dict[str, dict] = {}
    for cid, open_invs in open_by_cust.items():
        past_closed = closed_by_cust.get(cid, [])
        for inv in open_invs:
            others = [o for o in open_invs if o["invoice_id"] != inv["invoice_id"]]
            results[inv["invoice_id"]] = predict_invoice(
                inv,
                past_closed=past_closed,
                other_open=others,
                portfolio_median_amount=port_median,
                as_of_date=ref_dt,
                model_path=model_path,
            )
    return results
