from collections import Counter

import pandas as pd

from us_credit_market_client.quality import (
    ISSUE_COLUMNS,
    build_quality_report,
    cds_methodology_issues,
    hqm_basis_unit_issues,
    invalid_hqm_maturity_issues,
    invalid_period_issues,
    missing_value_issues,
)


def test_missing_value_issues_counts_absent_columns_and_nulls_but_preserves_zero():
    cmdi = pd.DataFrame(
        {
            "observation_date": ["2025-01-03", "2025-01-10"],
            "market": [0.0, None],
            "source_release_date": [None, None],
        }
    )

    issues = missing_value_issues(
        cmdi, dataset="CMDI", period_column="observation_date", required=("market", "ig")
    )

    assert list(issues) == ISSUE_COLUMNS
    assert issues[["observation_period", "field"]].to_records(index=False).tolist() == [
        ("2025-01-10", "market"), ("2025-01-03", "ig"), ("2025-01-10", "ig")
    ]
    assert issues["reason"].eq("missing_required_value").all()


def test_invalid_periods_distinguish_bad_formats_non_fridays_and_nulls():
    weekly = pd.DataFrame({
        "observation_date": ["2025-01-03", "2025-01-04", "2025-02-30", None],
    })
    monthly = pd.DataFrame({"month": ["2025-01", "2025-1", "2025-13", None]})

    weekly_issues = invalid_period_issues(
        weekly, dataset="CDS", period_column="observation_date", frequency="weekly"
    )
    month_issues = invalid_period_issues(monthly, dataset="HQM", period_column="month", frequency="monthly")

    assert weekly_issues["observation_period"].tolist() == ["2025-01-04", "2025-02-30"]
    assert month_issues["observation_period"].tolist() == ["2025-1", "2025-13"]
    assert weekly_issues["reason"].eq("invalid_period").all()
    assert month_issues["reason"].eq("invalid_period").all()


def test_hqm_maturities_respect_the_rate_type_and_keep_missing_separate():
    rates = pd.DataFrame({
        "month": [f"2025-{month:02d}" for month in range(1, 10)],
        "rate_type": ["par", "par", "spot", "spot", "spot", "spot", "spot", "spot", "par"],
        "maturity_years": [2, 2.5, 0.5, 100, 10.25, True, None, float("inf"), "bad"],
    })

    issues = invalid_hqm_maturity_issues(rates)

    assert issues["observation_period"].tolist() == [
        "2025-02", "2025-05", "2025-06", "2025-08", "2025-09",
    ]
    assert issues["reason"].eq("invalid_maturity").all()


def test_hqm_units_distinguish_wrong_basis_and_mismatched_labels():
    rates = pd.DataFrame({
        "month": ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06"],
        "basis": ["monthly_average", "end_of_month", "monthly_average", "weekly", "end_of_month", None],
        "units": [
            "percent, monthly average", "percent, end of month", "percent, end of month",
            "percent, monthly average", None, "percent, monthly average",
        ],
    })

    issues = hqm_basis_unit_issues(rates)

    assert issues[["observation_period", "field", "reason"]].to_records(index=False).tolist() == [
        ("2025-04", "basis", "invalid_basis"),
        ("2025-03", "units", "unit_basis_mismatch"),
    ]


def test_cds_method_switch_uses_sorted_dates_and_ignores_unknown_methods():
    history = pd.DataFrame({
        "observation_date": ["2022-12-16", "2022-12-02", "2022-11-25", "2022-12-09"],
        "methodology": ["2022-12", "2022-12", "2013", None],
    })

    issues = cds_methodology_issues(history)

    assert issues["observation_period"].tolist() == ["2022-12-02"]
    assert issues["reason"].tolist() == ["methodology_change"]


def test_quality_report_finds_all_planted_issues_without_flagging_valid_rows():
    cmdi = pd.DataFrame({
        "observation_date": ["2025-01-03", "2025-01-10"],
        "market": [0.0, 0.15], "ig": [0.1, 0.2], "hy": [0.2, 0.3],
    })
    hqm = pd.DataFrame({
        "month": ["2025-01"], "rate_type": ["par"], "basis": ["monthly_average"],
        "maturity_years": [2.0], "yield_pct": [4.5], "units": ["percent, monthly average"],
    })
    cds = pd.DataFrame({
        "observation_date": ["2025-01-03", "2025-01-10"], "methodology": ["A", "A"],
        "notional_total": [100, 90], "tickets_total": [0, 5], "dollar_volume_total": [0, 8],
    })
    clean = build_quality_report(cmdi, hqm, cds)
    assert clean.empty
    assert list(clean.columns) == ISSUE_COLUMNS

    cmdi = pd.concat([cmdi, cmdi.iloc[[0]].assign(ig=None)], ignore_index=True)
    hqm = pd.concat([hqm, hqm.assign(
        month="2025-1", maturity_years=2.5, units="percent, end of month",
    )], ignore_index=True)
    cds.loc[1, "methodology"] = "B"
    cds = pd.concat([cds, cds.iloc[[1]].assign(
        observation_date="2025-01-11", methodology="C",
    )], ignore_index=True)

    report = build_quality_report(cmdi, hqm, cds)
    assert Counter(report.itertuples(index=False, name=None)) == {
        ("CMDI", "2025-01-03", "observation_date", "duplicate_key"): 2,
        ("CMDI", "2025-01-03", "ig", "missing_required_value"): 1,
        ("HQM", "2025-1", "month", "invalid_period"): 1,
        ("HQM", "2025-1", "maturity_years", "invalid_maturity"): 1,
        ("HQM", "2025-1", "units", "unit_basis_mismatch"): 1,
        ("CDS", "2025-01-11", "observation_date", "invalid_period"): 1,
        ("CDS", "2025-01-10", "methodology", "methodology_change"): 1,
    }
