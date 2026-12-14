import pandas as pd

from us_credit_market_client.weekly import (
    build_weekly_report,
    cds_weekly_changes,
    cmdi_weekly_summary,
    hqm_monthly_changes,
)


def test_consecutive_unknown_cds_methodologies_are_not_comparable():
    history = pd.DataFrame(
        {
            "observation_date": ["2025-01-03", "2025-01-10"],
            "methodology": pd.Series([None, None], dtype=object),
            "tickets_total": [100, 120],
            "dollar_volume_total": [150, 160],
        }
    )

    compared = cds_weekly_changes(history)

    assert compared["is_comparable_week"].tolist() == [False, False]
    assert compared["comparison_reason"].iat[1] == "unknown_methodology"
    assert compared[["tickets_total_wow_pct", "dollar_volume_total_wow_pct"]].isna().all().all()


def test_hqm_change_uses_adjacent_calendar_month_across_year_end():
    rates = pd.DataFrame(
        {
            "month": ["2024-12", "2024-12", "2025-01", "2025-01", "2025-03", "2025-03"],
            "maturity_years": [2, 10, 2, 10, 2, 10],
            "yield_pct": [4.0, 5.0, 4.5, 5.25, 4.75, 5.5],
        }
    ).assign(basis="monthly_average", rate_type="par")

    compared = hqm_monthly_changes(rates)

    changes = ["change_2y_bp", "change_10y_bp"]
    assert compared.loc["2025-01", changes].tolist() == [50, 25]
    assert compared.loc["2025-03", changes].isna().all()
    assert compared.loc["2025-03", "slope_10y_minus_2y_bp"] == 75


def test_cmdi_summary_picks_observation_date_and_preserves_available_metadata():
    history = pd.DataFrame(
        {
            "observation_date": ["2025-01-10", "2025-01-03"],
            "source_release_date": ["2025-01-24", "2025-01-24"],
            "api_updated_at": pd.to_datetime(["2025-01-24T15:00:00Z", "2025-01-29T15:00:00Z"]),
            "source": ["Synthetic source", "Synthetic source"],
            "market": [0.32, 0.22],
            "ig": [0.21, 0.19],
            "hy": [0.39, 0.33],
            "percentiles_p50": [0.27, 0.21],
        }
    )

    latest = cmdi_weekly_summary(history).iloc[0]
    assert latest["observation_date"] == "2025-01-10"
    assert latest["api_updated_at"] == pd.Timestamp("2025-01-24T15:00:00Z")
    assert latest["source_release_date"] == "2025-01-24"
    assert latest["percentiles_p50"] == 0.27
    assert cmdi_weekly_summary(history.drop(columns="source_release_date"))["source_release_date"].isna().all()


def test_weekly_report_keeps_each_source_period_and_explains_unavailable_changes():
    updated = pd.Timestamp("2025-01-29T15:00:00Z")
    cmdi = pd.DataFrame({
        "observation_date": ["2025-01-10"], "market": [0.32], "ig": [0.21], "hy": [0.39],
        "percentiles_p50": [0.27], "source": ["CMDI source"], "api_updated_at": [updated],
    })
    hqm = pd.DataFrame({
        "month": ["2024-12", "2024-12"], "maturity_years": [2, 10], "yield_pct": [4.0, 5.0],
    }).assign(basis="monthly_average", rate_type="par", source="HQM source", api_updated_at=updated)
    cds = pd.DataFrame({
        "observation_date": ["2022-11-25", "2022-12-02"],
        "source_release_date": ["2022-12-05", "2022-12-12"],
        "methodology": ["2013", "2022-12"],
        "notional_total": [1000, 1200], "tickets_total": [10, 15],
        "dollar_volume_total": [75, 100],
    }).assign(source="CDS source", api_updated_at=updated)

    report = build_weekly_report(cmdi, hqm, cds).set_index(["dataset", "metric"])

    assert report.loc["CMDI", "observation_period"].eq("2025-01-10").all()
    assert report.loc["HQM", "observation_period"].eq("2024-12").all()
    assert report.loc["CDS", "observation_period"].eq("2022-12-02").all()
    assert report.loc["CDS", "source_release_date"].eq("2022-12-12").all()
    assert report.loc[("HQM", "slope_10y_minus_2y_bp"), "value"] == 100
    assert report.loc[("HQM", "change_2y_bp"), "reason"] == "no_previous_month"
    assert report.loc[("CDS", "tickets_total_wow_pct"), "reason"] == "methodology_change"
    assert pd.isna(report.loc[("CDS", "tickets_total_wow_pct"), "value"])
