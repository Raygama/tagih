# tagih

Prototype of a receivables and cash-flow tool for distributors: who owes, who will pay late,
whom to chase, whom to hold. Requirements are in [docs/SPEC.md](docs/SPEC.md).

**Demo data only.** No real customer data and no prospect's name or logo.

## Setup

```bash
cd backend && uv venv && uv pip install -r requirements.txt
cd ../frontend && npm install
```

## Develop

Run each in its own terminal, then open http://localhost:5173.

```bash
cd backend && .venv/bin/uvicorn app:app --reload --port 8100
cd frontend && npm run dev
```

## Demo (one server)

```bash
cd frontend && npm run build
cd ../backend && .venv/bin/uvicorn app:app --port 8100
```

Open http://localhost:8100.

## Test

```bash
cd backend && .venv/bin/pytest
```

## Folders

| Folder | What is in it |
|---|---|
| `backend/` | `app.py` (web server and API), `db.py` (tables), `test_app.py` |
| `frontend/` | React app; the page is `App.jsx` |
| `data/` | Local database, not committed |
| `docs/` | The spec |

## Status

Skeleton only. Next is build step 1 in the spec: demo data and CSV import.
