"""
utils.py - Revenue-cycle analytics utilities for hospital claim denial analysis
===============================================================================

Author : Jordan Shamukiga
Project: Hospital Revenue Cycle Denial Analysis

Everything reusable lives here so the notebook stays about the analysis and not
the plumbing: the synthetic claims generator, the CARC-code reference table,
KPI math, time to remittance, open A/R at an as-of date, the payer
scorecard, and the two decision models
(appeal recovery and front-end prevention). Every plotting function writes a
PNG to ``viz_dir`` and returns the Matplotlib figure.

A note on why this is structured around a CARC reference table rather than
free-text denial reasons: real 835 remittance files carry standardized
Claim Adjustment Reason Codes, and the whole point of denial analytics is to
roll those codes up into categories a workflow owner can act on. Hard-coding
that mapping in one place keeps the categorization consistent across every
view in the notebook.
"""

from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import seaborn as sns


# ---------------------------------------------------------------------------
# Plot styling
# ---------------------------------------------------------------------------

# Muted clinical-report palette. Reds are reserved for denials/leakage so the
# eye always reads red as "lost money" across every chart in the deck.
PALETTE = {
    "paid":        "#2f7d63",   # green  -> collected
    "denied":      "#b4453c",   # red    -> denied / at risk
    "partial":     "#d99a3c",   # amber  -> partial pay
    "recoverable": "#3f6d9e",   # blue   -> appealable upside
    "writeoff":    "#7a4a52",   # muted maroon -> permanent loss
    "neutral":     "#5c6b73",
}

PAYER_COLORS = ["#3f6d9e", "#2f7d63", "#d99a3c", "#b4453c", "#7a5c9e", "#5c6b73"]


def set_plot_style():
    """Apply a consistent, presentation-grade Matplotlib style."""
    sns.set_style("whitegrid")
    plt.rcParams.update({
        "figure.dpi": 110,
        "savefig.dpi": 150,
        "font.size": 11,
        "axes.titlesize": 13,
        "axes.titleweight": "bold",
        "axes.labelsize": 11,
        "axes.edgecolor": "#3a3a3a",
        "axes.linewidth": 0.8,
        "grid.color": "#e6e6e6",
        "grid.linewidth": 0.7,
        "legend.frameon": False,
        "figure.autolayout": False,
    })


def save_fig(fig, name, viz_dir="../visualizations"):
    """Write a figure to viz_dir/name.png with tight bounds."""
    Path(viz_dir).mkdir(parents=True, exist_ok=True)
    out = Path(viz_dir) / name
    fig.savefig(out, bbox_inches="tight", facecolor="white")
    return str(out)


def _dollars(ax, axis="y"):
    """Format an axis as whole dollars. Denial dollars are never fractional
    cents at the reporting level, and $ signs stop reviewers from misreading
    a leakage chart as a count."""
    fmt = mtick.FuncFormatter(lambda x, _: f"${x:,.0f}")
    if axis == "y":
        ax.yaxis.set_major_formatter(fmt)
    else:
        ax.xaxis.set_major_formatter(fmt)


# ---------------------------------------------------------------------------
# CARC reference table
# ---------------------------------------------------------------------------
# Claim Adjustment Reason Codes rolled up to the category a workflow owner can
# actually action, plus two flags that drive the whole analysis:
#   preventable  -> could a front-end / HIM process change have stopped it
#   recoverable  -> is there real money to chase via appeal (vs. a contractual
#                   write-down or a true patient-responsibility balance)
#
# The distinction that trips up naive denial reports is CO-45 and the PR-*
# codes. CO-45 is the contractual write-down (billed above the negotiated
# rate) and PR-1/2/3 are deductible / coinsurance / copay. Neither is a
# denial. Leaving them in inflates the denial rate and pollutes the recovery
# math, so they are tagged is_denial=False and filtered before any denial KPI.

