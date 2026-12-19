"""
Unit tests for BasketSizeOptimizer.
"""

import pytest
from magic_formula.providers.mock import MockDataProvider
from magic_formula.screener import MagicFormulaScreener
from magic_formula.backtest.engine import BacktestEngine
from magic_formula.backtest.optimizer import BasketSizeOptimizer, OptimizationReport


def test_build_top_n_grid():
    assert BasketSizeOptimizer.build_top_n_grid(10, 50, 10) == [10, 20, 30, 40, 50]
    assert BasketSizeOptimizer.build_top_n_grid(5, 5, 1) == [5]

    with pytest.raises(ValueError, match="positive"):
        BasketSizeOptimizer.build_top_n_grid(0, 50, 10)

    with pytest.raises(ValueError, match="positive"):
        BasketSizeOptimizer.build_top_n_grid(10, 50, 0)

    with pytest.raises(ValueError, match=">="):
        BasketSizeOptimizer.build_top_n_grid(30, 10, 10)


def test_optimizer_invalid_objective():
    provider = MockDataProvider()
    screener = MagicFormulaScreener(data_provider=provider)
    engine = BacktestEngine(screener=screener)

    with pytest.raises(ValueError, match="Unsupported optimization objective"):
        BasketSizeOptimizer(engine=engine, objective="unknown_metric")


def test_optimizer_sweep_reuses_market_data(monkeypatch):
    provider = MockDataProvider()
    screener = MagicFormulaScreener(data_provider=provider)
    engine = BacktestEngine(screener=screener, initial_capital=100_000.0, fee_per_trade=5.0)

    fetch_calls = 0
    original_fetch = engine.fetch_market_data

    def counted_fetch(*args, **kwargs):
        nonlocal fetch_calls
        fetch_calls += 1
        return original_fetch(*args, **kwargs)

    monkeypatch.setattr(engine, "fetch_market_data", counted_fetch)

    optimizer = BasketSizeOptimizer(engine=engine, objective="sharpe")
    report = optimizer.optimize(
        tickers=provider.get_all_tickers(),
        start_top=3,
        end_top=12,
        step=3,
        start_date="2023-01-01",
        end_date="2024-06-01",
        drip=True,
    )

    assert isinstance(report, OptimizationReport)
    assert fetch_calls == 1  # Market data downloaded only once across 4 runs
    assert [e.requested_top_n for e in report.entries] == [3, 6, 9, 12]
    assert all(e.avg_held == e.requested_top_n for e in report.entries)

    expected_best = max(report.entries, key=lambda e: e.result.metrics.sharpe_ratio)
    assert report.best_entry.requested_top_n == expected_best.requested_top_n
    report.print_summary()


def test_optimizer_objectives_cagr_and_return():
    provider = MockDataProvider()
    screener = MagicFormulaScreener(data_provider=provider)
    engine = BacktestEngine(screener=screener, initial_capital=100_000.0)

    for obj, attr in [("cagr", "cagr"), ("return", "total_return_pct")]:
        opt = BasketSizeOptimizer(engine=engine, objective=obj)
        report = opt.optimize(
            tickers=provider.get_all_tickers(),
            start_top=4,
            end_top=10,
            step=3,
            start_date="2023-01-01",
            end_date="2024-01-01",
        )
        expected_best = max(report.entries, key=lambda e: getattr(e.result.metrics, attr))
        assert report.best_entry.requested_top_n == expected_best.requested_top_n
