"""Access to credit default swap data from the CFTC Weekly Swaps Report."""

from datetime import date as calendar_date

import pandas as pd

from ._http import get_json


def get_cds_dates() -> pd.DataFrame:
    """Return published and unpublished CDS weeks with available release dates."""
    url = "https://api.quotelinks.com/v1/credit/cds/dates"
    payload = get_json(url)
    published = pd.DataFrame(payload["data"]).rename(
        columns={"as_of": "observation_date", "released": "source_release_date"}
    )
    published["is_published"] = True
    missing = pd.DataFrame(
        {"observation_date": payload["missing_weeks"], "is_published": False}
    )
    frame = pd.concat([published, missing], ignore_index=True)
    frame["source"] = payload["source"]
    frame["api_updated_at"] = pd.to_datetime(payload["updated"], utc=True)
    return frame.sort_values("observation_date", ignore_index=True)


def get_cds_history() -> pd.DataFrame:
    """Return weekly CDS headline figures and available source release dates."""
    url = "https://api.quotelinks.com/v1/credit/cds/history"
    payload = get_json(url)
    frame = pd.json_normalize(payload["data"], sep="_").rename(
        columns={"date": "observation_date"}
    )
    frame["source"] = payload["source"]
    frame["api_updated_at"] = pd.to_datetime(payload["updated"], utc=True)

    releases = get_cds_dates()[["observation_date", "source_release_date"]]
    frame = frame.merge(releases, on="observation_date", how="left", validate="one_to_one")
    frame.attrs["units"] = payload["units"]
    frame.attrs["notes"] = payload["notes"]
    return frame


def get_cds(date: str = "latest") -> dict[str, pd.DataFrame]:
    """Return one DataFrame per available table in a CDS snapshot."""
    url = "https://api.quotelinks.com/v1/credit/cds"
    if date != "latest":
        week = calendar_date.fromisoformat(date)
        if week.isoformat() != date or week.weekday() != 4:
            raise ValueError("date must be 'latest' or a Friday in YYYY-MM-DD format")
        url = f"{url}/{date}"

    payload = get_json(url)
    snapshot = payload["data"]
    metadata = {
        "observation_date": snapshot["as_of"],
        "source_release_date": snapshot["released"],
        "methodology": snapshot["methodology"],
        "layout": snapshot["layout"],
        "report_url": snapshot["report_url"],
        "source": payload["source"],
        "api_updated_at": pd.to_datetime(payload["updated"], utc=True),
    }

    frames = {}
    for measure in ("gross_notional", "net_notional", "ticket_volume", "dollar_volume"):
        if measure == "net_notional" and measure not in snapshot:
            continue
        section = snapshot[measure]
        for table_name, table in section.items():
            if table_name == "units":
                continue
            frame = pd.json_normalize(table["rows"], sep="_")
            frames[f"{measure}.{table_name}"] = frame.assign(
                table_id=table["table"], units=section["units"], **metadata
            )
    return frames