CARC_CATALOG = {
    # ---- true denials, preventable at the front end ----
    "CO-27":  dict(desc="Coverage terminated before service",       category="Eligibility",       group="CO", is_denial=True,  preventable=True,  recoverable=False),
    "CO-31":  dict(desc="Patient not identified as insured",        category="Eligibility",       group="CO", is_denial=True,  preventable=True,  recoverable=False),
    "CO-197": dict(desc="Precert / authorization absent",           category="Authorization",     group="CO", is_denial=True,  preventable=True,  recoverable=True),
    "CO-15":  dict(desc="Authorization number missing/invalid",     category="Authorization",     group="CO", is_denial=True,  preventable=True,  recoverable=True),
    "CO-18":  dict(desc="Exact duplicate claim",                    category="Duplicate",         group="CO", is_denial=True,  preventable=True,  recoverable=False),
    "CO-29":  dict(desc="Timely filing limit expired",              category="Timely Filing",     group="CO", is_denial=True,  preventable=True,  recoverable=False),
    "CO-22":  dict(desc="Coordination of benefits (other payer)",   category="COB",               group="CO", is_denial=True,  preventable=True,  recoverable=True),
    # ---- true denials, coding / HIM driven ----
    "CO-16":  dict(desc="Claim lacks information for adjudication",  category="Coding / Missing Info", group="CO", is_denial=True, preventable=True, recoverable=True),
    "CO-11":  dict(desc="Diagnosis inconsistent with procedure",    category="Coding",            group="CO", is_denial=True,  preventable=True,  recoverable=True),
    "CO-4":   dict(desc="Procedure inconsistent with modifier",     category="Coding",            group="CO", is_denial=True,  preventable=True,  recoverable=True),
    # ---- true denials, clinical (harder to prevent up front) ----
    "CO-50":  dict(desc="Not deemed medically necessary",           category="Medical Necessity", group="CO", is_denial=True,  preventable=False, recoverable=True),
    "CO-97":  dict(desc="Service bundled into another payment",     category="Bundling",          group="CO", is_denial=True,  preventable=False, recoverable=True),
    "CO-96":  dict(desc="Non-covered charge",                       category="Non-covered",       group="CO", is_denial=True,  preventable=False, recoverable=True),
    # ---- NOT denials: contractual write-down + patient responsibility ----
    "CO-45":  dict(desc="Charge exceeds fee schedule (contractual)", category="Contractual Adj.", group="CO", is_denial=False, preventable=False, recoverable=False),
    "PR-1":   dict(desc="Deductible",                               category="Patient Resp.",     group="PR", is_denial=False, preventable=False, recoverable=False),
    "PR-2":   dict(desc="Coinsurance",                              category="Patient Resp.",     group="PR", is_denial=False, preventable=False, recoverable=False),
    "PR-3":   dict(desc="Copay",                                    category="Patient Resp.",     group="PR", is_denial=False, preventable=False, recoverable=False),
}

# Which categories a hospital would route to the front-end / patient-access
# team versus HIM/coding versus clinical/UM. Used for the prevention view.
FRONT_END_CATEGORIES = {"Eligibility", "Authorization", "Duplicate", "Timely Filing", "COB"}
HIM_CATEGORIES = {"Coding", "Coding / Missing Info"}


def carc_frame():
    """Return the CARC catalog as a tidy DataFrame for joins and display."""
    rows = [{"carc": k, **v} for k, v in CARC_CATALOG.items()]
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Synthetic claims generator
# ---------------------------------------------------------------------------

_PAYERS = [
    # name, type, share of volume, fee-schedule ratio (allowed/billed), base true-denial rate
    ("Medicare",            "Government", 0.34, 0.42, 0.070),
    ("Medicaid",            "Government", 0.14, 0.38, 0.105),
    ("BlueCross PPO",       "Commercial", 0.19, 0.55, 0.075),
    ("UnitedHealthcare",    "Commercial", 0.12, 0.52, 0.090),
    ("Aetna Managed Care",  "Managed Care", 0.11, 0.50, 0.140),  # elevated on purpose (auth)
    ("Self-Pay",            "Self-Pay",   0.10, 1.00, 0.000),   # no third-party denials
]

_SERVICE_LINES = [
    # name, share, typical billed charge (lognormal center), eligibility-risk multiplier
    ("Emergency",          0.22,  1400, 2.1),   # can't verify coverage up front -> eligibility risk
    ("Inpatient Surgery",  0.10, 28000, 0.8),
    ("Outpatient Surgery", 0.14,  9500, 1.0),
    ("Cardiology",         0.12,  4200, 1.0),
    ("Radiology",          0.15,   900, 0.9),
    ("Laboratory",         0.13,   210, 0.8),
    ("Orthopedics",        0.08,  6100, 1.1),
    ("Behavioral Health",  0.06,  1300, 1.2),
]

# Baseline mix of denial reasons among *true* denials, before per-payer and
# per-service-line tilts. Weights, not probabilities; normalized at draw time.
_DENIAL_MIX = {
    "CO-197": 20, "CO-15": 6,     # authorization
    "CO-27": 10, "CO-31": 5,      # eligibility
    "CO-16": 12, "CO-11": 7, "CO-4": 6,   # coding
    "CO-50": 9,                    # medical necessity
    "CO-97": 6, "CO-96": 5,        # bundling / non-covered
    "CO-18": 5, "CO-29": 4, "CO-22": 5,   # duplicate / timely / COB
}


