"""Calculate weekly credit-market report measures from normalized data."""
import pandas as pd


def cds_weekly_changes(history: pd.DataFrame) -> pd.DataFrame:
    frame = history.sort_values("observation_date", ignore_index=True)
    dates = pd.to_datetime(frame["observation_date"], format="%Y-%m-%d")
    consecutive = dates.diff().dt.days.eq(7)
    same_method = frame["methodology"].eq(frame["methodology"].shift())
    known_method = frame["methodology"].notna() & frame["methodology"].shift().notna()
    frame["is_comparable_week"] = (consecutive & known_method & same_method).fillna(False)
    frame["comparison_reason"] = pd.Series(pd.NA, index=frame.index, dtype="string")
    frame.loc[~consecutive, "comparison_reason"] = "no_consecutive_week"
    frame.loc[consecutive & ~known_method, "comparison_reason"] = "unknown_methodology"
    changed = consecutive & known_method & ~same_method.fillna(False)
    frame.loc[changed, "comparison_reason"] = "methodology_change"
    for field in ("tickets_total", "dollar_volume_total"):
        current = frame[field]
        previous = current.shift()
        comparable = frame["is_comparable_week"]
        missing = current.isna() | previous.isna()
        valid = comparable & ~missing & previous.ne(0)
        frame[f"{field}_wow_pct"] = (current / previous.where(valid) - 1) * 100

        reason = frame["comparison_reason"].copy()
        reason.loc[comparable & missing] = "missing_value"
        reason.loc[comparable & ~missing & previous.eq(0)] = "zero_previous"
        frame[f"{field}_wow_reason"] = reason
    return frame


def hqm_monthly_changes(
    rates: pd.DataFrame, *, basis: str = "monthly_average", rate_type: str = "par"
) -> pd.DataFrame:
    """Align the two- and ten-year HQM yields on the observation month."""
    selected = rates.loc[
        rates["basis"].eq(basis)
        & rates["rate_type"].eq(rate_type)
        & rates["maturity_years"].isin([2, 10])
    ]
    wide = selected.pivot(index="month", columns="maturity_years", values="yield_pct")
    wide = wide.reindex(columns=[2, 10]).sort_index()
    wide["slope_10y_minus_2y_bp"] = (wide[10] - wide[2]) * 100

    months = pd.Series(pd.PeriodIndex(wide.index, freq="M"), index=wide.index)
    consecutive = months.eq(months.shift() + 1)
    for maturity in (2, 10):
        values = wide[maturity]
        wide[f"change_{maturity}y_bp"] = (values.diff() * 100).where(consecutive)
        reason = pd.Series(pd.NA, index=wide.index, dtype="string")
        reason.loc[~consecutive] = "no_previous_month"
        missing = values.isna() | values.shift().isna()
        reason.loc[consecutive & missing] = "missing_yield"
        wide[f"change_{maturity}y_reason"] = reason
    return wide


def cmdi_weekly_summary(history: pd.DataFrame) -> pd.DataFrame:
    """Return the newest CMDI observation with its own percentile bands and dates."""
    latest = history.sort_values("observation_date").tail(1).copy()
    if "source_release_date" not in latest:
        latest["source_release_date"] = pd.NaT
    bands = [column for column in latest if column.startswith("percentiles_")]
    columns = [
        "observation_date", "source_release_date", "api_updated_at", "source",
        "market", "ig", "hy",
    ]
    return latest.loc[:, columns + bands].reset_index(drop=True)


def cmdi_report_rows(history: pd.DataFrame) -> pd.DataFrame:
    """Return one report row per CMDI reading or percentile band."""
    latest = cmdi_weekly_summary(history).rename(
        columns={"observation_date": "observation_period"}
    )
    dates = ["observation_period", "source_release_date", "api_updated_at", "source"]
    rows = latest.melt(id_vars=dates, var_name="metric", value_name="value")
    return rows.assign(dataset="CMDI", units="index (0–1)")


