"""Access to the Treasury's High Quality Market corporate bond yield curve."""

from datetime import date

import pandas as pd

from ._http import get_json


def get_hqm_par(basis: str = "monthly_average") -> pd.DataFrame:
    """Fetch monthly HQM par yields for the selected reporting basis."""
    paths = {
        "monthly_average": "hqm/par",
        "end_of_month": "hqm/eom/par",
    }
    if basis not in paths:
        raise ValueError("basis must be 'monthly_average' or 'end_of_month'")

    url = f"https://api.quotelinks.com/v1/credit/{paths[basis]}"
    payload = get_json(url)
    frame = pd.DataFrame(payload["data"]).melt(
    id_vars="month", var_name="tenor", value_name="yield_pct"
    )
    frame["maturity_years"] = frame.pop("tenor").str.removesuffix("y").astype(int)
    for field in ("basis", "source", "units"):
        frame[field] = payload[field]
    frame["api_updated_at"] = pd.to_datetime(payload["updated"], utc=True)
    return frame


def get_hqm_spot(maturity: float, basis: str = "monthly_average") -> pd.DataFrame:
    """Fetch monthly HQM spot yields for one maturity in years."""
    if (
        isinstance(maturity, bool)
        or not isinstance(maturity, (int, float))
        or not 0.5 <= maturity <= 100
        or (maturity * 2) % 1 != 0
    ):
        raise ValueError("maturity must be between 0.5 and 100 years in half-year steps")

    paths = {"monthly_average": "hqm/spot", "end_of_month": "hqm/eom/spot"}
    if basis not in paths:
        raise ValueError("basis must be 'monthly_average' or 'end_of_month'")

    url = f"https://api.quotelinks.com/v1/credit/{paths[basis]}/{maturity:g}"
    payload = get_json(url)
    frame = pd.DataFrame(payload["data"]).rename(columns={"rate": "yield_pct"})
    frame["maturity_years"] = payload["maturity"]
    for field in ("basis", "source", "units"):
        frame[field] = payload[field]
    frame["api_updated_at"] = pd.to_datetime(payload["updated"], utc=True)
    return frame


def get_hqm_curve(
    month: str = "latest", basis: str = "monthly_average"
) -> pd.DataFrame:
    """Return spot and par observations for one HQM curve month."""
    if month != "latest":
        date.fromisoformat(f"{month}-01")

    paths = {"monthly_average": "hqm/curve", "end_of_month": "hqm/eom/curve"}
    if basis not in paths:
        raise ValueError("basis must be 'monthly_average' or 'end_of_month'")

    url = f"https://api.quotelinks.com/v1/credit/{paths[basis]}/{month}"
    payload = get_json(url)
    curve = payload["data"]
    spot = pd.DataFrame(curve["spot"]).rename(
        columns={"maturity": "maturity_years", "rate": "yield_pct"}
    )
    par = pd.DataFrame([curve["par"]]).melt(
        var_name="tenor", value_name="yield_pct"
    )
    par["maturity_years"] = par.pop("tenor").str.removesuffix("y").astype(int)

    frame = pd.concat(
        [spot.assign(rate_type="spot"), par.assign(rate_type="par")],
        ignore_index=True,
    )
    frame["month"] = curve["month"]
    for field in ("basis", "source", "units"):
        frame[field] = payload[field]
    frame["api_updated_at"] = pd.to_datetime(payload["updated"], utc=True)
    return frame


def get_hqm_maturities() -> pd.DataFrame:
    """Return one row per supported maturity and rate type."""
    url = "https://api.quotelinks.com/v1/credit/hqm/maturities"
    payload = get_json(url)

    spot = pd.DataFrame({"maturity_years": payload["spot"], "rate_type": "spot"})
    par_years = [float(tenor.removesuffix("y")) for tenor in payload["par"]]
    par = pd.DataFrame({"maturity_years": par_years, "rate_type": "par"})
    frame = pd.concat([spot, par], ignore_index=True)
    frame["units"] = payload["units"]
    frame["api_updated_at"] = pd.to_datetime(payload["updated"], utc=True)
    return frame