def generate_synthetic_claims(n=50000, seed=42, start="2024-01-01", end="2024-12-31"):
    """
    Build a claim-line dataset that behaves like a de-identified 837/835 pull.

    The generator bakes in a handful of real-world patterns on purpose so the
    notebook has something honest to find rather than noise:
      * Aetna Managed Care runs hot on authorization denials (a stand-in for a
        single payer whose auth rules changed and whose edits the PFS team
        hasn't caught up to).
      * Emergency skews toward eligibility denials because coverage often
        can't be verified before the patient is seen.
      * Denied claims take longer to remit than clean claims.
    Nothing downstream is hard-coded to these facts; the analysis re-derives
    them, which is the point.
    """
    rng = np.random.default_rng(seed)

    payer_names = [p[0] for p in _PAYERS]
    payer_share = np.array([p[2] for p in _PAYERS])
    payer_share = payer_share / payer_share.sum()

    sl_names = [s[0] for s in _SERVICE_LINES]
    sl_share = np.array([s[1] for s in _SERVICE_LINES])
    sl_share = sl_share / sl_share.sum()

    payer_idx = rng.choice(len(_PAYERS), size=n, p=payer_share)
    sl_idx = rng.choice(len(_SERVICE_LINES), size=n, p=sl_share)

    start_ts = pd.Timestamp(start)
    span_days = (pd.Timestamp(end) - start_ts).days
    service_offset = rng.integers(0, span_days, size=n)
    service_date = start_ts + pd.to_timedelta(service_offset, unit="D")

    # Billing lag: charge entry a few days after service, submission a bit after.
    charge_lag = rng.integers(1, 8, size=n)
    submit_lag = rng.integers(1, 6, size=n)
    submission_date = service_date + pd.to_timedelta(charge_lag + submit_lag, unit="D")

    rows = []
    denial_codes = list(_DENIAL_MIX.keys())
    denial_base_w = np.array(list(_DENIAL_MIX.values()), dtype=float)

    for i in range(n):
        p_name, p_type, _, fee_ratio, base_denial = _PAYERS[payer_idx[i]]
        sl_name, _, center, elig_mult = _SERVICE_LINES[sl_idx[i]]

        # Billed charge: lognormal around the service-line center, floored.
        billed = float(np.round(rng.lognormal(mean=np.log(center), sigma=0.45), 2))
        billed = max(billed, 40.0)

        # Contractual allowed amount is the negotiated share of billed.
        # Self-pay has no contract, so allowed == billed.
        allowed = billed if p_type == "Self-Pay" else round(billed * fee_ratio, 2)

        # --- decide claim outcome ---
        status = "Paid"
        carc = None
        paid = allowed

        if p_type == "Self-Pay":
            # Self-pay lines resolve as patient-responsibility balances, not
            # third-party denials. Modeled as unpaid at close.
            status = "Patient Balance"
            carc = "PR-2"
            paid = 0.0
        else:
            denied = rng.random() < base_denial * (0.6 + 0.4 * elig_mult / 2.0)
            if denied:
                w = denial_base_w.copy()
                # Aetna Managed Care: push authorization weight hard.
                if p_name == "Aetna Managed Care":
                    for j, c in enumerate(denial_codes):
                        if c in ("CO-197", "CO-15"):
                            w[j] *= 3.4
                # Emergency: push eligibility weight.
                if sl_name == "Emergency":
                    for j, c in enumerate(denial_codes):
                        if c in ("CO-27", "CO-31"):
                            w[j] *= 2.6
                # Government payers issue more medical-necessity / non-covered.
                if p_type == "Government":
                    for j, c in enumerate(denial_codes):
                        if c in ("CO-50", "CO-96"):
                            w[j] *= 1.6
                w = w / w.sum()
                carc = str(rng.choice(denial_codes, p=w))
                status = "Denied"
                paid = 0.0

        # A small, separate contractual-adjustment tag for a slice of *paid*
        # claims so the raw file contains CO-45 lines the analyst must exclude.
        contractual_note = None
        if status == "Paid" and rng.random() < 0.55:
            contractual_note = "CO-45"

        # --- remittance timing ---
        # Clean claims remit in ~3-8 weeks; denials take longer because of the
        # rework and resubmit cycle.
        if status == "Paid":
            remit_lag = int(rng.integers(20, 60))
        elif status == "Denied":
            remit_lag = int(rng.integers(40, 118))   # denial, rework, resubmit cycle
        else:  # patient balance
            remit_lag = int(rng.integers(35, 135))

        remit_date = submission_date[i] + pd.Timedelta(days=remit_lag)

        rows.append((
            f"CLM{i:07d}",
            f"PT{rng.integers(0, n//3):06d}",
            p_name, p_type, sl_name,
            service_date[i], submission_date[i], remit_date,
            billed, allowed, paid, status, carc, contractual_note,
        ))

    df = pd.DataFrame(rows, columns=[
        "claim_id", "patient_id", "payer", "payer_type", "service_line",
        "service_date", "submission_date", "remit_date",
        "billed_amount", "allowed_amount", "paid_amount", "claim_status",
        "denial_carc", "contractual_carc",
    ])

    # Row-wise assembly leaves the date columns as object dtype; coerce back to
    # datetime64 so downstream date arithmetic works.
    for col in ("service_date", "submission_date", "remit_date"):
        df[col] = pd.to_datetime(df[col])

    # Appeal disposition for denied, recoverable claims. Roughly a third of
    # appealable denials actually get worked (industry reporting is worse than
    # people expect), and a little over half of those that are worked overturn.
    df["appealable"] = df["denial_carc"].map(
        lambda c: CARC_CATALOG.get(c, {}).get("recoverable", False) if c else False
    )
    appeal_worked = (df["appealable"]) & (rng.random(len(df)) < 0.34)
    overturned = appeal_worked & (rng.random(len(df)) < 0.56)
    df["appeal_status"] = np.select(
        [overturned, appeal_worked & ~overturned, df["appealable"] & ~appeal_worked],
        ["Overturned - Paid", "Appealed - Upheld", "Not Worked"],
        default="N/A",
    )
    # Recovered dollars land only on overturned appeals.
    df.loc[overturned, "paid_amount"] = df.loc[overturned, "allowed_amount"]
    df.loc[overturned, "claim_status"] = "Recovered"

    return df


