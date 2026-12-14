"""Read the original U.S. Treasury HQM workbooks for reconciliation."""

from collections.abc import Mapping
from pathlib import Path

import pandas as pd
import requests

from ._storage import write_bytes_atomically


_REFERENCE_WORKBOOK_FILENAMES = {
    ("spot", "monthly_average"): "hqm_24_28.xls",
    ("spot", "end_of_month"): "hqmeom_24_28.xls",
    ("par", "monthly_average"): "hqm_qh_pars.xls",
    ("par", "end_of_month"): "hqmeom_qh_pars.xls",
}


def download_hqm_reference_workbooks(
    directory: str | Path = ".treasury-downloads",
) -> dict[tuple[str, str], Path]:
    """Download the Treasury's 2024–2028 spot files and full-history par files."""
    destination = Path(directory)
    workbooks = {}
    for key, filename in _REFERENCE_WORKBOOK_FILENAMES.items():
        url = f"https://home.treasury.gov/system/files/226/{filename}"
        response = requests.get(url, timeout=20)
        response.raise_for_status()
        path = destination / filename
        write_bytes_atomically(path, response.content)
        workbooks[key] = path
    return workbooks


def read_hqm_sheet(path: str | Path) -> pd.DataFrame:
    """Read an original HQM XLS worksheet with its source header rows intact."""
    return pd.read_excel(path, sheet_name=0, header=None, engine="calamine", dtype=object)


def read_hqm_par_workbook(path: str | Path, basis: str = "monthly_average") -> pd.DataFrame:
    """Return Treasury par yields in percent, one row per month and maturity."""
    titles = {
        "monthly_average": "Monthly Average Par Yields, Percent",
        "end_of_month": "End of Month Par Yields, Percent",
    }
    if basis not in titles:
        raise ValueError("basis must be 'monthly_average' or 'end_of_month'")

    sheet = read_hqm_sheet(path)
    if sheet.iat[1, 0] != titles[basis]:
        raise ValueError(f"Expected a Treasury par workbook titled {titles[basis]!r}")

    columns = [0, 2, 3, 4, 5]
    if sheet.iloc[4, columns[1:]].tolist() != ["2 Years", "5 Years", "10 Years", "30 Years"]:
        raise ValueError("Treasury par workbook has unexpected maturity headers")

    frame = sheet.iloc[6:, columns].copy()
    frame.columns = ["month", "2y", "5y", "10y", "30y"]
    frame["month"] = pd.to_datetime(frame["month"], format="%b %Y").dt.strftime("%Y-%m")
    frame = frame.melt(id_vars="month", var_name="tenor", value_name="yield_pct")
    frame["maturity_years"] = frame.pop("tenor").str.removesuffix("y").astype(int)
    frame["yield_pct"] = pd.to_numeric(frame["yield_pct"])
    frame["rate_type"] = "par"
    frame["basis"] = basis
    return frame[["month", "maturity_years", "rate_type", "basis", "yield_pct"]]


def read_hqm_spot_workbook(path: str | Path, basis: str = "monthly_average") -> pd.DataFrame:
    """Return Treasury spot yields in percent, one row per month and maturity."""
    titles = {
        "monthly_average": "Monthly Average Spot Rates, Percent",
        "end_of_month": "End of Month Spot Rates, Percent",
    }
    if basis not in titles:
        raise ValueError("basis must be 'monthly_average' or 'end_of_month'")

    sheet = read_hqm_sheet(path)
    if sheet.iat[1, 0] != titles[basis]:
        raise ValueError(f"Expected a Treasury spot workbook titled {titles[basis]!r}")
    if sheet.iat[4, 0] != "Maturity":
        raise ValueError("Treasury spot workbook has an unexpected maturity header")

    years = sheet.iloc[3, 2:].ffill().astype(str)
    months = sheet.iloc[4, 2:]
    periods = pd.to_datetime(months + " " + years, format="%b %Y")
    if periods.isna().any() or periods.duplicated().any():
        raise ValueError("Treasury spot workbook has missing or duplicate month headers")

    frame = sheet.iloc[6:, [0, *months.index]].copy()
    frame.columns = ["maturity_years", *periods.dt.strftime("%Y-%m")]
    frame["maturity_years"] = pd.to_numeric(frame["maturity_years"])
    frame = frame.melt(id_vars="maturity_years", var_name="month", value_name="yield_pct")
    frame["yield_pct"] = pd.to_numeric(frame["yield_pct"])
    frame["rate_type"] = "spot"
    frame["basis"] = basis
    return frame[["month", "maturity_years", "rate_type", "basis", "yield_pct"]]


def read_hqm_workbooks(workbooks: Mapping[tuple[str, str], str | Path]) -> pd.DataFrame:
    """Read local HQM files keyed by (rate type, basis) into one table."""
    readers = {"spot": read_hqm_spot_workbook, "par": read_hqm_par_workbook}
    frames = []
    for (rate_type, basis), path in workbooks.items():
        if rate_type not in readers:
            raise ValueError(f"Unknown HQM rate type: {rate_type!r}")
        frames.append(readers[rate_type](path, basis))
    if not frames:
        return pd.DataFrame(columns=["month", "maturity_years", "rate_type", "basis", "yield_pct"])
    return pd.concat(frames, ignore_index=True)
