"""Tests for the denial rule and the open-A/R calculation.

Run from the repo root:  python -m pytest
"""

import pandas as pd
import pytest

from src import utils as u


def _claims(rows):
    """Build a small enriched claim frame. Each row: (claim_id, status, carc,
    allowed, paid, submission_date, remit_date)."""
    df = pd.DataFrame(rows, columns=[
        "claim_id", "claim_status", "denial_carc", "allowed_amount",
        "paid_amount", "submission_date", "remit_date",
    ])
    df["payer"] = "Test Payer"
    df["payer_type"] = "Commercial"
    df["service_line"] = "Radiology"
    df["billed_amount"] = df["allowed_amount"]
    df["appeal_status"] = "N/A"
    df["submission_date"] = pd.to_datetime(df["submission_date"])
    df["remit_date"] = pd.to_datetime(df["remit_date"])
    return u.enrich(df)


# ---------------------------------------------------------------------------
# Open A/R
# ---------------------------------------------------------------------------

def test_fully_paid_claim_adds_zero_to_open_ar():
    df = _claims([
        ("C1", "Paid", None, 100.0, 100.0, "2024-11-01", "2024-12-01"),
    ])
    summary, by_bucket = u.open_ar(df, as_of="2024-12-31")
    assert summary["open_balance"] == 0.0
    assert summary["open_claims"] == 0
    assert by_bucket.to_numpy().sum() == 0.0


def test_open_ar_counts_unremitted_balance_and_ignores_later_submissions():
    df = _claims([
        ("C1", "Paid", None, 100.0, 100.0, "2024-11-01", "2024-12-01"),   # paid in full: $0
        ("C2", "Paid", None, 100.0, 100.0, "2024-12-15", "2025-01-20"),   # not remitted yet: $100
        ("C3", "Paid", None, 100.0, 100.0, "2025-01-05", "2025-02-01"),   # submitted after as-of
    ])
    summary, _ = u.open_ar(df, as_of="2024-12-31")
    assert summary["open_balance"] == pytest.approx(100.0)
    assert summary["open_claims"] == 1


def test_time_to_remittance_is_not_open_ar():
    # The turnaround view includes paid claims at full allowed value; open A/R does not.
    df = _claims([
        ("C1", "Paid", None, 100.0, 100.0, "2024-11-01", "2024-12-01"),
    ])
    ttr = u.time_to_remittance(df)
    assert ttr.to_numpy().sum() == pytest.approx(100.0)
    assert u.open_ar(df, as_of="2024-12-31")[0]["open_balance"] == 0.0


# ---------------------------------------------------------------------------
# Denial rule
# ---------------------------------------------------------------------------

@pytest.fixture
def conflict_df():
    return _claims([
        ("C1", "Denied", "CO-45", 100.0, 0.0, "2024-06-01", "2024-07-15"),   # conflict
        ("C2", "Denied", "CO-197", 200.0, 0.0, "2024-06-01", "2024-07-15"),  # true denial
        ("C3", "Paid", None, 300.0, 300.0, "2024-06-01", "2024-07-01"),
    ])


def test_denied_co45_is_not_a_denial(conflict_df):
    assert u.denied_mask(conflict_df).tolist() == [False, True, False]

    kpis = u.compute_kpis(conflict_df)
    assert kpis["denied_claims"] == 1
    assert kpis["denied_allowed_dollars"] == pytest.approx(200.0)

    pareto = u.denial_category_detail(conflict_df)
    assert pareto["denial_carc"].tolist() == ["CO-197"]

    sc = u.payer_scorecard(conflict_df)
    assert sc["denial_rate"].iloc[0] == pytest.approx(1 / 3)
    assert sc["denied_allowed"].iloc[0] == pytest.approx(200.0)

    by_payer = u.denial_by(conflict_df, "payer")
    assert int(by_payer["denied"].iloc[0]) == 1


def test_denied_co45_is_reported_as_conflict(conflict_df):
    dq = u.denial_conflicts(conflict_df)
    assert dq["status_denied_code_not_denial"] == 1
    assert dq["code_denial_status_not_denied"] == 0
    assert dq["total_conflict_rows"] == 1
