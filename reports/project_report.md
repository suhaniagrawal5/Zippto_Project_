# Zippto Night Owl — End-to-End Analytics Report

## 1. Architecture & Deliverables
- `data/`: Untouched source tables (`orders.csv`, `customers.csv`, `stores.csv`, `riders.csv`, `experiment_assignment.csv`, `cost_rider_by_hour.csv`, `cost_sheet.json`).
- `sql/analysis.sql`: Reproducible SQL queries covering M1–M4 and the 12 business questions.
- `python/analysis.py`: End-to-end Python cleaning, unit economics, experiment testing, and JSON summary export.
- `app.py`: Streamlit dashboard with sidebar filters, drill-downs, and an "Ask the Data" chat tab.
- `reports/CFO_Memo_1Page.pdf`: 1-page executive memo for the CFO.

## 2. Step-by-Step Cleaning (M1)
1. Excluded 917 test orders (`is_test = True`).
2. Converted 102,224 UTC (`Z`) timestamps to IST (`Asia/Kolkata`, +05:30).
3. Standardized 13 city spelling variants into Bengaluru, Mumbai, Gurugram, and Hyderabad.
4. Separated 10,005 deduplicated refund rows and excluded 8,762 cancelled rows.
5. Removed 3,461 duplicate delivered order rows (`order_id`), yielding **316,981** cleaned delivered orders.

## 3. Unit Economics (M2) & Experiment Readout (M4)
- **Night vs. Day CM/order:** `-INR 21.52` vs `+INR 97.17` (including `INR 2,060,800` in fixed night-store costs across 16 stores × 56 nights × `INR 2,300`).
- **City night CM/order:** Bengaluru `-INR 1.77`, Mumbai `-INR 9.41`, Gurugram `-INR 50.65`, Hyderabad `-INR 52.14`.
- **Experiment:** Free delivery `0.7467` vs Control `0.6501` (`+14.85%` lift, Welch's `p = 1.66e-10`).

## 4. AI Judgment (M7)
- Used AI to draft SQL/Streamlit scaffolding; independently verified all counts and fixed-cost denominators in Python.
- Caught a `0.00%` matched refund rate under naive `order_id` join against `DELIVERED` rows and documented it as a data-linkage caveat rather than masking it.
