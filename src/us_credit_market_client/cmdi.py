"""Access to the Corporate Bond Market Distress Index."""

import pandas as pd

from ._http import get_json


def get_cmdi(latest: bool = False) -> pd.DataFrame:
    """Return the CMDI history or the latest weekly observation."""
    path = "cmdi/latest" if latest else "cmdi"
    url = f"https://api.quotelinks.com/v1/credit/{path}"
    payload = get_json(url)
    rows = [payload["data"]] if latest else payload["data"]
    frame = pd.json_normalize(rows, sep="_")
    frame = frame.rename(columns={"date": "observation_date"})
    frame["api_updated_at"] = pd.to_datetime(payload["updated"], utc=True)
    frame["source"] = payload["source"]
    return frame
