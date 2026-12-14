U.S. Credit Market Data Client
==============================

Install the package from the directory containing ``pyproject.toml`` with
``python -m pip install .`` using Python 3.13 or newer.

The client reads Corporate Bond Market Distress Index (CMDI), Treasury High
Quality Market (HQM) yields, and credit default swap (CDS) data from
`Quotelinks <https://www.quotelinks.com/api/credit-market-data/>`_. Its public
endpoints work without a key. Set ``QUOTELINKS_API_KEY`` if you have a key.

.. code-block:: python

   from us_credit_market_client import get_cmdi

   latest = get_cmdi(latest=True)
   print(latest[["observation_date", "api_updated_at", "market"]])

API reference
-------------

.. automodule:: us_credit_market_client
   :members:
   :imported-members:

Treasury HQM comparison
-----------------------

.. autofunction:: us_credit_market_client.treasury.download_hqm_reference_workbooks

.. autofunction:: us_credit_market_client.treasury.read_hqm_workbooks

.. automodule:: us_credit_market_client.comparison
   :members:

Weekly credit market report
---------------------------

.. autofunction:: us_credit_market_client.weekly.build_weekly_report

Data quality report
-------------------

.. autofunction:: us_credit_market_client.quality.build_quality_report
