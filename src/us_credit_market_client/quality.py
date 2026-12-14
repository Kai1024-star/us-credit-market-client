"""Check normalized observations before they are used in a market report."""

from collections.abc import Iterable
from typing import Literal

import pandas as pd


ISSUE_COLUMNS = ["dataset", "observation_period", "field", "reason"]


def issues_for_rows(
    frame: pd.DataFrame,
    mask: pd.Series,
    *,
    dataset: str,
    period_column: str,
    field: str,
    reason: str,
) -> pd.DataFrame:
    """Turn the rows selected by a check into the common issue format."""
    issues = frame.loc[mask].reindex(columns=[period_column]).rename(
        columns={period_column: "observation_period"}
    )
    issues = issues.assign(dataset=dataset, field=field, reason=reason)
    return issues[ISSUE_COLUMNS].reset_index(drop=True)


def duplicate_key_issues(
    frame: pd.DataFrame, *, dataset: str, period_column: str, keys: Iterable[str]
) -> pd.DataFrame:
    """Return one issue row per record that shares a complete key."""
    key_columns = list(keys)
    records = frame.reindex(columns=key_columns)
    duplicate = records.notna().all(axis=1) & records.duplicated(keep=False)
    return issues_for_rows(
        frame, duplicate, dataset=dataset, period_column=period_column,
        field=", ".join(key_columns), reason="duplicate_key",
    )


def missing_value_issues(
    frame: pd.DataFrame, *, dataset: str, period_column: str, required: Iterable[str]
) -> pd.DataFrame:
    """Report null or absent required fields while preserving each observation period."""
    values = frame.reindex(columns=list(dict.fromkeys(required)))
    issues = [
        issues_for_rows(
            frame, values[field].isna(), dataset=dataset, period_column=period_column,
            field=field, reason="missing_required_value",
        )
        for field in values
    ]
    return pd.concat(issues, ignore_index=True) if issues else pd.DataFrame(columns=ISSUE_COLUMNS)


def _valid_periods(text: pd.Series, frequency: Literal["weekly", "monthly"]) -> pd.Series:
    formats = {"weekly": "%Y-%m-%d", "monthly": "%Y-%m"}
    if frequency not in formats:
        raise ValueError("frequency must be 'weekly' or 'monthly'")

    date_format = formats[frequency]
    parsed = pd.to_datetime(text, format=date_format, errors="coerce")
    valid = parsed.dt.strftime(date_format).eq(text)
    if frequency == "weekly":
        valid &= parsed.dt.day_of_week.eq(4)
    return valid.fillna(False)


def invalid_period_issues(
    frame: pd.DataFrame,
    *,
    dataset: str,
    period_column: str,
    frequency: Literal["weekly", "monthly"],
) -> pd.DataFrame:
    """Report malformed months and weekly dates that do not end on a Friday."""
    text = frame.reindex(columns=[period_column])[period_column].astype("string")
    return issues_for_rows(
        frame, text.notna() & ~_valid_periods(text, frequency), dataset=dataset,
        period_column=period_column, field=period_column, reason="invalid_period",
    )


def invalid_hqm_maturity_issues(frame: pd.DataFrame) -> pd.DataFrame:
    """Check the Treasury spot grid and the separate set of par maturities."""
    keys = frame.reindex(columns=["maturity_years", "rate_type"])
    raw = keys["maturity_years"]
    maturity = pd.to_numeric(raw.astype("string"), errors="coerce")
    rate_type = keys["rate_type"]

    spot_range = maturity.between(0.5, 100)
    spot_valid = (spot_range & maturity.where(spot_range).mul(2).mod(1).eq(0)).fillna(False)
    par_valid = maturity.isin([2, 5, 10, 30])
    invalid = raw.notna() & (
        (rate_type.eq("spot") & ~spot_valid) | (rate_type.eq("par") & ~par_valid)
    ).fillna(False)
    return issues_for_rows(
        frame, invalid, dataset="HQM", period_column="month",
        field="maturity_years", reason="invalid_maturity",
    )


def hqm_basis_unit_issues(frame: pd.DataFrame) -> pd.DataFrame:
    """Report unrecognized HQM bases and unit labels that disagree with them."""
    metadata = frame.reindex(columns=["basis", "units"])
    basis, units = metadata["basis"], metadata["units"]
    expected = basis.map({
        "monthly_average": "percent, monthly average",
        "end_of_month": "percent, end of month",
    })

    invalid_basis = basis.notna() & expected.isna()
    wrong_units = expected.notna() & units.notna() & units.ne(expected)
    return pd.concat(
        [
            issues_for_rows(
                frame, invalid_basis, dataset="HQM", period_column="month",
                field="basis", reason="invalid_basis",
            ),
            issues_for_rows(
                frame, wrong_units, dataset="HQM", period_column="month",
                field="units", reason="unit_basis_mismatch",
            ),
        ],
        ignore_index=True,
    )


def cds_methodology_issues(history: pd.DataFrame) -> pd.DataFrame:
    """Report each change between consecutive records with known methodologies."""
    records = history.reindex(columns=["observation_date", "methodology"])
    dates = records["observation_date"].astype("string")
    ordered = records.assign(observation_date=dates)
    ordered = ordered.loc[_valid_periods(dates, "weekly")].sort_values("observation_date")
    unique_week = ~ordered["observation_date"].duplicated(keep=False)
    current = ordered["methodology"].where(unique_week)
    previous = current.shift()
    changed = current.notna() & previous.notna() & current.ne(previous)
    return issues_for_rows(
        ordered, changed, dataset="CDS", period_column="observation_date",
        field="methodology", reason="methodology_change",
    )


def build_quality_report(
    cmdi_history: pd.DataFrame, hqm_rates: pd.DataFrame, cds_history: pd.DataFrame
) -> pd.DataFrame:
    """Return issue rows for normalized CMDI, HQM, and CDS tables.

    Supply HQM rows with a rate_type column identifying 'par' or 'spot'.
    Required values include the observation keys, headline measurements,
    HQM units, and CDS methodology. Source release dates are optional.
    """
    datasets = [
        ("CMDI", cmdi_history, ("observation_date",), ("market", "ig", "hy"), "weekly"),
        ("HQM", hqm_rates, ("month", "rate_type", "basis", "maturity_years"),
         ("yield_pct", "units"), "monthly"),
        ("CDS", cds_history, ("observation_date",),
         ("methodology", "notional_total", "tickets_total", "dollar_volume_total"), "weekly"),
    ]
    issues = []
    for dataset, frame, keys, fields, frequency in datasets:
        context = {"dataset": dataset, "period_column": keys[0]}
        issues.extend([
            duplicate_key_issues(frame, keys=keys, **context),
            missing_value_issues(frame, required=keys + fields, **context),
            invalid_period_issues(frame, frequency=frequency, **context),
        ])
    issues.extend([
        invalid_hqm_maturity_issues(hqm_rates),
        hqm_basis_unit_issues(hqm_rates),
        cds_methodology_issues(cds_history),
    ])
    return pd.concat(issues, ignore_index=True)