# ---------------------------------------------------------------------------
# Load / validate
# ---------------------------------------------------------------------------

_REQUIRED = {
    "claim_id", "payer", "payer_type", "service_line",
    "service_date", "submission_date", "remit_date",
    "billed_amount", "allowed_amount", "paid_amount", "claim_status", "denial_carc",
}


def load_and_validate(path="../data/raw/claims.csv", n=50000, seed=42):
    """
    Load a real claims extract if present, otherwise generate the synthetic one.
    Real 835/837 data is PHI and cannot ship in a public repo, so the synthetic
    generator is the default path and keeps the notebook runnable for anyone.
    """
    p = Path(path)
    if p.exists():
        df = pd.read_csv(p, parse_dates=["service_date", "submission_date", "remit_date"])
        missing = _REQUIRED - set(df.columns)
        if missing:
            raise ValueError(f"Input file is missing required columns: {sorted(missing)}")
        source = "real file"
    else:
        df = generate_synthetic_claims(n=n, seed=seed)
        source = "synthetic generator"

    # Derived analytical columns used everywhere downstream.
    df = enrich(df)
    return df, source


def enrich(df):
    """Attach CARC category / flags and days to remittance. Kept separate from
    load so it can be re-run after any manual data edit."""
    cat = carc_frame().set_index("carc")

    def _lookup(code, field, default):
        if code is None or (isinstance(code, float) and pd.isna(code)):
            return default
        rec = CARC_CATALOG.get(code)
        return rec[field] if rec else default

    df = df.copy()
    df["denial_category"] = df["denial_carc"].map(lambda c: _lookup(c, "category", "None"))
    df["is_true_denial"] = df["denial_carc"].map(lambda c: _lookup(c, "is_denial", False))
    df["preventable"] = df["denial_carc"].map(lambda c: _lookup(c, "preventable", False))
    df["recoverable"] = df["denial_carc"].map(lambda c: _lookup(c, "recoverable", False))

    # Days to remit = submission date to remittance date, for every claim,
    # paid or denied. This is a turnaround measure, not days in A/R (HFMA's
    # days in A/R is net A/R divided by average daily net patient revenue).
    df["days_to_remit"] = (df["remit_date"] - df["submission_date"]).dt.days.clip(lower=0)
    df["remit_bucket"] = pd.cut(
        df["days_to_remit"],
        bins=[-1, 30, 60, 90, 120, 10_000],
        labels=["0-30", "31-60", "61-90", "91-120", "120+"],
    )
    return df


# ---------------------------------------------------------------------------
# Denial rule
# ---------------------------------------------------------------------------
# One rule for every view (KPIs, Pareto, payer and service-line tables, the
# two decision models): a claim is denied only when its status says so AND its
# CARC is a true denial. Rows where the two disagree, such as a "Denied" status
# carrying only CO-45, are not counted as denials; they are reported as a
# data-quality count instead.

DENIED_STATUSES = ("Denied", "Recovered")


def denied_mask(df):
    """Boolean Series: claim_status is Denied or Recovered AND is_true_denial."""
    return df["claim_status"].isin(DENIED_STATUSES) & df["is_true_denial"].astype(bool)


def denial_conflicts(df):
    """Count rows where claim_status and the CARC disagree about a denial.

    status_denied_code_not_denial : status Denied/Recovered, CARC is not a
                                    true denial (e.g. Denied + CO-45)
    code_denial_status_not_denied : CARC is a true denial, status is not
                                    Denied/Recovered (e.g. Paid + CO-197)
    """
    status_denied = df["claim_status"].isin(DENIED_STATUSES)
    code_denial = df["is_true_denial"].astype(bool)
    a = int((status_denied & ~code_denial).sum())
    b = int((code_denial & ~status_denied).sum())
    return {
        "status_denied_code_not_denial": a,
        "code_denial_status_not_denied": b,
        "total_conflict_rows": a + b,
    }


# ---------------------------------------------------------------------------
# KPI layer
# ---------------------------------------------------------------------------

def compute_kpis(df):
    """
    The numbers a revenue-cycle director reads first. Denominators matter here:
    the denial rate is against *adjudicated third-party claims*, so self-pay
    and patient-balance lines are excluded, and a claim counts as denied only
    under the rule in ``denied_mask``.
    """
    third_party = df[df["payer_type"] != "Self-Pay"].copy()

    n_claims = len(third_party)
    denied = denied_mask(third_party)
    n_denied = int(denied.sum())

    # Clean claim = paid on first pass with no denial and no rework.
    n_clean = int((third_party["claim_status"] == "Paid").sum())

    billed = third_party["billed_amount"].sum()
    allowed = third_party["allowed_amount"].sum()
    collected = third_party["paid_amount"].sum()

    # Denied dollars measured at allowed (contractual) value, since billed
    # overstates what the payer ever owed.
    denied_allowed = third_party.loc[denied, "allowed_amount"].sum()

    # Net collection rate = collected / allowed. The honest yield metric;
    # anything lost here is either a write-off or an un-worked denial.
    ncr = collected / allowed if allowed else np.nan

    kpis = {
        "total_claims": n_claims,
        "denial_rate": n_denied / n_claims if n_claims else np.nan,
        "clean_claim_rate": n_clean / n_claims if n_claims else np.nan,
        "denied_claims": n_denied,
        "total_billed": float(billed),
        "total_allowed": float(allowed),
        "total_collected": float(collected),
        "net_collection_rate": float(ncr),
        "denied_allowed_dollars": float(denied_allowed),
        "avg_days_to_remit": float(third_party["days_to_remit"].mean()),
        "median_days_to_remit": float(third_party["days_to_remit"].median()),
    }
    return kpis


