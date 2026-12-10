# MealPulse BLR — Bengaluru Cloud-Kitchen Unit Economics, Monsoon SLA & A/B Testing Analytics

An end-to-end **Business Analytics, Product Strategy & Operations** case study diagnosing why a 4-hub Bengaluru cloud-kitchen brand (**Indiranagar, Koramangala, HSR Layout, Whitefield**) loses **₹35.95L over 4 months** despite generating positive per-order contribution margins.

Built using **live external REST APIs** (2026 Bengaluru hourly weather via Open-Meteo + real road routing via OSRM), a **7-table normalized SQLite database**, **production SQL diagnostics (CTEs & Window Functions)**, **frequentist A/B testing (`SciPy`)**, and an **interactive 3-page Star Schema Power BI dashboard**.

---

## Executive Summary & Key Findings

| Metric / Diagnostic | Result | Business Takeaway |
| :--- | :--- | :--- |
| **4-Month Scale** | **14,665 orders** \| **₹35.19L** Gross Revenue | 4,200 customers, 149,757 funnel events across 4 hubs (Jun–Sep 2026) |
| **4-Month P&L** | **₹5.74L CM** − **₹1.09L Wastage** − **₹40.60L Fixed** = **-₹35.95L Net** | Unit economics are positive, but hubs run at **8%–22%** of break-even volume |
| **Best vs. Worst Channel** | **Direct Subscription: ₹71.98 CM** vs. **Aggregator One-Off: ₹28.77 CM** | Direct Subscriptions generate **2.5×** higher margin (0% commission vs. 24%) |
| **Monsoon SLA Shock** | **Dry: ₹43.34 CM (2.42% cancel)** → **Heavy Rain: -₹2.55 CM (10.71% cancel)** | Heavy rain quadruples cancellations and pushes rider payouts to ₹84.77/order |
| **A/B Test Verdict** | **HOLD / REJECT 100% Free Sample** (`+9.64 pp` sub lift, **-₹129.11** 4M LTV) | Classic vanity-metric trap: avoids **₹8.04L/year** in unrecovered subsidy burn |
| **Operational Recovery** | **+₹99.4K / 4 months (~₹2.98L/year)** across 4 unit-economic levers | Distance fees, rain surge, holiday prep cuts & 25% aggregator migration |

---

## Interactive Power BI Dashboard Preview

Built on a **Star Schema** (5 active `*:1` relationships) with **11 dynamic DAX measures** inside `dashboards/mealpulse_blr.pbix` (PDF preview in `dashboards/mealpulse_dashboard_preview.pdf`).

### 1. Executive P&L & Kitchen Unit Economics
![Executive P&L Dashboard](dashboards/page1_pnl.png)

### 2. Monsoon Operations, OSRM Delivery Radius & Product Funnel
![Monsoon Ops & Funnel Dashboard](dashboards/page2_ops_funnel.png)

### 3. Randomized A/B Test Readout & Profit Turnaround Roadmap
![A/B Test & Strategy Dashboard](dashboards/page3_ab_strategy.png)

---

## Deep-Dive Analytical Findings

### 1. Channel & Order-Type Unit Economics (`sql/02_analytics_queries.sql`)
| Channel | Order Type | Orders | Cancel Rate | Avg GOV | Avg Discount | Avg Commission | Avg Rider | Avg CM (INR) | % Loss-Making |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Direct App** | Subscription | 7,307 | 2.93% | ₹240.39 | ₹0.00 | ₹0.00 | ₹54.10 | **₹71.98** | 2.93% |
| **Aggregator** | One-Off | 2,373 | 3.62% | ₹268.05 | ₹26.58 | ₹64.33 | ₹55.10 | **₹28.77** | 13.53% |
| **Direct App** | One-Off | 4,985 | 3.09% | ₹248.88 | ₹106.10 | ₹0.00 | ₹53.91 | **-₹4.11** | 44.41% |

* **Direct App One-Off** turns negative (-₹4.11 CM, 44.41% loss-making) specifically because of the A/B test's 100% free sample meal subsidy (averaging ₹106.10 discount/order).

### 2. 4-Month Kitchen P&L & Fixed-Cost Break-Even
| Hub | Orders (4M) | Gross Rev | Avg CM | Total CM | Wastage | 4M Fixed Cost | 4M Net Profit | Monthly Vol vs. Break-Even |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| **Indiranagar (K1)** | 4,275 | ₹10.32L | **₹53.01** | ₹2.27L | ₹0.30L | ₹10.40L | -₹8.43L | 1,069 / 4,905 (**21.8%**) |
| **Whitefield (K4)** | 2,728 | ₹6.52L | **₹25.53** | ₹0.70L | ₹0.23L | ₹9.20L | -₹8.73L | 682 / 9,009 (**7.6%**) |
| **HSR Layout (K3)** | 3,028 | ₹7.16L | **₹27.90** | ₹0.84L | ₹0.24L | ₹9.60L | -₹8.99L | 757 / 8,602 (**8.8%**) |
| **Koramangala (K2)** | 4,634 | ₹11.20L | **₹41.64** | ₹1.93L | ₹0.32L | ₹11.40L | -₹9.79L | 1,159 / 6,844 (**16.9%**) |

* **Indiranagar** delivers **2.1×** the unit margin of **Whitefield** (₹53.01 vs. ₹25.53) due to tighter delivery distances and higher Direct App share.

