from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

import assistant
import db
import rules
from app import app

TODAY = date.today()


def ago(days: int) -> str:
    return (TODAY - timedelta(days=days)).isoformat()


def invoice(iid="A", due=10, amount=1000, disputed=0):
    return {"invoice_id": iid, "customer_id": "C1", "invoice_date": ago(due + 30), "due_date": ago(due),
            "amount": amount, "disputed": disputed}


def payment(iid="A", when=0, amount=1000):
    return {"payment_id": f"P-{iid}-{when}", "invoice_id": iid, "payment_date": ago(when), "amount": amount}


CUSTOMER = {"customer_id": "C1", "name": "Toko Uji", "credit_limit": 2000, "payment_term_days": 30}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    with TestClient(app) as test_client:
        yield test_client


def test_part_payment_reduces_balance():
    [inv] = rules.with_balances([invoice()], [payment(amount=400)], TODAY)
    assert (inv["balance"], inv["days_overdue"], inv["paid_on"]) == (600, 10, None)


def test_ageing_buckets_add_up():
    invoices = rules.with_balances(
        [invoice(str(d), due=d) for d in (-5, 0, 1, 30, 31, 90, 91, 180, 181)], [], TODAY)
    ageing = rules.ageing(invoices)
    assert [b["amount"] for b in ageing] == [2000, 2000, 1000, 1000, 2000, 1000]


def test_score_parts():
    invoices = rules.with_balances([invoice(due=45)], [], TODAY)
    scored = rules.score(CUSTOMER, invoices, TODAY)
    assert [p["points"] for p in scored["parts"]] == [20, 35, 12]
    assert (scored["total"], scored["band"]) == (68, "Tinggi")


def test_hold_after_30_days_or_over_limit():
    fresh = rules.with_balances([invoice(due=30)], [], TODAY)
    old = rules.with_balances([invoice(due=31)], [], TODAY)
    assert not rules.hold_check(CUSTOMER, fresh, 1000)["hold"]
    assert rules.hold_check(CUSTOMER, fresh, 1001)["hold"]
    assert rules.hold_check(CUSTOMER, old, 1)["hold"]


def test_disputed_invoice_is_left_out_of_reminder():
    invoices = rules.with_balances([invoice("A"), invoice("B", disputed=1)], [], TODAY)
    text = rules.reminder(CUSTOMER, invoices)
    assert "- A:" in text and "- B:" not in text


def test_broken_promise_goes_first():
    note = {"note_id": 1, "created_on": ago(10), "promise_date": ago(3)}
    assert rules.broken_promise([note], [], 500, TODAY) == note
    assert rules.broken_promise([note], [payment(when=4)], 500, TODAY) is None
    small = {"overdue": 1, "priority": 1, "broken_promise": ago(3)}
    big = {"overdue": 9, "priority": 9, "broken_promise": None}
    assert rules.worklist([big, small]) == [small, big]


def test_demo_flow(client):
    overview = client.get("/api/overview").json()
    assert overview["owed"] == sum(b["amount"] for b in overview["ageing"])
    queue = client.get("/api/worklist").json()
    assert queue[0]["broken_promise"]
    top = queue[0]["customer_id"]
    detail = client.get(f"/api/customers/{top}").json()
    assert detail["reminder"].startswith("Yth.")
    later = (TODAY + timedelta(days=3)).isoformat()
    assert client.post(f"/api/customers/{top}/notes", json={"text": "Janji", "promise_date": later}).status_code == 201
    assert not client.get(f"/api/customers/{top}").json()["summary"]["broken_promise"]
    assert client.post("/api/order-check", json={"customer_id": "C001", "amount": 1000}).json()["hold"]
    assert client.get("/api/worklist.csv").status_code == 200


def test_predictions_only_on_open_invoices(client):
    invoices = client.get("/api/customers/C001").json()["invoices"]
    assert all(bool(i["prediction"]) == bool(i["balance"]) for i in invoices)


def test_import_reports_bad_rows(client):
    csv = ("customer_id,name,type,credit_limit,payment_term_days,phone\n"
           "Z1,Toko Baru,Toko,1000,30,\nZ2,Toko Salah,Toko,1.000,30,\n")
    result = client.post("/api/import/customers", files={"file": ("c.csv", csv, "text/csv")}).json()
    assert result["loaded"] == 1
    assert result["errors"][0]["row"] == 3


def test_ask_uses_database_figures(client, monkeypatch):
    monkeypatch.setattr(assistant, "classify", lambda q: {"intent": "total_owed", "customer_name": ""})
    owed = client.get("/api/overview").json()["owed"]
    reply = client.post("/api/ask", json={"question": "Berapa piutang kita?"}).json()
    assert rules.rupiah(owed) in reply["text"]


def test_ask_reports_unavailable(client, monkeypatch):
    def fail(question):
        raise assistant.Unavailable("Fitur AI belum aktif")

    monkeypatch.setattr(assistant, "classify", fail)
    assert client.post("/api/ask", json={"question": "Halo apa kabar"}).status_code == 503
