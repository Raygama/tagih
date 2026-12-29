# Receivables and cash-flow tool SRS

Copy of 2026-12-29. Living version: https://claude.ai/artifact/XLVCS3ySe5oTq2DZvttUq6

## Purpose and scope

The tool shows a distributor who owes money, who is likely to pay late, whom to chase this week and who should get no more goods on credit. The prototype's one job is to win a paid two-week diagnostic.

**Problem assumed:** cash is stuck in customer invoices. This has not been confirmed by any prospect.

| In the prototype | Not in the prototype |
| --- | --- |
| CSV import of customers, invoices and payments | ERP or accounting integration |
| Debt ageing and a ranked weekly worklist | Lending, financing or holding money |
| Reminder message drafts a person copies and sends | Automatic sending of messages |
| Credit hold warnings | Automatic credit decisions |
| A 13-week expected collections view | Demand or stock forecasting |
| Rule-based risk ranking | A model trained on any prospect's data |
| Late-payment prediction trained on public data | A promise of accuracy on a prospect's customers |
| Questions in Bahasa Indonesia and photo-to-record | A general-purpose chatbot |

Every demo record is invented, and the prototype carries no prospect's name or logo. Only the prediction model learns from public data.

## Users and demo flow

| User | What they need |
| --- | --- |
| Finance / collections staff | A list of who to chase today, with the amount and reason |
| Sales / operations | To know before delivering whether a customer is on hold |
| Director | Total owed, how old it is and what cash to expect |

1. The Director opens the overview and sees total owed, overdue amount and ageing.
2. Finance opens the weekly worklist, already ranked.
3. Finance opens the top customer and sees invoices, payment history, why the rank is high and the predicted payment date.
4. Finance edits the drafted reminder, copies it into WhatsApp and records a promised payment date.
5. Sales checks a new order for that customer and gets a hold warning.
6. The Director sees the 13-week expected collections view.
7. The Director asks "Siapa yang harus ditagih minggu ini?" and gets the list.
8. Finance photographs a delivery note, checks the filled fields and saves it.

## Functional requirements

| ID | The system shall | Priority | Passes when |
| --- | --- | --- | --- |
| FR-01 | Import customer, invoice and payment CSV files | Must | Valid files load; bad rows are listed with row number and reason |
| FR-02 | Calculate each invoice's open balance and days overdue | Must | Part payments reduce the balance correctly |
| FR-03 | Show total owed and ageing: not due, 1–30, 31–60, 61–90, 91–180, over 180 days | Must | Buckets add up to the total owed |
| FR-04 | Rank customers in a weekly worklist | Must | Order follows the ranking rules |
| FR-05 | Show why each customer has that rank | Must | Each score shows its three parts in plain words |
| FR-06 | Show a customer's invoices, payments and notes | Must | Reachable in one click from the worklist |
| FR-07 | Draft a polite reminder in Bahasa Indonesia from a template | Must | Name, invoice numbers, amounts and dates match the data; user can edit and copy |
| FR-08 | Record contact notes and promised payment dates | Must | A missed promise returns the customer to the top of the worklist |
| FR-09 | Keep disputed invoices out of reminders | Must | Disputed items appear in a separate list with a reason |
| FR-10 | Warn when a new order should be held | Must | Warns if anything is over 30 days overdue or the limit would be exceeded |
| FR-11 | Let an authorised person override a hold | Should | Name, time and reason are saved |
| FR-12 | Show expected collections for 13 weeks | Should | Clearly labelled as an estimate |
| FR-13 | Export the worklist to CSV or Excel | Should | Export matches the screen |
| FR-14 | Match payments to delivery proof and invoice documents | Later | Scoped after the diagnostic |
| FR-15 | Predict each open invoice's payment date and late risk, with the main reasons | Must | Beats a simple baseline on held-out public data; hidden from the demo if it does not |
| FR-16 | Answer questions in Bahasa Indonesia about debts and customers | Must | Figures come from the database and match the screens; unsupported questions are declined |
| FR-17 | Read a photo of an invoice or delivery note into fields | Must | A person confirms or corrects every field before saving |

