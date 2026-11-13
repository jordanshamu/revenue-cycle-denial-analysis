# 🏥 Hospital Revenue Cycle: Claim Denial Analysis
### Where denied dollars come from, which are preventable, and what a defensible recovery number looks like

[![Python](https://img.shields.io/badge/Python-3.8%2B-blue?logo=python)](https://www.python.org/)
[![Jupyter](https://img.shields.io/badge/Jupyter-Lab-orange?logo=jupyter)](https://jupyter.org/)
[![SQL](https://img.shields.io/badge/SQL-Warehouse%20queries-4b8bbe)](sql/denial_queries.sql)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Portfolio](https://img.shields.io/badge/Portfolio-datascienceportfol.io%2Fjordanshamu-2c3e50)](https://datascienceportfol.io/jordanshamu)

> Analyst: [Jordan Shamukiga](https://github.com/jordanshamu) · [datascienceportfol.io/jordanshamu](https://datascienceportfol.io/jordanshamu)

---

## Business Context

Denials are the most expensive avoidable problem in a hospital's revenue cycle. When a claim is denied, the organization has already absorbed the cost of delivering care, coding the encounter, and submitting the claim, and now the claim needs a second or third full touch before any cash arrives. Published figures put the initial denial rate at most U.S. health systems between 5% and 15%, and a large share of denied claims are never reworked, which means the associated revenue is simply lost.

This project takes a year of claim-line data and produces the analysis a revenue-cycle director uses to decide where to spend limited follow-up and prevention effort. It answers four questions: what our headline numbers are versus best practice, which denial reasons own most of the lost dollars, which payer is hurting us and in what way, and where the recoverable cash actually sits.

---

## A Note on the Data

Real 835/837 remittance data is protected health information and cannot ship in a public repository. The notebook generates a synthetic claim file with the same structure and the same behaviors seen in production: contractual write-downs (CO-45) and patient-responsibility balances (PR codes) mixed in with real denials, one payer running hot on authorization denials, emergency visits skewing toward eligibility problems, and denied claims taking longer to remit than clean claims. Drop a real extract into `data/raw/claims.csv` with the documented schema and every figure below regenerates against it, no code changes required.

---

## Key Results

*(Exact values are computed at runtime and written to `reports/denial_metrics.json`. Figures below reflect the default synthetic run, seed 42.)*

### Revenue-Cycle KPIs vs. Best Practice

| KPI | This Facility | Best-Practice Target | Read |
|---|---|---|---|
| Denial rate | ~7.3% | < 5% | Above target; room to close |
| Clean claim rate | ~92.7% | > 95% | Slightly under |
| Net collection rate | ~93.9% | > 96% | A few points of yield leaking |
| Average days to remittance | ~42 | No target | Submission to remittance across paid and denied claims; not days in A/R |

A claim counts as denied only when its status is Denied or Recovered **and** its CARC is a true denial. Rows where the two disagree (such as Denied with CO-45) are reported as a data-quality count: 0 in the synthetic run.

### The Findings That Reorder the Priority List

1. **Authorization (CO-197) is the single largest denied-dollar bucket**, and the top six reason codes account for about two-thirds (68%) of all denied dollars. Most of those top codes are preventable at the front end, so the biggest lever is authorization and eligibility work, not a larger appeals team.
2. **One payer is a rate problem; two are dollars problems.** Aetna Managed Care denies 11.9% of claims, about 1.4 times the next-highest payer (Medicaid, 8.5%) and about double Medicare (5.6%), and about 90% of its denials are preventable and concentrated in authorization codes, the signature of a payer whose auth rules changed. Medicare and BlueCross have healthy rates but generate the largest raw denied-dollar totals because of volume.
3. **Roughly $4.8M in appealable denials is sitting un-worked**, which converts to about $2.3M in incremental cash at an 85% work rate and the overturn rate already being achieved.
4. **A 30% reduction in front-end denials returns a mid-six-figure annual benefit** from avoided write-offs and rework, before counting the cash-flow gain: denied claims take about twice as long to remit (79 days vs. 40).

---

## Methodology

### 1. Data Hygiene First
The analysis separates true denials from contractual write-downs (CO-45) and patient-responsibility balances (PR-1/2/3) before computing any denial metric. Counting either as a denial inflates the denial rate and corrupts the recovery math, because there is nothing to appeal. One rule is used in every view (KPIs, Pareto, payer scorecard, decision models and the SQL): a claim is denied only when its status is Denied or Recovered and its CARC is a true denial. Rows where status and code disagree are counted separately as a data-quality issue. A CARC reference table tags every code with its category and two flags: `preventable` (could a front-end process change have stopped it) and `recoverable` (is there real money to chase via appeal).

### 2. KPI Layer
Denial rate, clean claim rate, and net collection rate against best-practice targets, plus average days from submission to remittance, all on adjudicated third-party claims. Days to remittance has no target: it covers paid and denied claims and is not days in A/R.

### 3. Denied-Dollar Pareto
Denial reasons ranked by allowed (contractual) dollars rather than frequency, colored by preventability, with a cumulative share line to show concentration.

### 4. Payer Scorecard
One row per payer: denial rate, average days to remit, net collection rate, and the share of that payer's denials that were preventable up front. The preventable share is what distinguishes a payer-relations conversation from a routine follow-up problem.

### 5. Service-Line, Time-to-Remittance, and Open A/R Views
Denied dollars by service line (surgical lines dominate on charge size; emergency leads on rate for structural reasons). A time-to-remittance view groups allowed dollars for all claims, paid and denied, by days from submission to remittance: 71% of denied dollars remit after 60 days, and no claim that was not denied takes longer than 59. A separate open-A/R view takes allowed minus paid to date for claims unresolved at a stated as-of date; at 2024-12-31 it is about $21.2M. The data has no write-off dates, so denied balances in the older buckets are an upper bound.

### 6. Two Decision Models
- **Appeal recovery:** sizes the recoverable pool, what has been recovered, and the un-worked backlog, then estimates incremental cash at a target work rate and a realistic overturn rate.
- **Front-end prevention:** isolates preventable denials and estimates the annual benefit of an eligibility-and-authorization workflow, counting both avoided write-offs and avoided rework labor at a conservative per-claim cost.

### 7. SQL Companion
Every core view is reproduced in `sql/denial_queries.sql` as warehouse queries (CTEs and window functions) for teams whose denial reporting lives in the data warehouse rather than in a notebook.

---

## Visualizations

All plots auto-save to `visualizations/` on notebook run.

| # | File | Description |
|---|---|---|
| 01 | `01_kpi_scorecard.png` | Four headline KPIs against best-practice benchmarks |
| 02 | `02_denial_pareto.png` | Denied dollars by reason code, colored by preventability, cumulative line |
| 03 | `03_denial_by_payer.png` | Denial rate by payer with denied-dollar magnitude |
| 04 | `04_denial_by_service_line.png` | Denied dollars by service line |
| 05 | `05_time_to_remittance.png` | Allowed dollars by days from submission to remittance, denied vs. not denied |
| 06 | `06_recovery_opportunity.png` | Appeal recovery waterfall: sizing the un-worked backlog |
| 07 | `07_prevention_impact.png` | Front-end prevention: category volume and annual benefit |

---

## Project Structure

```
revenue-cycle-denial-analysis/
├── data/
│   ├── raw/                       ← drop real claims.csv here (not committed)
│   └── processed/                 ← claims_enriched.csv (auto-generated)
├── notebooks/
│   └── denial_analysis.ipynb      ← main analysis notebook (10 sections)
├── src/
│   ├── __init__.py
│   └── utils.py                   ← data generation, KPIs, models, plotting
├── sql/
│   └── denial_queries.sql         ← warehouse queries for the same analysis
├── tests/
│   └── test_metrics.py            ← denial rule and open-A/R tests
├── reports/
│   ├── executive_summary.md       ← non-technical stakeholder summary
│   └── denial_metrics.json        ← all metrics (auto-generated)
├── visualizations/                ← all plots (auto-saved on run)
├── .gitignore
├── LICENSE
├── README.md
└── requirements.txt
```

---

## Getting Started

### Prerequisites
- Python 3.8+
- Jupyter Lab or Jupyter Notebook

### Installation

```bash
# 1. Clone the repository
git clone https://github.com/jordanshamu/revenue-cycle-denial-analysis.git
cd revenue-cycle-denial-analysis

# 2. Create a virtual environment (recommended)
python -m venv .venv
source .venv/bin/activate        # macOS/Linux
# .venv\Scripts\activate         # Windows

# 3. Install dependencies
pip install -r requirements.txt
```

### Run the Analysis

```bash
jupyter lab notebooks/denial_analysis.ipynb
```

Run all cells top to bottom. If `data/raw/claims.csv` is absent, the notebook generates the synthetic dataset automatically. All figures save to `visualizations/`, the processed dataset to `data/processed/`, and every metric to `reports/denial_metrics.json`.

### Run the Tests

```bash
python -m pytest
```

### Using a Real Claims Extract
Place a CSV at `data/raw/claims.csv` with these columns: `claim_id, payer, payer_type, service_line, service_date, submission_date, remit_date, billed_amount, allowed_amount, paid_amount, claim_status, denial_carc`. The loader validates the schema and runs the identical analysis.

### Run Utilities Directly

```python
from src.utils import load_and_validate, compute_kpis, recovery_opportunity

df, source = load_and_validate("data/raw/claims.csv")
kpis = compute_kpis(df)
```

---

## Technical Stack

| Tool | Version | Purpose |
|---|---|---|
| Python | 3.8+ | Core language |
| pandas | 1.5+ | Data manipulation |
| numpy | 1.23+ | Numerical computing, synthetic data |
| matplotlib | 3.6+ | Base visualization |
| seaborn | 0.12+ | Statistical visualization |
| SQL | ANSI-ish | Warehouse queries (`sql/denial_queries.sql`) |

---

## Domain Notes

A few revenue-cycle specifics this project gets right, since they are the details that separate healthcare analytics from generic analytics:

- **CARC/RARC codes.** Denials are analyzed by Claim Adjustment Reason Code rolled up to actionable categories, the way an 835 remittance actually carries them.
- **True denials vs. adjustments.** CO-45 (contractual) and PR codes (patient responsibility) are explicitly excluded from denial metrics.
- **Preventable vs. clinical.** Front-end denials (eligibility, authorization, duplicate, timely filing, COB) are treated as preventable; medical-necessity and bundling denials are treated as clinical and harder to stop up front.
- **Allowed vs. billed.** Denied dollars are measured at the allowed (contractual) amount, not the billed charge, because billed overstates what the payer ever owed.

---

## Author

**Jordan Shamukiga**
Revenue Cycle Analyst · Healthcare Data Analyst · Business Analyst

[![GitHub](https://img.shields.io/badge/GitHub-jordanshamu-181717?logo=github)](https://github.com/jordanshamu)
[![Portfolio](https://img.shields.io/badge/Portfolio-datascienceportfol.io-2c3e50)](https://datascienceportfol.io/jordanshamu)

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
