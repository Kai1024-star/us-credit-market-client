import pandas as pd

from us_credit_market_client import comparison
from us_credit_market_client.comparison import add_hqm_differences, mark_hqm_matches


def test_hqm_tolerance_includes_boundary_and_preserves_missing_differences():
    aligned = pd.DataFrame(
        {
            "api_yield_pct": [5.165, 5.166, None, 5.16, None],
            "treasury_yield_pct": [5.16, 5.16, 5.16, None, None],
        }
    )

    compared = mark_hqm_matches(add_hqm_differences(aligned))

    assert compared["difference_bp"].iloc[:2].tolist() == [0.5, 0.6]
    assert compared["status"].tolist() == [
        "match",
        "outside_tolerance",
        "missing_api",
        "missing_treasury",
        "missing_both",
    ]
    assert compared["difference_bp"].iloc[2:].isna().all()


def test_reference_comparison_preserves_unsupported_and_missing_positions(monkeypatch, tmp_path):
    def api_row(month, maturity, rate):
        return pd.DataFrame({"month": [month], "maturity_years": [maturity], "yield_pct": [rate]})

    catalog = pd.DataFrame({"rate_type": ["spot", "spot", "par"], "maturity_years": [2, 2.5, 2]})
    treasury = pd.DataFrame(
        [
            ("2024-01", 2, "spot", "monthly_average", 4.5),
            ("2024-01", 2, "par", "monthly_average", 4.36),
            ("2024-01", 2.5, "spot", "monthly_average", 4.6),
        ],
        columns=[*comparison.HQM_KEYS, "yield_pct"],
    )
    spot_calls = []

    def spot(maturity, basis):
        spot_calls.append((maturity, basis))
        month = "2024-01" if maturity == 2 else "2024-02"
        return api_row(month, maturity, 4.5).assign(basis=basis)

    monkeypatch.setattr(comparison, "get_hqm_maturities", lambda: catalog)
    monkeypatch.setattr(comparison, "get_hqm_par", lambda basis: api_row("2024-01", 2, 4.35).assign(basis=basis))
    monkeypatch.setattr(comparison, "get_hqm_spot", spot)
    monkeypatch.setattr(comparison, "download_hqm_reference_workbooks", lambda directory: {})
    monkeypatch.setattr(comparison, "read_hqm_workbooks", lambda workbooks: treasury)

    result = comparison.compare_reference_hqm(
        ["2024-01"], [2, 2.5], bases=["monthly_average"], download_directory=tmp_path
    )

    assert result["status"].tolist() == ["match", "outside_tolerance", "missing_api", "unsupported"]
    assert spot_calls == [(2, "monthly_average"), (2.5, "monthly_average")]
