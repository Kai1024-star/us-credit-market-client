"""List the datasets available through the credit market API."""

import pandas as pd

from ._http import get_json


def get_datasets() -> pd.DataFrame:
    """Return one row of catalog metadata for each dataset."""
    url = "https://api.quotelinks.com/v1/credit/"
    payload = get_json(url)
    return pd.DataFrame(payload["datasets"])
