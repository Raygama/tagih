"""Invented demo data, seeded so every run is the same relative to today."""

import random
from datetime import date, timedelta

import db

PLACES = ["Teluk Senja", "Bukit Kenari", "Pasir Jingga", "Kali Embun", "Daun Lontar", "Karang Biru",
          "Padi Perak", "Angin Timur", "Muara Teduh", "Lembah Cemara", "Pulau Rotan", "Sinar Delima"]
KINDS = [("Restoran", "RM"), ("Hotel", "Hotel"), ("Toko", "Toko"), ("Pengolah ikan", "UD"), ("Kafe", "Kedai")]


def build(today: date) -> tuple[list, list, list, list]:
    rng = random.Random(7)
    customers, invoices, payments, notes = [], [], [], []
    names = [(kind, f"{prefix} {place}") for kind, prefix in KINDS for place in PLACES]
    for number, (kind, name) in enumerate(names, 1):
        cid = f"C{number:03d}"
        term = rng.choice([14, 30, 30, 45])
        # habit: typical days late for this customer
        habit = rng.choices([0, 6, 18, 45], weights=[45, 30, 17, 8])[0]
        size = rng.choice([4, 7, 12, 20]) * 1_000_000
        count = 25
        if number == 1:  # large slow payer
            name, habit, size = "Hotel Teluk Senja", 75, 90_000_000
        if number == 2:  # reliable
            habit = 0
        if number == 5:  # over limit
            habit = 6
        history = []
        for n in range(count):
            issued = today - timedelta(days=int(540 * (count - n) / count) + rng.randint(-6, 6))
            due = issued + timedelta(days=term)
            amount = round(size * rng.uniform(0.5, 1.5) / 50_000) * 50_000
            iid = f"INV-{cid}-{n + 1:02d}"
            history.append(amount)
            invoices.append((iid, cid, issued.isoformat(), due.isoformat(), amount, 0, None))
            paid_on = due + timedelta(days=max(-3, habit + rng.randint(-5, 9)))
            if paid_on <= today and not (habit >= 45 and rng.random() < 0.12):
                payments.append((f"PAY-{cid}-{n + 1:02d}", iid, paid_on.isoformat(), amount))
        limit = max(5_000_000, int(sum(history) / count * (2 if number == 5 else 6)))
        customers.append((cid, name, kind, round(limit, -5), term, f"0800-0000-{number:04d}"))

    # a disputed invoice
    disputed = next(i for i, inv in enumerate(invoices) if inv[1] == "C003" and inv[3] < today.isoformat())
    for index in range(len(invoices) - 1, disputed, -1):
        if invoices[index][1] == "C003" and invoices[index][3] < today.isoformat():
            disputed = index
            break
    iid = invoices[disputed][0]
    invoices[disputed] = (*invoices[disputed][:5], 1, "Jumlah barang pada surat jalan berbeda")
    payments[:] = [p for p in payments if p[1] != iid]

    # a broken promise
    late = [i for i in invoices if i[1] == "C004" and i[3] < (today - timedelta(days=20)).isoformat()][-1]
    payments[:] = [p for p in payments if p[1] != late[0]]
    promised = today - timedelta(days=5)
    payments[:] = [p for p in payments
                   if not (p[1].startswith("INV-C004") and p[2] >= (promised - timedelta(days=7)).isoformat())]
    notes.append(("C004", (promised - timedelta(days=7)).isoformat(),
                  "Ditelepon, berjanji transfer penuh.", promised.isoformat()))
    return customers, invoices, payments, notes


def load(today: date | None = None) -> None:
    """Replace all data with the demo set."""
    customers, invoices, payments, notes = build(today or date.today())
    with db.session() as conn:
        for table in ("notes", "payments", "invoices", "customers"):
            conn.execute(f"DELETE FROM {table}")
        conn.executemany("INSERT INTO customers VALUES (?,?,?,?,?,?)", customers)
        conn.executemany("INSERT INTO invoices VALUES (?,?,?,?,?,?,?)", invoices)
        conn.executemany("INSERT INTO payments VALUES (?,?,?,?)", payments)
        conn.executemany("INSERT INTO notes (customer_id, created_on, text, promise_date) VALUES (?,?,?,?)", notes)
        db.log(conn, "demo", "Data contoh dimuat ulang")


if __name__ == "__main__":
    db.init_db()
    load()
    print("Data contoh dimuat.")
