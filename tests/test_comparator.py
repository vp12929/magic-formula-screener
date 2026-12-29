"""
Unit tests for StrategyBacktestComparator.
"""

import pytest
from magic_formula.providers.mock import MockDataProvider
from magic_formula.filters.chain import FilterChain
from magic_formula.backtest.engine import BacktestEngine
from magic_formula.backtest.comparator import StrategyBacktestComparator, StrategyComparisonReport


def test_strategy_comparator_invalid_objective():
    provider = MockDataProvider()
    with pytest.raises(ValueError, match="Unsupported optimization objective"):
        StrategyBacktestComparator(data_provider=provider, objective="bad_metric")


def test_strategy_comparator_runs_all_four_strategies_and_reuses_market_data(monkeypatch):
    provider = MockDataProvider()
    fetch_calls = 0
    original_fetch = BacktestEngine.fetch_market_data

    def counted_fetch(self, *args, **kwargs):
        nonlocal fetch_calls
        fetch_calls += 1
        return original_fetch(self, *args, **kwargs)

    monkeypatch.setattr(BacktestEngine, "fetch_market_data", counted_fetch)

    comparator = StrategyBacktestComparator(
        data_provider=provider,
        filter_chain=FilterChain.default_magic_formula_chain(),
        initial_capital=100_000.0,
        fee_per_trade=5.0,
        objective="sharpe",
    )

    report = comparator.compare(
        tickers=provider.get_all_tickers(),
        start_date="2023-01-01",
        end_date="2024-06-01",
        top_n=5,
        rebalance_months=12,
        drip=True,
    )

    assert isinstance(report, StrategyComparisonReport)
    assert fetch_calls == 1  # Market data downloaded only once across all 4 strategies
    assert [e.key for e in report.entries] == ["strict", "proxy", "fcf", "momentum"]

    expected_best = max(report.entries, key=lambda e: e.result.metrics.sharpe_ratio)
    assert report.best_entry.key == expected_best.key
    report.print_summary()


def test_strategy_comparator_objectives_cagr_and_return():
    provider = MockDataProvider()
    for obj, attr in [("cagr", "cagr"), ("return", "total_return_pct")]:
        comp = StrategyBacktestComparator(data_provider=provider, objective=obj)
        report = comp.compare(
            tickers=provider.get_all_tickers(),
            start_date="2023-01-01",
            end_date="2024-01-01",
            top_n=5,
        )
        expected_best = max(report.entries, key=lambda e: getattr(e.result.metrics, attr))
        assert report.best_entry.key == expected_best.key
