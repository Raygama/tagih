"""CSV import (FR-01): load good rows, report bad ones with row number and reason."""

import csv
import io
import sqlite3
from datetime import date

import db


def text(value: str) -> str:
    if not value:
        raise ValueError("kosong")
    return value


def money(value: str) -> int:
    if not value.isdigit():
        raise ValueError("harus rupiah bulat tanpa titik atau koma")
    return int(value)


def iso_date(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError("tanggal harus YYYY-MM-DD") from None


def flag(value: str) -> int:
    if value.lower() not in ("", "0", "1", "true", "false"):
        raise ValueError("isi 0 atau 1")
    return int(value.lower() in ("1", "true"))


def optional(value: str) -> str | None:
    return value or None


FILES = {
    "customers": {"customer_id": text, "name": text, "type": optional, "credit_limit": money,
                  "payment_term_days": money, "phone": optional},
    "invoices": {"invoice_id": text, "customer_id": text, "invoice_date": iso_date, "due_date": iso_date,
                 "amount": money, "disputed": flag, "dispute_reason": optional},
    "payments": {"payment_id": text, "invoice_id": text, "payment_date": iso_date, "amount": money},
}


def import_csv(kind: str, content: bytes) -> dict:
    columns = FILES[kind]
    try:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
        missing = [c for c in columns if c not in (reader.fieldnames or [])]
    except UnicodeDecodeError:
        return {"loaded": 0, "errors": [{"row": 1, "reason": "File harus CSV berenkode UTF-8"}]}
    if missing:
        return {"loaded": 0, "errors": [{"row": 1, "reason": "Kolom tidak ada: " + ", ".join(missing)}]}

    names = list(columns)
    key = names[0]
    sql = (f"INSERT INTO {kind} ({','.join(names)}) VALUES ({','.join('?' * len(names))}) "
           f"ON CONFLICT({key}) DO UPDATE SET {','.join(f'{n}=excluded.{n}' for n in names[1:])}")
    loaded, errors = 0, []
    with db.session() as conn:
        for number, row in enumerate(reader, 2):
            values, column = [], ""
            try:
                for column, parse in columns.items():
                    values.append(parse((row[column] or "").strip()))
                conn.execute(sql, values)
                loaded += 1
            except ValueError as error:
                errors.append({"row": number, "reason": f"{column}: {error}"})
            except sqlite3.IntegrityError:
                parent = "pelanggan" if kind == "invoices" else "faktur"
                errors.append({"row": number, "reason": f"{parent} yang dirujuk tidak ditemukan"})
        db.log(conn, "import", f"{kind}: {loaded} baris dimuat, {len(errors)} ditolak")
    return {"loaded": loaded, "errors": errors}