def denial_by(df, dimension):
    """Denial rate and denied allowed-dollars grouped by a dimension
    (payer, service_line, denial_category). Third-party claims only."""
    tp = df[df["payer_type"] != "Self-Pay"].copy()
    tp["denied_flag"] = denied_mask(tp)
    g = tp.groupby(dimension, observed=True).agg(
        claims=("claim_id", "count"),
        denied=("denied_flag", "sum"),
        denied_allowed=("allowed_amount", lambda s: s[tp.loc[s.index, "denied_flag"]].sum()),
    ).reset_index()
    g["denial_rate"] = g["denied"] / g["claims"]
    return g.sort_values("denied_allowed", ascending=False)


def denial_category_detail(df):
    """Per-CARC breakdown among true denials: count, allowed dollars, and the
    preventable / recoverable flags. This is the Pareto table the whole
    recommendation set is built on."""
    d = df[denied_mask(df)].copy()
    g = d.groupby(["denial_carc", "denial_category", "preventable", "recoverable"], observed=True).agg(
        claims=("claim_id", "count"),
        allowed_dollars=("allowed_amount", "sum"),
    ).reset_index().sort_values("allowed_dollars", ascending=False)
    g["pct_of_denied_dollars"] = g["allowed_dollars"] / g["allowed_dollars"].sum()
    g["cum_pct"] = g["pct_of_denied_dollars"].cumsum()
    return g


# ---------------------------------------------------------------------------
# Time to remittance and open A/R
# ---------------------------------------------------------------------------

AGE_BUCKETS = ["0-30", "31-60", "61-90", "91-120", "120+"]


def time_to_remittance(df):
    """Allowed dollars for ALL third-party claims (paid and denied) by days
    from submission to remittance, split denied vs not denied. This is a
    turnaround view, not A/R: fully paid claims are included at full value."""
    tp = df[df["payer_type"] != "Self-Pay"].copy()
    tp["status_group"] = np.where(denied_mask(tp), "Denied", "Not denied")
    piv = tp.pivot_table(
        index="remit_bucket", columns="status_group",
        values="allowed_amount", aggfunc="sum", observed=True,
    ).fillna(0.0)
    piv = piv.reindex(AGE_BUCKETS).fillna(0.0)
    return piv


def open_ar(df, as_of):
    """
    Open third-party A/R at a stated as-of date.

    Open balance = allowed - paid to date, for claims submitted on or before
    ``as_of``. Payment counts as received only if the remittance date is on or
    before ``as_of``. A claim with no balance left (e.g. paid in full) adds $0.
    Claims are aged by days from submission to ``as_of``.

    Limitation: the data has no write-off or appeal-close dates, so a denied
    claim's balance stays open after the denial posts. Older buckets therefore
    overstate denied balances a hospital would already have written off.

    Returns (summary dict, DataFrame of open balance by age bucket split
    denied vs not denied).
    """
    as_of = pd.Timestamp(as_of)
    tp = df[(df["payer_type"] != "Self-Pay") & (df["submission_date"] <= as_of)].copy()
    remitted = tp["remit_date"].notna() & (tp["remit_date"] <= as_of)
    paid_to_date = np.where(remitted, tp["paid_amount"], 0.0)
    tp["open_balance"] = (tp["allowed_amount"] - paid_to_date).clip(lower=0)
    tp = tp[tp["open_balance"] > 0]

    age = (as_of - tp["submission_date"]).dt.days
    tp["age_bucket"] = pd.cut(age, bins=[-1, 30, 60, 90, 120, 10_000], labels=AGE_BUCKETS)
    tp["status_group"] = np.where(denied_mask(tp), "Denied", "Not denied")

    piv = tp.pivot_table(
        index="age_bucket", columns="status_group",
        values="open_balance", aggfunc="sum", observed=True,
    )
    piv = piv.reindex(index=AGE_BUCKETS, columns=["Not denied", "Denied"]).fillna(0.0)

    summary = {
        "as_of": as_of.strftime("%Y-%m-%d"),
        "open_claims": int(len(tp)),
        "open_balance": float(tp["open_balance"].sum()),
        "open_balance_denied": float(tp.loc[tp["status_group"] == "Denied", "open_balance"].sum()),
        "open_balance_over_90_days": float(tp.loc[age.loc[tp.index] > 90, "open_balance"].sum()),
    }
    return summary, piv


# ---------------------------------------------------------------------------
# Payer scorecard
# ---------------------------------------------------------------------------

