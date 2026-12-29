import sqlite3

import db
import predict


def test_model_bundle_beats_baseline():
    assert predict.is_model_enabled()
    bundle = predict.load_model()
    assert bundle["metrics"]["delay_regression_test"]["beats_baseline"] is True
    assert bundle["metrics"]["late_risk_classification_test"]["beats_baseline"] is True
    assert len(bundle["features"]) == 19
    assert len(bundle["delay_trees"]) > 0
    assert len(bundle["late_trees"]) > 0


def test_predict_distinguishes_slow_vs_reliable_customer():
    reliable_history = [
        {"due_date": "2026-01-15", "clear_date": "2026-01-12", "amount": 10_000_000},
        {"due_date": "2026-02-15", "clear_date": "2026-02-14", "amount": 12_000_000},
        {"due_date": "2026-03-15", "clear_date": "2026-03-13", "amount": 11_000_000},
        {"due_date": "2026-04-15", "clear_date": "2026-04-14", "amount": 10_500_000},
    ]
    slow_history = [
        {"due_date": "2026-01-15", "clear_date": "2026-02-05", "amount": 10_000_000},
        {"due_date": "2026-02-15", "clear_date": "2026-03-10", "amount": 12_000_000},
        {"due_date": "2026-03-15", "clear_date": "2026-04-08", "amount": 11_000_000},
        {"due_date": "2026-04-15", "clear_date": "2026-05-12", "amount": 10_500_000},
    ]
    open_inv = {"invoice_date": "2026-06-01", "due_date": "2026-07-01", "amount": 15_000_000}

    p_rel = predict.predict_invoice(open_inv, reliable_history, [], 10_000_000, as_of_date="2026-06-10")
    p_slow = predict.predict_invoice(open_inv, slow_history, [], 10_000_000, as_of_date="2026-06-10")

    assert p_slow["late_risk"] > p_rel["late_risk"] + 0.3
    assert p_slow["predicted_delay_days"] > p_rel["predicted_delay_days"] + 5
    assert p_slow["label"] == "Dipelajari dari data sampel publik"
    assert 1 <= len(p_slow["reasons"]) <= 3
    assert 1 <= len(p_rel["reasons"]) <= 3


def test_predict_unseen_customer_handles_missing_history():
    open_inv = {"invoice_date": "2026-06-01", "due_date": "2026-06-16", "amount": 5_000_000}
    res = predict.predict_invoice(open_inv, [], [], 10_000_000, as_of_date="2026-06-05")
    assert 0.0 <= res["late_risk"] <= 1.0
    assert res["late_risk_band"] in {"Rendah", "Sedang", "Tinggi"}
    assert len(res["predicted_payment_date"]) == 10
    assert len(res["reasons"]) >= 1


def test_predict_open_invoices_from_sqlite(tmp_path):
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(db.SCHEMA)
    conn.execute(
        "INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?)",
        ("C001", "Toko Maju", "grosir", 50_000_000, 30, "08120000000"),
    )
    conn.executemany(
        "INSERT INTO invoices VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("INV-1", "C001", "2026-01-01", "2026-01-31", 10_000_000, 0, None),
            ("INV-2", "C001", "2026-02-01", "2026-03-03", 12_000_000, 0, None),
            ("INV-3", "C001", "2026-04-01", "2026-05-01", 15_000_000, 0, None),
        ],
    )
    conn.executemany(
        "INSERT INTO payments VALUES (?, ?, ?, ?)",
        [
            ("PAY-1", "INV-1", "2026-02-15", 10_000_000),
            ("PAY-2", "INV-2", "2026-03-20", 12_000_000),
            ("PAY-3", "INV-3", "2026-04-20", 5_000_000),  # partial payment -> still open
        ],
    )
    conn.commit()

    preds = predict.predict_open_invoices(conn, as_of_date="2026-04-25")
    conn.close()

    assert set(preds.keys()) == {"INV-3"}
    assert preds["INV-3"]["predicted_delay_days"] > 0
    assert preds["INV-3"]["late_risk"] > 0.5
