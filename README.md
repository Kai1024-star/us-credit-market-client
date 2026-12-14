# U.S. Credit Market Data Client

A Python client for the [Quotelinks Credit Market Data API](https://www.quotelinks.com/api/credit-market-data/).

See the [API documentation](https://us-credit-market-client.readthedocs.io/en/latest/) for
the data-access, comparison, and reporting functions.

## Installation

Use Python 3.13 or newer. From the directory containing `pyproject.toml`, install
the package into your Python environment.

```sh
python -m pip install .
```

The release is also available on [TestPyPI](https://test.pypi.org/project/us-credit-market-client/).

## API access

Public endpoints work without an API key. If you have a Quotelinks key, set
`QUOTELINKS_API_KEY` in your environment before running the client. The client
uses the same per-process limit of two requests per second in either mode.

Successful anonymous responses are cached for one hour in `.quotelinks-cache/`
by default. Set `QUOTELINKS_CACHE_DIR` to choose a different local directory.

## Treasury HQM comparison

```python
import pandas as pd
from us_credit_market_client.comparison import compare_reference_hqm

months = pd.period_range("2024-01", "2025-12", freq="M").astype(str)
comparison = compare_reference_hqm(months, [2, 10, 30])
```

The reference run compares 288 positions. Its Treasury downloads cover
2024–2028 for spot rates and the full published history for par yields.

## Weekly report

```python
from us_credit_market_client import get_cds_history, get_cmdi, get_hqm_par
from us_credit_market_client.weekly import build_weekly_report

hqm_rates = get_hqm_par().assign(rate_type="par")
report = build_weekly_report(get_cmdi(), hqm_rates, get_cds_history())
```

The table carries each metric's own observation period, available source
release date, API update timestamp, and source. Keep downloaded data and live
report rows local.

## Data quality report

```python
from us_credit_market_client import get_cds_history, get_cmdi, get_hqm_par
from us_credit_market_client.quality import build_quality_report

hqm_rates = get_hqm_par().assign(rate_type="par")
issues = build_quality_report(get_cmdi(), hqm_rates, get_cds_history())
```

Each issue gives the dataset, observation period, field, and reason. CDS
methodology changes mark a break in comparability.

## Jupyter demo

Open the [Jupyter notebook](examples/credit_market_demo.ipynb) in a Python 3.13
kernel with this package installed. Its synthetic data demonstrates the quality
and weekly reports without a network connection. Set `RUN_LIVE = True` to try
all nine data-access functions and compare HQM yields with the Treasury
workbooks. Clear live output cells before saving the notebook to the repository.

## Local development

Use Python 3.13 and run these commands from the project directory.

```sh
uv sync --locked
uv run --locked pytest -q
uv run --locked sphinx-build -W -b html docs docs/_build/html
```

The generated API reference is at `docs/_build/html/index.html`.

## License

The client code and documentation are available under the [MIT License](LICENSE).