def payer_scorecard(df):
    """One row per payer with the metrics a payer-relations meeting runs on:
    denial rate, average days to remit, net collection rate, and the share of
    that payer's denials that were preventable up front."""
    tp = df[df["payer_type"] != "Self-Pay"].copy()
    tp["denied_flag"] = denied_mask(tp)

    def _row(g):
        n = len(g)
        den = g["denied_flag"].sum()
        den_rows = g[g["denied_flag"]]
        prev = den_rows["preventable"].sum()
        return pd.Series({
            "claims": n,
            "denial_rate": den / n if n else np.nan,
            "avg_days_to_remit": g["days_to_remit"].mean(),
            "net_collection_rate": g["paid_amount"].sum() / g["allowed_amount"].sum(),
            "pct_denials_preventable": prev / den if den else np.nan,
            "denied_allowed": den_rows["allowed_amount"].sum(),
        })

    sc = tp.groupby("payer", observed=True).apply(_row).reset_index()
    return sc.sort_values("denial_rate", ascending=False)


# ---------------------------------------------------------------------------
# Decision model 1: appeal recovery
# ---------------------------------------------------------------------------

def recovery_opportunity(df, target_work_rate=0.85, expected_overturn=0.56):
    """
    Size the appeal backlog and the cash it represents.

    Logic: among recoverable denials, some were worked and some were not. The
    un-worked recoverable pool is money left on the table. At a realistic
    worked-appeal overturn rate, capturing a higher share of that pool yields
    incremental cash. Returns both the current state and a target state so the
    recommendation has a number attached, not a gesture.

    target_work_rate  : share of recoverable denials the team could realistically work
    expected_overturn : overturn rate on worked appeals (from disposition history)
    """
    rec = df[(df["recoverable"]) & denied_mask(df)].copy()

    recoverable_pool = rec["allowed_amount"].sum()

    already_recovered = rec.loc[rec["claim_status"] == "Recovered", "allowed_amount"].sum()
    not_worked_pool = rec.loc[rec["appeal_status"] == "Not Worked", "allowed_amount"].sum()

    # Incremental capture from lifting the work rate to target on the un-worked pool.
    incremental_cash = not_worked_pool * target_work_rate * expected_overturn

    by_cat = rec.groupby("denial_category", observed=True).agg(
        recoverable_claims=("claim_id", "count"),
        recoverable_dollars=("allowed_amount", "sum"),
        not_worked_dollars=("allowed_amount",
                            lambda s: s[rec.loc[s.index, "appeal_status"] == "Not Worked"].sum()),
    ).reset_index().sort_values("not_worked_dollars", ascending=False)
    by_cat["incremental_cash_at_target"] = (
        by_cat["not_worked_dollars"] * target_work_rate * expected_overturn
    )

    summary = {
        "recoverable_pool": float(recoverable_pool),
        "already_recovered": float(already_recovered),
        "not_worked_pool": float(not_worked_pool),
        "target_work_rate": target_work_rate,
        "expected_overturn": expected_overturn,
        "incremental_cash_at_target": float(incremental_cash),
    }
    return summary, by_cat


# ---------------------------------------------------------------------------
# Decision model 2: front-end prevention
# ---------------------------------------------------------------------------

def prevention_simulation(df, reduction=0.30, rework_cost=25.0):
    """
    Model the cash and labor impact of preventing front-end denials.

    Front-end denials (eligibility, authorization, duplicate, timely filing,
    COB) are the ones an eligibility-verification and auth-management workflow
    can actually stop before the claim goes out. Two effects are counted:
      1. Avoided permanent loss on the non-recoverable slice (timely filing,
         terminated coverage, duplicates) that mostly never comes back.
      2. Avoided rework cost on every prevented denial, at a per-claim rework
         cost that is deliberately conservative relative to published figures.

    reduction   : share of front-end denials eliminated by the new workflow
    rework_cost : fully-loaded cost to touch and rebill one denied claim
    """
    fe = df[
        denied_mask(df)
        & (df["denial_category"].isin(FRONT_END_CATEGORIES))
    ].copy()

    fe_claims = len(fe)
    fe_allowed = fe["allowed_amount"].sum()

    # Permanent-loss slice = front-end denials that are not recoverable and
    # were not already recovered. These are the true write-offs prevention avoids.
    perm_loss = fe[(~fe["recoverable"]) & (fe["claim_status"] != "Recovered")]
    perm_loss_dollars = perm_loss["allowed_amount"].sum()

    prevented_claims = fe_claims * reduction
    cash_saved = perm_loss_dollars * reduction
    rework_saved = prevented_claims * rework_cost

    by_cat = fe.groupby("denial_category", observed=True).agg(
        claims=("claim_id", "count"),
        allowed_dollars=("allowed_amount", "sum"),
    ).reset_index().sort_values("allowed_dollars", ascending=False)

    summary = {
        "front_end_denied_claims": int(fe_claims),
        "front_end_denied_allowed": float(fe_allowed),
        "permanent_loss_dollars": float(perm_loss_dollars),
        "reduction_modeled": reduction,
        "prevented_claims": float(prevented_claims),
        "cash_write_off_avoided": float(cash_saved),
        "rework_cost_avoided": float(rework_saved),
        "total_annual_benefit": float(cash_saved + rework_saved),
    }
    return summary, by_cat


