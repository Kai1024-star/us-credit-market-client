from unittest.mock import Mock

import pandas as pd

from us_credit_market_client.cmdi import get_cmdi


def test_latest_keeps_observation_date_and_api_update_separate(monkeypatch, tmp_path):
    monkeypatch.delenv("QUOTELINKS_API_KEY", raising=False)
    monkeypatch.setenv("QUOTELINKS_CACHE_DIR", str(tmp_path))
    response = Mock()
    response.json.return_value = {
        "data": {"date": "2025-01-10", "market": 0.32},
        "updated": "2025-01-29T15:00:00Z",
        "source": "Synthetic source",
    }
    monkeypatch.setattr("us_credit_market_client._http._session.get", Mock(return_value=response))

    frame = get_cmdi(latest=True)

    assert frame["observation_date"].tolist() == ["2025-01-10"]
    assert frame["api_updated_at"].tolist() == [pd.Timestamp("2025-01-29T15:00:00Z")]