def _attach_report_reasons(
    rows: pd.DataFrame, latest: pd.DataFrame, reason_columns: dict[str, str], missing_reason: str
) -> pd.DataFrame:
    reasons = latest[["observation_period", *reason_columns]].rename(columns=reason_columns)
    reasons = reasons.melt(id_vars="observation_period", var_name="metric", value_name="reason")
    rows = rows.merge(reasons, on=["observation_period", "metric"], how="left", validate="one_to_one")
    missing = rows["value"].isna() & rows["reason"].isna()
    rows.loc[missing, "reason"] = missing_reason
    return rows


def hqm_report_rows(
    rates: pd.DataFrame, *, basis: str = "monthly_average", rate_type: str = "par"
) -> pd.DataFrame:
    """Return the latest HQM yields, slope, and monthly changes in long form."""
    latest = hqm_monthly_changes(rates, basis=basis, rate_type=rate_type).tail(1)
    latest = latest.rename(columns={2: "yield_2y_pct", 10: "yield_10y_pct"})
    latest = latest.rename_axis("observation_period").reset_index()
    metrics = [
        "yield_2y_pct", "yield_10y_pct", "slope_10y_minus_2y_bp",
        "change_2y_bp", "change_10y_bp",
    ]
    rows = latest.melt(
        id_vars="observation_period", value_vars=metrics,
        var_name="metric", value_name="value",
    )
    same_series = rates["basis"].eq(basis) & rates["rate_type"].eq(rate_type)
    months = rates["month"].isin(rows["observation_period"])
    tenors = rates["maturity_years"].isin([2, 10])
    metadata = rates.loc[
        same_series & months & tenors, ["month", "source", "api_updated_at"]
    ].drop_duplicates().rename(columns={"month": "observation_period"})

    rows = rows.merge(metadata, on="observation_period", how="left", validate="many_to_one")
    rows["units"] = rows["metric"].str.endswith("_pct").map(
        {True: "percent", False: "basis points"}
    )

    reason_columns = {
        "change_2y_reason": "change_2y_bp",
        "change_10y_reason": "change_10y_bp",
    }
    rows = _attach_report_reasons(rows, latest, reason_columns, "missing_yield")
    return rows.assign(dataset="HQM", basis=basis, rate_type=rate_type, source_release_date=pd.NaT)


def cds_report_rows(history: pd.DataFrame) -> pd.DataFrame:
    """Return the latest CDS amounts, trade counts, and comparable weekly changes."""
    latest = cds_weekly_changes(history).tail(1).rename(
        columns={"observation_date": "observation_period"}
    )
    metadata = [
        "observation_period", "source_release_date",
        "api_updated_at", "source", "methodology",
    ]
    units = {
        "notional_total": "USD millions",
        "tickets_total": "trades",
        "dollar_volume_total": "USD millions",
        "tickets_total_wow_pct": "percent",
        "dollar_volume_total_wow_pct": "percent",
    }
    rows = latest.melt(
        id_vars=metadata, value_vars=list(units),
        var_name="metric", value_name="value",
    )
    reason_columns = {
        "tickets_total_wow_reason": "tickets_total_wow_pct",
        "dollar_volume_total_wow_reason": "dollar_volume_total_wow_pct",
    }
    rows = _attach_report_reasons(rows, latest, reason_columns, "missing_value")
    return rows.assign(dataset="CDS", units=rows["metric"].map(units))


def build_weekly_report(
    cmdi_history: pd.DataFrame,
    hqm_rates: pd.DataFrame,
    cds_history: pd.DataFrame,
    *,
    hqm_basis: str = "monthly_average",
    hqm_rate_type: str = "par",
) -> pd.DataFrame:
    """Combine the newest available CMDI, HQM, and CDS observations in one table."""
    report = pd.concat(
        [
            cmdi_report_rows(cmdi_history),
            hqm_report_rows(hqm_rates, basis=hqm_basis, rate_type=hqm_rate_type),
            cds_report_rows(cds_history),
        ],
        ignore_index=True,
    )
    missing = report["value"].isna() & report["reason"].isna()
    report.loc[missing, "reason"] = "missing_value"
    return report[[
        "dataset", "metric", "value", "units", "observation_period",
        "source_release_date", "api_updated_at", "source", "basis", "rate_type",
        "methodology", "reason",
    ]]
