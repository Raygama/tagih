# Late-Payment Prediction Model Evaluation (FR-15)

Trained on public data only. These figures measure performance on the held-out
future slice of the public dataset and **must not** be presented as expected
accuracy on any prospect's or client's customers.

## Public dataset

- **Source:** Kaggle `rajattomar132/payment-date-dataset`
- **Licence:** CC0: Public Domain (verified before training)
- **Cleaning:** Dropped 1,161 exact duplicate rows; kept closed `RV` invoices
  with positive amounts and valid dates (`39,152` invoices across `1,056` customers).
- **Temporal split** (by invoice posting date — strictly later invoices in test):
  - Train + validation: `2018-12-30` to `2019-11-18` (`31,309` invoices; tuned on `2019-09-19`..`2019-11-18` validation slice)
  - Held-out test: `2019-11-19` to `2020-02-27` (`7,843` invoices)

## Features (strictly from the 3 CSV files, currency-invariant)

All customer history features for an invoice at date $t$ use only invoices with
`clear_date < t` (no future leakage). Amounts are expressed as log ratios to
the portfolio median and customer median so the model transfers across currencies
(USD/CAD public data to IDR demo data):

- Payment term (`term_days`) and due-date calendar (`due_month`, `due_day_of_week`, `due_day_of_month`)
- Relative invoice size (`amount_vs_portfolio_median`, `amount_vs_cust_median`)
- Customer payment history (`cust_past_count`, `cust_median_delay`, `cust_mean_delay`,
  `cust_std_delay`, `cust_last_delay`, `cust_recent3_mean_delay`,
  `cust_recent3_median_delay`, `cust_delay_trend`, `cust_late_rate`,
  `cust_very_late_rate`, `cust_max_delay`)
- Concurrent open load (`cust_open_count`, `cust_overdue_open_count`)

## Held-out test results (7,843 future invoices)

### 1. Payment delay regression (days from due date)

| Model | MAE (days) | RMSE (days) | Within ±3 days | Within ±7 days |
| --- | ---: | ---: | ---: | ---: |
| Baseline (customer median past delay) | 2.9865 | 7.7125 | 78.44% | 91.84% |
| LightGBM L1 (`490` trees, `max_depth=5`) | **2.5346** | **7.0825** | **79.05%** | **93.15%** |

- **Result:** Passes FR-15 gate (**15.13% lower MAE** than the customer-median baseline).
- Beats baseline on both seen customers (`2.485d` vs `2.941d`) and unseen customers (`7.507d` vs `7.551d`).

### 2. Late-risk classification (`delay_days > 0`)

| Model | ROC-AUC | Brier score | Log loss |
| --- | ---: | ---: | ---: |
| Baseline (customer past late rate) | 0.7710 | 0.1832 | 0.5851 |
| LightGBM Binary (`440` trees, `max_depth=5`) | **0.8501** | **0.1473** | **0.4564** |

- **Result:** Passes FR-15 gate (**+0.0791 ROC-AUC**, **19.6% lower Brier score**).
- Beats baseline on both seen customers (`0.8515` vs `0.7721`) and unseen customers (`0.6429` vs `0.5000`).

## Offline deployment

- Exported to `backend/payment_model.json.gz` (`374 KB`).
- Evaluated in pure Python by `backend/predict.py` with zero extra runtime dependencies.
- Verified exact numerical parity (`0.00e+00` max absolute difference vs `lightgbm.Booster.predict()`)
  across all `7,843` held-out test invoices, with additive tree-path feature contributions
  for per-invoice Bahasa Indonesia reasons.