## Data and ranking rules

| File | Columns |
| --- | --- |
| customers.csv | customer_id, name, type, credit_limit, payment_term_days, phone |
| invoices.csv | invoice_id, customer_id, invoice_date, due_date, amount, disputed, dispute_reason |
| payments.csv | payment_id, invoice_id, payment_date, amount |

Amounts are whole rupiah and dates are YYYY-MM-DD.

**Risk score (0–100)** is the sum of:

- **Lateness, up to 40:** 40 × the smaller of 1 and (oldest days overdue ÷ 90).
- **Habit, up to 35:** 35 × the share of invoices due in the last 12 months that were paid late or are still unpaid.
- **Exposure, up to 25:** 25 × the smaller of 1 and (open balance ÷ credit limit). A zero limit with a balance scores 25.

High is 60 or more, Medium 30–59 and Low below 30. The worklist sorts by overdue undisputed amount × score ÷ 100, with missed promises first. These weights are starting guesses.

**Expected collections:** each undisputed open invoice lands on its due date plus that customer's median delay. If that date has passed, it lands in week 1. Invoices over 180 days overdue are left out and shown separately.

**Demo data:** about 60 invented customers and 1,500 invoices over 18 months. Include a large slow payer, a reliable customer, a disputed invoice, a broken promise and a customer over limit.

**Prediction model (FR-15):** train on the Kaggle [Payment Date Dataset](https://www.kaggle.com/datasets/rajattomar132/payment-date-dataset), listed as public domain in a search result. Confirm the licence and columns on the page first.

- Use only inputs that the three files also provide, such as amount, payment term, due month and the customer's earlier delays.
- Test on later invoices than those used for training. The baseline is each customer's median past delay.
- The rule score still ranks the worklist. The prediction is shown beside it, labelled "learned from public sample data".
- Do not quote its accuracy as what a client will get, or measure accuracy on the invented data.

**Language features (FR-16, FR-17):** use a hosted language model. Questions map to a fixed set of read-only queries, so the model never calculates the figures itself. Photos in the demo are of invented documents.

## Screens

| Screen | Shows | Actions |
| --- | --- | --- |
| Overview | Total owed, overdue, ageing chart, 13-week view, "Ask" box | Open worklist |
| Worklist | Ranked customers, amount, band, reason | Open customer, export |
| Customer | Invoices, payments, score parts, prediction, notes | Draft reminder, record promise, mark dispute |
| Order check | Customer, order amount, hold result and reason | Override with reason |
| Import | File upload, photo upload, row errors | Load or cancel |

## Quality requirements

| Area | Requirement |
| --- | --- |
| Language | Interface and reminders in Bahasa Indonesia; rupiah shown as Rp1.250.000 |
| Speed | Screens load within 2 seconds on the demo data |
| Access | Login required; finance, sales and director roles |
| Audit | Imports, overrides and dispute changes are logged |
| Privacy | No real personal data; only invented data goes to the language model |
| Offline demo | Runs on one laptop; only FR-16 and FR-17 need internet |

Before any real client data is loaded, add encryption, backups, a signed NDA and a legal review under Indonesia's data protection rules (PP 33/2026, in force from 16 January 2027).

## Acceptance and build order

Done when the eight-step demo runs start to finish without errors, ageing totals match a hand check and the model's test result against the baseline is recorded.

1. Demo data and CSV import (FR-01, FR-02).
2. Ageing, ranking and worklist (FR-03 to FR-06).
3. Reminders, promises, disputes and order holds (FR-07 to FR-10).
4. Check the public dataset, then train and test the prediction model (FR-15).
5. Bahasa questions and photo-to-record (FR-16, FR-17).
6. Should items, only if time remains.

Set a fixed time budget before starting. This is unpaid work: do not customise it for a prospect until the diagnostic is paid.

## Questions for the diagnostic

- Where do invoices and payments live today, and can they be exported?
- Are there 12 months of usable history?
- Is payment matched to individual invoices, or only to a customer balance?
- Who may hold or release an order?
- How much of the debt is disputed, over 180 days or owed by related parties?
- Do they already use a tool that does this?
