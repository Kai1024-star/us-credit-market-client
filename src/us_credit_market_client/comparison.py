"""Align requested Treasury and Quotelinks HQM observations."""

from collections.abc import Iterable
from decimal import Decimal
from math import isfinite
from pathlib import Path

import pandas as pd

from .hqm import get_hqm_maturities, get_hqm_par, get_hqm_spot
from .treasury import download_hqm_reference_workbooks, read_hqm_workbooks


HQM_KEYS = ("month", "maturity_years", "rate_type", "basis")


def build_hqm_requests(
    months: Iterable[str],
    maturities: Iterable[float],
    rate_types: Iterable[str] = ("spot", "par"),
    bases: Iterable[str] = ("monthly_average", "end_of_month"),
) -> pd.DataFrame:
    """Return one row per distinct requested month, maturity, rate type and basis."""
    selections = (months, map(float, maturities), rate_types, bases)
    levels = [tuple(dict.fromkeys(choices)) for choices in selections]
    return pd.MultiIndex.from_product(levels, names=HQM_KEYS).to_frame(index=False)


def align_hqm_rates(
    positions: pd.DataFrame, api_rates: pd.DataFrame, treasury_rates: pd.DataFrame
) -> pd.DataFrame:
    """Join both yields to the requested positions, preserving unmatched rows."""
    keys = list(HQM_KEYS)
    aligned = positions[keys].astype({"maturity_years": float})
    for source, rates in (("api", api_rates), ("treasury", treasury_rates)):
        values = rates[[*keys, "yield_pct"]].astype({"maturity_years": float})
        values = values.rename(columns={"yield_pct": f"{source}_yield_pct"})
        aligned = aligned.merge(values, on=keys, how="left", validate="one_to_one")
    return aligned


def add_hqm_differences(aligned: pd.DataFrame) -> pd.DataFrame:
    """Add the Quotelinks minus Treasury yield difference in basis points."""
    differences = []
    for api_yield, treasury_yield in zip(aligned["api_yield_pct"], aligned["treasury_yield_pct"]):
        if pd.isna(api_yield) or pd.isna(treasury_yield):
            differences.append(float("nan"))
        else:
            difference_pct = Decimal(str(api_yield)) - Decimal(str(treasury_yield))
            differences.append(float(difference_pct * 100))
    return aligned.assign(difference_bp=differences)


def mark_hqm_matches(compared: pd.DataFrame, tolerance_bp: float = 0.5) -> pd.DataFrame:
    """Classify rate differences and identify missing source yields."""
    if not isfinite(tolerance_bp) or tolerance_bp < 0:
        raise ValueError("tolerance_bp must be finite and nonnegative")

    differences = compared["difference_bp"]
    status = pd.Series(pd.NA, index=compared.index, dtype="string")
    status.loc[differences.notna()] = "outside_tolerance"
    status.loc[differences.abs().le(tolerance_bp)] = "match"

    api_missing = compared["api_yield_pct"].isna()
    treasury_missing = compared["treasury_yield_pct"].isna()
    status.loc[api_missing & ~treasury_missing] = "missing_api"
    status.loc[~api_missing & treasury_missing] = "missing_treasury"
    status.loc[api_missing & treasury_missing] = "missing_both"
    return compared.assign(status=status)


def compare_hqm_rates(
    positions: pd.DataFrame,
    api_rates: pd.DataFrame,
    treasury_rates: pd.DataFrame,
    *,
    tolerance_bp: float = 0.5,
) -> pd.DataFrame:
    """Return both yields, their bp difference and status for each requested position."""
    aligned = align_hqm_rates(positions, api_rates, treasury_rates)
    compared = add_hqm_differences(aligned)
    return mark_hqm_matches(compared, tolerance_bp=tolerance_bp)


def _collect_hqm_api_rates(positions: pd.DataFrame) -> pd.DataFrame:
    frames = []
    for basis, requested in positions.groupby("basis", sort=False):
        if requested["rate_type"].eq("par").any():
            frames.append(get_hqm_par(basis=basis).assign(rate_type="par"))
        spot = requested.loc[requested["rate_type"].eq("spot"), "maturity_years"]
        for maturity in spot.unique():
            frames.append(get_hqm_spot(maturity, basis=basis).assign(rate_type="spot"))
    if not frames:
        return pd.DataFrame(columns=[*HQM_KEYS, "yield_pct"])
    return pd.concat(frames, ignore_index=True)


def compare_reference_hqm(
    months: Iterable[str],
    maturities: Iterable[float],
    *,
    rate_types: Iterable[str] = ("spot", "par"),
    bases: Iterable[str] = ("monthly_average", "end_of_month"),
    tolerance_bp: float = 0.5,
    download_directory: str | Path = ".treasury-downloads",
) -> pd.DataFrame:
    """Fetch both sources and compare the requested HQM positions.

    The reference download covers 2024–2028 for spot rates and the full
    published history for par yields.
    """
    positions = build_hqm_requests(months, maturities, rate_types, bases)
    empty = pd.DataFrame(columns=[*HQM_KEYS, "yield_pct"])
    if positions.empty:
        return compare_hqm_rates(positions, empty, empty, tolerance_bp=tolerance_bp)
    if not positions["basis"].isin(("monthly_average", "end_of_month")).all():
        raise ValueError("bases must contain 'monthly_average' or 'end_of_month'")

    maturity_keys = ["rate_type", "maturity_years"]
    available = pd.MultiIndex.from_frame(get_hqm_maturities()[maturity_keys])
    supported = pd.MultiIndex.from_frame(positions[maturity_keys]).isin(available)
    api_rates = _collect_hqm_api_rates(positions.loc[supported])
    treasury_rates = empty
    if supported.any():
        treasury_rates = read_hqm_workbooks(download_hqm_reference_workbooks(download_directory))

    result = compare_hqm_rates(positions, api_rates, treasury_rates, tolerance_bp=tolerance_bp)
    result.loc[~supported, "status"] = "unsupported"
    return result
