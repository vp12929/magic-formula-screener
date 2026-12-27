"""
Unit tests for Data Providers.
"""

import pandas as pd
import pytest
from magic_formula.providers.mock import MockDataProvider
from magic_formula.providers.base import BaseDataProvider
from magic_formula.providers.yahoo import YahooFinanceProvider


def test_mock_data_provider():
    provider = MockDataProvider()
    assert isinstance(provider, BaseDataProvider)

    # Test fetching valid ticker
    aapl = provider.fetch_company("AAPL")
    assert aapl is not None
    assert aapl.ticker == "AAPL"
    assert aapl.sector == "Technology"
    assert aapl.financials is not None
    assert aapl.financials.ebit > 0
    assert aapl.financials.free_cash_flow is not None
    assert aapl.financials.momentum_12m is not None

    # Test fetching invalid ticker
    invalid = provider.fetch_company("NONEXISTENT_XYZ")
    assert invalid is None

    # Test fetch_universe
    universe = provider.fetch_universe(["AAPL", "GOOGL", "INVALID_TICKER"])
    assert len(universe) == 2
    tickers = [c.ticker for c in universe]
    assert "AAPL" in tickers
    assert "GOOGL" in tickers


def test_yahoo_provider_ttm_and_dividend_normalization(monkeypatch):
    class FakeTicker:
        def __init__(self, symbol):
            self.info = {
                "shortName": "Test Co",
                "sector": "Technology",
                "industry": "Software",
                "marketCap": 1_000_000_000.0,
                "enterpriseValue": 1_100_000_000.0,
                "trailingAnnualDividendYield": 0.025,
                "52WeekChange": 0.31,
            }
            self.fast_info = {"market_cap": 1_000_000_000.0}
            cols = ["2026-09-30", "2026-06-30", "2026-03-31", "2025-12-31"]
            self.quarterly_financials = pd.DataFrame(
                {
                    "EBIT": [30.0, 25.0, 25.0, 20.0],          # TTM sum = 100
                    "Net Income": [20.0, 20.0, 15.0, 15.0],    # TTM sum = 70
                    "EBITDA": [35.0, 30.0, 30.0, 25.0],        # TTM sum = 120
                },
                index=cols,
            ).T
            self.financials = pd.DataFrame()
            self.quarterly_cashflow = pd.DataFrame(
                {"Free Cash Flow": [25.0, 25.0, 20.0, 20.0]},  # TTM sum = 90
                index=cols,
            ).T
            self.cashflow = pd.DataFrame()
            self.quarterly_balance_sheet = pd.DataFrame(
                {
                    "Current Assets": [400.0, 350.0],
                    "Current Liabilities": [150.0, 140.0],
                    "Current Debt": [30.0, 25.0],
                    "Net PPE": [200.0, 190.0],
                    "Total Assets": [800.0, 750.0],
                    "Total Debt": [200.0, 180.0],
                    "Stockholders Equity": [500.0, 480.0],
                    "Cash And Cash Equivalents": [100.0, 90.0],
                },
                index=["2026-09-30", "2026-06-30"],
            ).T
            self.balance_sheet = pd.DataFrame()

    import magic_formula.providers.yahoo as yahoo_mod
    monkeypatch.setattr(yahoo_mod.yf, "Ticker", FakeTicker)

    provider = YahooFinanceProvider(cache_data=False)
    comp = provider.fetch_company("TEST")
    assert comp is not None
    assert comp.financials.ebit == 100.0
    assert comp.financials.free_cash_flow == 90.0
    assert comp.financials.short_term_debt == 30.0
    assert comp.financials.dividend_yield == 0.025
    assert comp.financials.momentum_12m == 0.31
    # Operational NWC = (400 - 100) - (150 - 30) = 300 - 120 = 180
    assert comp.financials.net_working_capital == 180.0
    # Capital Employed = 180 + 200 = 380
    assert comp.financials.capital_employed == 380.0