# ---------------------------------------------------------------------------
# Plots
# ---------------------------------------------------------------------------

def plot_kpi_gauges(kpis, benchmarks, viz_dir="../visualizations"):
    """Three rate KPIs against targets, plus average days to remit, which is
    shown without a target (it is a turnaround measure, not days in A/R)."""
    metrics = [
        ("Denial rate", kpis["denial_rate"], benchmarks["denial_rate"], True),
        ("Clean claim rate", kpis["clean_claim_rate"], benchmarks["clean_claim_rate"], False),
        ("Net collection rate", kpis["net_collection_rate"], benchmarks["net_collection_rate"], False),
        ("Avg days to remit", kpis["avg_days_to_remit"], None, True),
    ]
    fig, axes = plt.subplots(1, 4, figsize=(15, 3.4))
    for ax, (name, val, bench, lower_better) in zip(axes, metrics):
        is_days = "days" in name.lower()
        if bench is None:
            color = PALETTE["neutral"]
        else:
            good = (val <= bench) if lower_better else (val >= bench)
            color = PALETTE["paid"] if good else PALETTE["denied"]
        ax.bar([name], [val], color=color, width=0.5, zorder=3)
        if bench is not None:
            ax.axhline(bench, color=PALETTE["neutral"], ls="--", lw=1.4, zorder=4)
        label = f"{val:,.0f}" if is_days else f"{val*100:,.1f}%"
        if bench is None:
            bench_label = "no target"
        else:
            bench_label = f"target {bench:,.0f}" if is_days else f"target {bench*100:,.0f}%"
        ax.text(0, val, f"  {label}", ha="center", va="bottom", fontweight="bold")
        ax.set_title(f"{name}\n({bench_label})", fontsize=11)
        ax.set_xticks([])
        if not is_days:
            ax.yaxis.set_major_formatter(mtick.FuncFormatter(lambda x, _: f"{x*100:.0f}%"))
    fig.suptitle("Revenue-cycle KPIs (dashed line = target)", fontsize=14, fontweight="bold", y=1.05)
    save_fig(fig, "01_kpi_scorecard.png", viz_dir)
    return fig


def plot_denial_pareto(cat_detail, viz_dir="../visualizations"):
    """Pareto of denied dollars by CARC, colored by preventability, with the
    cumulative line. The reason this chart leads the analysis is that it shows
    at a glance how few reason codes own most of the lost money."""
    d = cat_detail.head(11).copy()
    colors = [PALETTE["denied"] if p else PALETTE["neutral"] for p in d["preventable"]]

    # Short category aliases so the two-line tick labels don't collide.
    short = {"Coding / Missing Info": "Coding/Info", "Medical Necessity": "Med. Nec."}
    labels = [f"{c}\n{short.get(cat, cat)}" for c, cat in zip(d["denial_carc"], d["denial_category"])]

    fig, ax1 = plt.subplots(figsize=(13, 5.4))
    x = np.arange(len(d))
    ax1.bar(x, d["allowed_dollars"], color=colors, zorder=3)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, rotation=20, ha="right", fontsize=8.5)
    _dollars(ax1, "y")
    ax1.set_ylabel("Denied allowed dollars")

    ax2 = ax1.twinx()
    ax2.plot(x, d["cum_pct"] * 100, color=PALETTE["recoverable"], marker="o", lw=2, zorder=5)
    ax2.set_ylabel("Cumulative % of denied dollars")
    ax2.set_ylim(0, 105)
    ax2.axhline(80, color=PALETTE["writeoff"], ls=":", lw=1.3)
    ax2.grid(False)

    red = mpatch_proxy(PALETTE["denied"], "Preventable up front")
    grey = mpatch_proxy(PALETTE["neutral"], "Clinical / not front-end")
    ax1.legend(handles=[red, grey], loc="upper right")
    ax1.set_title("Where the denied dollars actually are (Pareto by reason code)")
    save_fig(fig, "02_denial_pareto.png", viz_dir)
    return fig


def mpatch_proxy(color, label):
    import matplotlib.patches as mpatches
    return mpatches.Patch(color=color, label=label)


def plot_denial_by_payer(payer_den, viz_dir="../visualizations"):
    """Denial rate by payer with denied-dollar magnitude annotated. The
    outlier payer should be visually obvious; that is the story."""
    d = payer_den.sort_values("denial_rate", ascending=True)
    fig, ax = plt.subplots(figsize=(11, 4.6))
    colors = [PALETTE["denied"] if r > 0.11 else PALETTE["recoverable"] for r in d["denial_rate"]]
    ax.barh(d["payer"], d["denial_rate"] * 100, color=colors, zorder=3)
    for y, (r, dollars) in enumerate(zip(d["denial_rate"], d["denied_allowed"])):
        ax.text(r * 100 + 0.2, y, f"{r*100:.1f}%  (${dollars:,.0f} denied)",
                va="center", fontsize=9)
    ax.set_xlabel("Denial rate (%)")
    ax.set_xlim(0, max(d["denial_rate"]) * 100 + 6)
    ax.set_title("Denial rate by payer")
    save_fig(fig, "03_denial_by_payer.png", viz_dir)
    return fig


