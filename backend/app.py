"""Web server: the API, plus the built React app when it exists."""

import csv
import io
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import assistant
import db
import demo_data
import importer
import predict
import rules

FRONTEND = Path(__file__).parent.parent / "frontend" / "dist"
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    with db.session() as conn:
        empty = not conn.execute("SELECT 1 FROM customers LIMIT 1").fetchone()
    if empty:
        demo_data.load()
    yield


app = FastAPI(title="tagih", lifespan=lifespan)


def load_book(today: date) -> dict[str, dict]:
    """Every customer with invoices, payments, notes and summary, keyed by id."""
    with db.session() as conn:
        customers = db.rows(conn, "SELECT * FROM customers")
        invoices = db.rows(conn, "SELECT * FROM invoices ORDER BY due_date")
        payments = db.rows(conn, "SELECT * FROM payments ORDER BY payment_date")
        notes = db.rows(conn, "SELECT * FROM notes ORDER BY note_id DESC")
    book = {c["customer_id"]: {"customer": c, "invoices": [], "payments": [], "notes": []} for c in customers}
    owner = {}
    for inv in rules.with_balances(invoices, payments, today):
        book[inv["customer_id"]]["invoices"].append(inv)
        owner[inv["invoice_id"]] = inv["customer_id"]
    for payment in payments:
        if payment["invoice_id"] in owner:
            book[owner[payment["invoice_id"]]]["payments"].append(payment)
    for note in notes:
        book[note["customer_id"]]["notes"].append(note)
    for entry in book.values():
        entry["summary"] = rules.summarise(
            entry["customer"], entry["invoices"], entry["payments"], entry["notes"], today)
    return book


def find(book: dict, customer_id: str) -> dict:
    if customer_id not in book:
        raise HTTPException(404, "Pelanggan tidak ditemukan")
    return book[customer_id]


def current_worklist(book: dict) -> list[dict]:
    return rules.worklist([e["summary"] for e in book.values()])


def held(book: dict) -> list[dict]:
    return [e["summary"] for e in book.values()
            if rules.hold_check(e["customer"], e["invoices"], 0)["hold"]]


@app.get("/api/overview")
def overview() -> dict:
    today = date.today()
    book = load_book(today)
    invoices = [i for e in book.values() for i in e["invoices"]]
    queue = current_worklist(book)
    return {
        "as_of": today.isoformat(),
        "owed": sum(i["balance"] for i in invoices),
        "overdue": sum(i["balance"] for i in invoices if i["days_overdue"]),
        "disputed": sum(i["balance"] for i in invoices if i["disputed"]),
        "ageing": rules.ageing(invoices),
        "forecast": rules.forecast({k: e["invoices"] for k, e in book.items()}, today),
        "to_chase": len(queue),
        "high_risk": sum(1 for s in queue if s["score"]["band"] == "Tinggi"),
        "broken": sum(1 for s in queue if s["broken_promise"]),
        "on_hold": len(held(book)),
        "top": queue[:5],
    }


@app.get("/api/worklist")
def worklist() -> list[dict]:
    return current_worklist(load_book(date.today()))


