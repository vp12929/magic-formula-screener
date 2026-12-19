"""
optimizer.py
------------
Defines BasketSizeOptimizer, OptimizationEntry, and OptimizationReport.

OOP Concepts:
- Composition & Delegation: `BasketSizeOptimizer` wraps a `BacktestEngine` and delegates
  individual simulations to it while managing the parameter sweep across basket sizes (`top_n`).
- Efficiency via Shared Market Data: Fetches historical prices, dividends, and company
  fundamentals once, then reuses them across every tested basket size.
- Uniform Strategy Lookup: Uses a mapping (`OBJECTIVE_EXTRACTORS`) to evaluate and rank
  simulation results by Sharpe ratio, CAGR, total return, or Alpha without repetitive branching.
"""

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional
import pandas as pd
from tabulate import tabulate

from magic_formula.backtest.engine import BacktestEngine, BacktestResult


OBJECTIVE_EXTRACTORS: Dict[str, Callable[[BacktestResult], float]] = {
    "sharpe": lambda res: res.metrics.sharpe_ratio,
    "cagr": lambda res: res.metrics.cagr,
    "return": lambda res: res.metrics.total_return_pct,
    "alpha": lambda res: res.metrics.alpha if res.metrics.alpha is not None else float("-inf"),
}


@dataclass(frozen=True)
class OptimizationEntry:
    """Single data point in a basket-size parameter sweep."""
    requested_top_n: int
    avg_held: float
    result: BacktestResult


@dataclass
class OptimizationReport:
    """Aggregated comparison report across all tested basket sizes."""
    objective: str
    entries: List[OptimizationEntry]
    best_entry: OptimizationEntry

    def print_summary(self) -> None:
        """Prints a side-by-side comparison table and the winning basket summary."""
        print("\n" + "=" * 105)
        print(f" BASKET SIZE OPTIMIZATION SWEEP (Objective: Maximize {self.objective.upper()})")
        print("=" * 105)

        rows = []
        for entry in self.entries:
            m = entry.result.metrics
            is_best = entry.requested_top_n == self.best_entry.requested_top_n
            alpha_str = f"{m.alpha * 100:+.2f}%" if m.alpha is not None else "N/A"

            rows.append([
                entry.requested_top_n,
                f"{entry.avg_held:.1f}",
                f"${m.ending_equity:,.2f}",
                f"{m.total_return_pct * 100:+.2f}%",
                f"{m.cagr * 100:+.2f}%",
                f"{m.annualized_volatility * 100:.2f}%",
                f"{m.sharpe_ratio:.2f}",
                f"{m.max_drawdown_pct * 100:.2f}%",
                alpha_str,
                "<-- BEST" if is_best else "",
            ])

        headers = [
            "Top N", "Avg Held", "Ending Equity", "Total Return",
            "CAGR", "Volatility", "Sharpe", "Max Drawdown", "Alpha", "Winner"
        ]
        print("\n" + tabulate(rows, headers=headers, tablefmt="grid"))

        if self.best_entry.avg_held < self.best_entry.requested_top_n:
            print(
                f"\nNote: Best basket requested {self.best_entry.requested_top_n} stocks, "
                f"but only {self.best_entry.avg_held:.1f} qualified on average after filters. "
                f"Increase --limit for larger universes."
            )

        print(f"\nWinning Basket Size: Top {self.best_entry.requested_top_n} Stocks (by {self.objective.upper()})")
        self.best_entry.result.print_summary()


class BasketSizeOptimizer:
    """
    Sweeps a range of portfolio basket sizes (e.g. 10 to 50 step 10) to compare
    risk-adjusted performance and diversification effects.
    """

    def __init__(self, engine: BacktestEngine, objective: str = "sharpe"):
        obj_key = objective.lower().strip()
        if obj_key not in OBJECTIVE_EXTRACTORS:
            valid = ", ".join(OBJECTIVE_EXTRACTORS.keys())
            raise ValueError(f"Unsupported optimization objective '{objective}'. Choose from: {valid}")

        self.engine = engine
        self.objective = obj_key
        self._score_fn = OBJECTIVE_EXTRACTORS[obj_key]

    @staticmethod
    def build_top_n_grid(start: int, end: int, step: int) -> List[int]:
        """Builds and validates the sequence of basket sizes to test."""
        if start <= 0:
            raise ValueError(f"Start basket size must be positive, got {start}")
        if step <= 0:
            raise ValueError(f"Step size must be positive, got {step}")
        if end < start:
            raise ValueError(f"End basket size ({end}) must be >= start ({start})")
        return list(range(start, end + 1, step))

    def optimize(
        self,
        tickers: List[str],
        start_top: int = 10,
        end_top: int = 50,
        step: int = 10,
        start_date: str = "2023-01-01",
        end_date: str = "2025-01-01",
        rebalance_months: int = 12,
        benchmark_ticker: str = "SPY",
        drip: bool = False,
        price_history_df: Optional[pd.DataFrame] = None,
        dividend_history_df: Optional[pd.DataFrame] = None,
    ) -> OptimizationReport:
        """
        Runs backtests for each basket size in [start_top .. end_top] by `step`,
        reusing a single market data download across all runs.
        """
        top_n_values = self.build_top_n_grid(start_top, end_top, step)

        # Pre-load price & dividend data once to avoid repeated network calls
        if price_history_df is None:
            price_history_df, dividend_history_df = self.engine.fetch_market_data(
                tickers=tickers,
                benchmark=benchmark_ticker,
                start_date=start_date,
                end_date=end_date,
            )

        # Pre-warm data provider cache once across the candidate universe
        self.engine.screener.data_provider.fetch_universe(tickers)

        entries: List[OptimizationEntry] = []
        for top_n in top_n_values:
            result = self.engine.run(
                tickers=tickers,
                start_date=start_date,
                end_date=end_date,
                top_n=top_n,
                rebalance_months=rebalance_months,
                benchmark_ticker=benchmark_ticker,
                price_history_df=price_history_df,
                dividend_history_df=dividend_history_df,
                drip=drip,
            )

            period_counts = [len(stocks) for stocks in result.holdings_by_period.values()]
            avg_held = (sum(period_counts) / len(period_counts)) if period_counts else 0.0

            entries.append(
                OptimizationEntry(
                    requested_top_n=top_n,
                    avg_held=avg_held,
                    result=result,
                )
            )

        best_entry = max(entries, key=lambda e: self._score_fn(e.result))
        return OptimizationReport(
            objective=self.objective,
            entries=entries,
            best_entry=best_entry,
        )