### 3. Live 2026 Bengaluru Weather Impact (Open-Meteo API Join)
| Weather Condition | Orders | Avg ETA | Cancel Rate | Avg Rider Payout | Avg CM (INR) | Total CM (INR) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Dry** | 11,551 | 25.5 mins | 2.42% | ₹50.81 | **₹43.34** | ₹5,00,664 |
| **Light Rain** | 3,002 | 31.6 mins | 5.43% | ₹66.09 | **₹24.42** | ₹73,322 |
| **Heavy Rain** | 112 | 38.5 mins | **10.71%** | **₹84.77** | **-₹2.55** | -₹285 |

### 4. Randomized A/B Test Readout (`Control: 20% Off` vs. `Variant: Free Sample Meal`)
Evaluated across 4,200 users using a **Chi-Square SRM check**, **Two-Proportion Z-Tests** (conversion/rates), and **Welch's T-Tests** (continuous INR LTV/ETA):

| Category | Metric | Control (20% Off) | Variant (Free Sample) | Lift / Diff | p-value | 95% CI | Stat Sig? |
| :--- | :--- | ---: | ---: | ---: | ---: | :--- | :--- |
| **Primary** | Subscription Conversion (%) | 14.51% | **24.14%** | **+9.64 pp (+66.4%)** | < 0.0001 | [+7.27pp, +12.00pp] | **YES** |
| **Primary** | 4-Month Net LTV CM / User | **₹201.92** | ₹72.81 | **-₹129.11 (-63.9%)** | < 0.0001 | [-₹146.49, -₹111.73] | **YES** |
| **Secondary** | Repeat User Rate (%) | 60.34% | 63.62% | +3.29 pp (+5.5%) | 0.0283 | [+0.35pp, +6.22pp] | **YES** |
| **Trade-Off** | Order 1 CM (INR) | ₹38.24 | -₹143.23 | -₹181.47 | < 0.0001 | [-₹183.76, -₹179.18] | **YES** |
| **Guardrail** | Order 1 Cancel Rate (%) | 3.33% | 3.06% | -0.27 pp | 0.6232 | [-1.33pp, +0.80pp] | NO (Safe) |
| **Guardrail** | Order 1 Avg ETA (mins) | 27.28 m | 26.96 m | -0.32 m | 0.2551 | [-0.87m, +0.23m] | NO (Safe) |

* **Product Decision:** **Hold / Reject 100% Free Sample.** Guardrails stayed healthy and subscription conversion surged, but the -₹143.23 Order 1 loss fails to pay back within 4 months. Next experiment: test a **₹99 paid trial meal** or **2nd-order free** offer to preserve habit conversion while cutting payback below 45 days.

---

## Strategic Turnaround Recommendations

1. **Reject Blanket Free-Sample Rollout (Avoids ₹2.68L / 4M; ₹8.04L/yr burn):** Pivot promo spend to a ₹99 trial or Order-2 cashback tied to subscription activation.
2. **Plug 4 Unit-Economic Leaks (+₹99.4K / 4M; ~₹2.98L/yr):**
   * **Aggregator-to-Direct Migration (+₹36.7K):** Shift 25% of repeat Swiggy/Zomato buyers to Direct App via meal-box QR inserts, eliminating 24% commissions.
   * **Distance-Tiered Delivery Fee (+₹31.7K):** Add +₹20 on One-Off deliveries >5.5 km (targeting long Whitefield & Koramangala routes like Marathahalli, Brookefield, and BTM Layout).
   * **Holiday & Rain Prep Forecasting (+₹30.0K):** Cut public-holiday kitchen prep buffers by 50% and normal-day buffers by 25% using calendar/weather triggers.
   * **Dynamic Monsoon Surge (+₹1.0K net; flips Heavy Rain CM positive):** Add +₹20 on Heavy Rain One-Offs to offset +₹34 rider surge payouts.
3. **Solve the Structural Fixed-Cost Gap:** Concentrate subscription growth in high-margin **Indiranagar & Koramangala** hubs while reviewing fixed lease overhead or dark-kitchen consolidation for low-margin hubs (**Whitefield & HSR Layout**).

---

## Repository Structure

```text
mealpulse-blr/
├── scripts/
│   ├── 01_fetch_external_apis.py     # Live Open-Meteo (2026 BLR weather) & OSRM road-distance ETL
│   ├── 02_generate_and_load_db.py    # API-anchored simulation + SQLite loader with FK enforcement
│   ├── 03_run_sql_analytics.py       # Runs 7 SQL diagnostics & exports Star Schema CSVs for Power BI
│   └── 04_ab_test_and_simulator.py   # SRM check, Z-test/Welch's t-test readout & 5-lever profit simulator
├── sql/
│   ├── 01_schema.sql                 # Normalized 7-table relational schema (PK/FK constraints)
│   └── 02_analytics_queries.sql      # Production SQL using multi-CTEs, LAG, FIRST_VALUE, ROW_NUMBER
├── dashboards/
│   ├── mealpulse_blr.pbix            # Interactive 3-page Power BI Desktop report (11 DAX measures)
│   ├── mealpulse_dashboard_preview.pdf
│   ├── page1_pnl.png
│   ├── page2_ops_funnel.png
│   └── page3_ab_strategy.png
├── docs/
│   └── event_tracking_spec.md        # Product telemetry taxonomy & experiment instrumentation spec
├── data/
│   ├── raw/                          # Live Open-Meteo & OSRM API extracts
│   └── processed/                    # SQL outputs, A/B readouts & BI exports
├── requirements.txt
└── README.md
```

---

## How to Reproduce Locally

```bash
git clone https://github.com/Manan-1503/mealpulse-blr.git
cd mealpulse-blr
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

python scripts/01_fetch_external_apis.py
python scripts/02_generate_and_load_db.py
python scripts/03_run_sql_analytics.py
python scripts/04_ab_test_and_simulator.py
```