@app.get("/api/worklist.csv")
def worklist_csv() -> Response:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["urutan", "pelanggan", "lewat_jatuh_tempo", "hari_tertua", "skor", "risiko", "janji_terlewat"])
    for rank, s in enumerate(current_worklist(load_book(date.today())), 1):
        # a leading quote stops spreadsheets from running an imported name as a formula
        name = "'" + s["name"] if s["name"].startswith(("=", "+", "-", "@")) else s["name"]
        writer.writerow([rank, name, s["overdue"], s["oldest"], s["score"]["total"], s["score"]["band"],
                         s["broken_promise"] or ""])
    return Response(out.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=daftar-tagih.csv"})


@app.get("/api/customers")
def customers() -> list[dict]:
    book = load_book(date.today())
    return sorted((e["summary"] for e in book.values()), key=lambda s: s["name"])


@app.get("/api/customers/{customer_id}")
def customer(customer_id: str) -> dict:
    entry = find(load_book(date.today()), customer_id)
    with db.session() as conn:
        forecasts = predict.predict_open_invoices(conn, customer_id)
    open_first = sorted(entry["invoices"], key=lambda i: (not i["balance"], i["due_date"]))
    return {
        "summary": entry["summary"],
        "invoices": [{**i, "prediction": forecasts.get(i["invoice_id"])} for i in open_first],
        "payments": entry["payments"][::-1],
        "notes": entry["notes"],
        "median_delay": rules.median_delay(entry["invoices"]),
        "reminder": rules.reminder(entry["customer"], entry["invoices"]),
    }


class Note(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    promise_date: date | None = None


@app.post("/api/customers/{customer_id}/notes", status_code=201)
def add_note(customer_id: str, note: Note) -> dict:
    find(load_book(date.today()), customer_id)
    with db.session() as conn:
        conn.execute("INSERT INTO notes (customer_id, created_on, text, promise_date) VALUES (?,?,?,?)",
                     (customer_id, date.today().isoformat(), note.text,
                      note.promise_date and note.promise_date.isoformat()))
    return {"ok": True}


class Dispute(BaseModel):
    disputed: bool
    reason: str = Field("", max_length=300)


@app.post("/api/invoices/{invoice_id}/dispute")
def dispute(invoice_id: str, body: Dispute) -> dict:
    if body.disputed and not body.reason.strip():
        raise HTTPException(422, "Tulis alasan sengketa")
    with db.session() as conn:
        changed = conn.execute("UPDATE invoices SET disputed=?, dispute_reason=? WHERE invoice_id=?",
                               (body.disputed, body.reason.strip() if body.disputed else None, invoice_id))
        if not changed.rowcount:
            raise HTTPException(404, "Faktur tidak ditemukan")
        db.log(conn, "sengketa", f"{invoice_id}: {'ditandai' if body.disputed else 'dibatalkan'} {body.reason}")
    return {"ok": True}


class Order(BaseModel):
    customer_id: str
    amount: int = Field(gt=0)


@app.post("/api/order-check")
def order_check(order: Order) -> dict:
    entry = find(load_book(date.today()), order.customer_id)
    return rules.hold_check(entry["customer"], entry["invoices"], order.amount)


class Override(Order):
    who: str = Field(min_length=2, max_length=80)
    reason: str = Field(min_length=5, max_length=300)


@app.post("/api/override", status_code=201)
def override(body: Override) -> dict:
    entry = find(load_book(date.today()), body.customer_id)
    with db.session() as conn:
        db.log(conn, "override", f"{entry['customer']['name']} {rules.rupiah(body.amount)} "
                                 f"oleh {body.who}: {body.reason}")
    return {"ok": True}


@app.get("/api/audit")
def audit() -> list[dict]:
    with db.session() as conn:
        return db.rows(conn, "SELECT * FROM audit ORDER BY rowid DESC LIMIT 20")


@app.post("/api/import/{kind}")
def import_file(kind: str, file: UploadFile) -> dict:
    if kind not in importer.FILES:
        raise HTTPException(404, "Jenis file tidak dikenal")
    return importer.import_csv(kind, file.file.read())


@app.post("/api/demo/reset")
def reset_demo() -> dict:
    demo_data.load()
    return {"ok": True}


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=300)


def answer(intent: str, name: str, book: dict) -> dict:
    """Build the reply from the database: a sentence plus the customers it refers to."""

    def listing(text: str, summaries: list[dict] = (), field: str = "overdue") -> dict:
        return {"text": text, "rows": [
            {"customer_id": s["customer_id"], "name": s["name"], "amount": s[field]} for s in summaries[:8]]}

    summaries = [e["summary"] for e in book.values()]
    queue = current_worklist(book)
    if intent == "worklist":
        return listing(f"{len(queue)} pelanggan perlu ditagih. Ini urutan teratas:", queue)
    if intent == "total_owed":
        owed = sum(s["owed"] for s in summaries)
        overdue = sum(i["balance"] for e in book.values() for i in e["invoices"] if i["days_overdue"])
        return listing(f"Total piutang {rules.rupiah(owed)}, lewat jatuh tempo {rules.rupiah(overdue)}.")
    if intent == "customer" and name.strip():
        matches = [s for s in summaries if name.strip().lower() in s["name"].lower()]
        if len(matches) == 1:
            s = matches[0]
            return listing(f"{s['name']}: piutang {rules.rupiah(s['owed'])}, lewat jatuh tempo "
                           f"{rules.rupiah(s['overdue'])}, risiko {s['score']['band'].lower()} "
                           f"({s['score']['total']}).", matches)
        if matches:
            return listing("Ada beberapa pelanggan yang cocok:", matches)
        return listing(f"Tidak ada pelanggan bernama “{name}”.")
    if intent == "holds":
        blocked = sorted(held(book), key=lambda s: -s["overdue"])
        return listing(f"{len(blocked)} pelanggan sebaiknya ditahan pengirimannya:", blocked)
    if intent == "forecast":
        weeks = rules.forecast({k: e["invoices"] for k, e in book.items()}, date.today())["weeks"]
        return listing(f"Perkiraan kas masuk 4 minggu ke depan {rules.rupiah(sum(w['amount'] for w in weeks[:4]))}, "
                       f"13 minggu {rules.rupiah(sum(w['amount'] for w in weeks))}. Ini perkiraan, bukan kepastian.")
    if intent == "broken_promises":
        broken = [s for s in queue if s["broken_promise"]]
        return listing(f"{len(broken)} pelanggan melewati janji bayar:", broken)
    if intent == "disputes":
        disputed = sorted((s for s in summaries if s["disputed"]), key=lambda s: -s["disputed"])
        total = rules.rupiah(sum(s["disputed"] for s in disputed))
        return listing(f"Total dalam sengketa {total}.", disputed, "disputed")
    return listing("Maaf, saya hanya bisa menjawab soal tagihan, piutang, sengketa, penahanan order "
                   "dan perkiraan kas masuk.")


@app.post("/api/ask")
def ask(body: Question) -> dict:
    try:
        route = assistant.classify(body.question)
    except assistant.Unavailable as error:
        raise HTTPException(503, str(error)) from None
    return answer(route["intent"], route["customer_name"], load_book(date.today()))


@app.post("/api/read-document")
def read_document(file: UploadFile) -> dict:
    if file.content_type not in IMAGE_TYPES:
        raise HTTPException(415, "Gunakan foto JPG, PNG, atau WebP")
    image = file.file.read(MAX_IMAGE_BYTES + 1)
    if len(image) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Foto maksimal 5 MB")
    try:
        return assistant.read_document(image, file.content_type)
    except assistant.Unavailable as error:
        raise HTTPException(503, str(error)) from None


class NewInvoice(BaseModel):
    invoice_id: str = Field(min_length=1, max_length=40)
    customer_id: str
    invoice_date: date
    due_date: date
    amount: int = Field(gt=0)


@app.post("/api/invoices", status_code=201)
def add_invoice(body: NewInvoice) -> dict:
    """Save an invoice a person has checked."""
    find(load_book(date.today()), body.customer_id)
    with db.session() as conn:
        if conn.execute("SELECT 1 FROM invoices WHERE invoice_id=?", (body.invoice_id,)).fetchone():
            raise HTTPException(409, "Nomor faktur sudah ada")
        conn.execute("INSERT INTO invoices (invoice_id, customer_id, invoice_date, due_date, amount) "
                     "VALUES (?,?,?,?,?)", (body.invoice_id, body.customer_id, body.invoice_date.isoformat(),
                                            body.due_date.isoformat(), body.amount))
        db.log(conn, "faktur", f"{body.invoice_id} disimpan dari foto atau isian")
    return {"ok": True}


# Mounted last so it does not shadow the API routes.
if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True))
