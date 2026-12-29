# tagih

Prototype of a receivables and cash-flow tool for distributors: who owes, who will pay late,
whom to chase this week, whom to stop delivering to on credit. Its one job is to win a paid
two-week diagnostic.

**Read [docs/SPEC.md](docs/SPEC.md) before doing any work.** It is the source of truth for scope,
requirements (FR-xx), data files, ranking rules and build order. If a request conflicts with it,
say so and ask.

## State

Skeleton only. Next is build step 1 in the spec (demo data and CSV import).

FastAPI, SQLite and React (Vite). See [README.md](README.md) to run and test.

Backend files sit directly in `backend/`, React files directly in `frontend/`.
No nested packages and no new dependency without a clear need.

## Hard rules

- Invented data only. Never put real customer, company or personal data in the repo.
- No prospect's name, logo or branding in code, data, UI or commits.
- The tool never lends, holds money, sends messages or decides credit on its own. A person does.
- Figures come from the database. A language model never calculates them.
- Never present model accuracy from public or invented data as what a client will get.
- This is unpaid demo work: build the Must requirements and stop.

## How to work

- State assumptions; ask when the request is ambiguous.
- Write the minimum code that solves the task. No speculative features or abstractions.
- Touch only what the task needs.
- Define how you will verify, then verify before saying it is done.
- Comments are for documentation only. No long narrative comments.
- UI and reminder text are in Bahasa Indonesia; code and docs are in English.
- Commit or push only when asked. No AI attribution or co-author trailers.

## Skills

In `.claude/skills/` (also linked at `.agents/skills/`):

| Skill | Use for |
|---|---|
| `impeccable`, `frontend-design` | Designing and polishing screens |
| `web-design-guidelines` | Reviewing UI for usability and accessibility |
| `test-driven-development` | Ageing, scoring and hold rules |
| `webapp-testing` | Running the demo flow in a browser |