def plot_denial_by_service_line(sl_den, viz_dir="../visualizations"):
    """Service-line denial view. Emergency's eligibility skew shows up here."""
    d = sl_den.sort_values("denied_allowed", ascending=True)
    fig, ax = plt.subplots(figsize=(11, 4.8))
    ax.barh(d["service_line"], d["denied_allowed"], color=PALETTE["denied"], zorder=3)
    for y, (dollars, rate) in enumerate(zip(d["denied_allowed"], d["denial_rate"])):
        ax.text(dollars, y, f"  ${dollars:,.0f}  ({rate*100:.1f}% of claims)",
                va="center", fontsize=9)
    _dollars(ax, "x")
    ax.set_xlabel("Denied allowed dollars")
    ax.set_title("Denied dollars by service line")
    save_fig(fig, "04_denial_by_service_line.png", viz_dir)
    return fig


def plot_time_to_remittance(ttr, viz_dir="../visualizations"):
    """Stacked allowed dollars by days from submission to remittance, denied
    vs not denied. Includes fully paid claims; this is not an A/R balance."""
    fig, ax = plt.subplots(figsize=(10.5, 4.8))
    buckets = ttr.index.tolist()
    not_denied = ttr.get("Not denied", pd.Series(0, index=buckets))
    denied = ttr.get("Denied", pd.Series(0, index=buckets))
    ax.bar(buckets, not_denied, label="Not denied", color=PALETTE["paid"], zorder=3)
    ax.bar(buckets, denied, bottom=not_denied, label="Denied", color=PALETTE["denied"], zorder=3)
    _dollars(ax, "y")
    ax.set_ylabel("Allowed dollars (all claims)")
    ax.set_xlabel("Days from submission to remittance")
    ax.set_title("Time to remittance: denied claims take longer to remit")
    ax.legend()
    save_fig(fig, "05_time_to_remittance.png", viz_dir)
    return fig


def plot_recovery_waterfall(rec_summary, viz_dir="../visualizations"):
    """Recoverable pool -> already recovered -> un-worked -> incremental capture.
    A waterfall makes the 'money left on the table' number impossible to miss."""
    pool = rec_summary["recoverable_pool"]
    recovered = rec_summary["already_recovered"]
    not_worked = rec_summary["not_worked_pool"]
    incr = rec_summary["incremental_cash_at_target"]

    labels = ["Recoverable\npool", "Already\nrecovered", "Un-worked\n(left on table)", "Capturable\nat target"]
    values = [pool, recovered, not_worked, incr]
    colors = [PALETTE["recoverable"], PALETTE["paid"], PALETTE["writeoff"], PALETTE["partial"]]

    fig, ax = plt.subplots(figsize=(10, 4.6))
    ax.bar(labels, values, color=colors, zorder=3)
    for i, v in enumerate(values):
        ax.text(i, v, f"${v:,.0f}", ha="center", va="bottom", fontweight="bold", fontsize=10)
    _dollars(ax, "y")
    ax.set_title("Appeal recovery: sizing the un-worked backlog")
    save_fig(fig, "06_recovery_opportunity.png", viz_dir)
    return fig


def plot_prevention_impact(prev_summary, prev_by_cat, viz_dir="../visualizations"):
    """Front-end prevention: category volume plus the two-part annual benefit."""
    fig, (axL, axR) = plt.subplots(1, 2, figsize=(14, 4.6), gridspec_kw={"width_ratios": [1.3, 1]})

    d = prev_by_cat.sort_values("allowed_dollars", ascending=True)
    axL.barh(d["denial_category"], d["allowed_dollars"], color=PALETTE["denied"], zorder=3)
    _dollars(axL, "x")
    axL.set_title("Front-end denied dollars by category")
    axL.set_xlabel("Denied allowed dollars")

    parts = ["Write-off\navoided", "Rework cost\navoided"]
    vals = [prev_summary["cash_write_off_avoided"], prev_summary["rework_cost_avoided"]]
    axR.bar(parts, vals, color=[PALETTE["paid"], PALETTE["recoverable"]], zorder=3)
    for i, v in enumerate(vals):
        axR.text(i, v, f"${v:,.0f}", ha="center", va="bottom", fontweight="bold")
    _dollars(axR, "y")
    total = prev_summary["total_annual_benefit"]
    axR.set_title(f"Annual benefit at {int(prev_summary['reduction_modeled']*100)}% reduction\n"
                  f"Total ≈ ${total:,.0f}")
    save_fig(fig, "07_prevention_impact.png", viz_dir)
    return fig


# ---------------------------------------------------------------------------
# Metrics export
# ---------------------------------------------------------------------------

def export_metrics(path, **blocks):
    """Write all computed metrics to a single JSON so the README and executive
    summary can reference exact runtime numbers without re-running anything."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)

    def _clean(o):
        if isinstance(o, dict):
            return {k: _clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [_clean(v) for v in o]
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return float(o)
        return o

    with open(path, "w") as f:
        json.dump(_clean(blocks), f, indent=2)
    return path
