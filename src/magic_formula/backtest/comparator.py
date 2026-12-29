"""
comparator.py
-------------
Defines StrategyBacktestComparator, StrategyComparisonEntry, and StrategyComparisonReport.

OOP Concepts:
- Polymorphism Across Strategies: Evaluates all `BaseRankingStrategy` implementations
  (`Strict`, `Proxy`, `FCF`, `Momentum`) identically through the same `MagicFormulaScreener`
  and `BacktestEngine` pipeline.
- Shared Market Data Optimization: Downloads historical prices, dividends, and company
  fundamentals once, then runs each strategy on identical data for an apples-to-apples comparison.
"""

from dataclasses import dataclass
from typing import List, Optional, Tuple
import pandas as pd
from tabulate import tabulate

from magic_formula.filters.chain import FilterChain
from magic_formula.providers.base import BaseDataProvider
from magic_formula.screener import MagicFormulaScreener
from magic_formula.strategies.base import BaseRankingStrategy
from magic_formula.strategies.strict import StrictMagicFormulaStrategy
from magic_formula.strategies.proxy import ProxyRankingStrategy
from magic_formula.strategies.fcf import FreeCashFlowMagicFormulaStrategy
from magic_formula.strategies.momentum import MomentumMagicFormulaStrategy
from magic_formula.backtest.engine import BacktestEngine, BacktestResult
from magic_formula.backtest.optimizer import OBJECTIVE_EXTRACTORS


DEFAULT_STRATEGIES: List[Tuple[str, BaseRankingStrategy]] = [
    ("strict", StrictMagicFormulaStrategy()),
    ("proxy", ProxyRankingStrategy()),
    ("fcf", FreeCashFlowMagicFormulaStrategy()),
    ("momentum", MomentumMagicFormulaStrategy()),
]


@dataclass(frozen=True)
class StrategyComparisonEntry:
    """Backtest outcome for one ranking strategy."""
    key: str
    strategy_name: str
    result: BacktestResult


@dataclass
class StrategyComparisonReport:
    """Aggregated backtest comparison across multiple ranking strategies."""
    objective: str
    entries: List[StrategyComparisonEntry]
    best_entry: StrategyComparisonEntry

    def print_summary(self) -> None:
        """Prints a side-by-side backtest comparison table and the winning strategy report."""
        print("\n" + "=" * 112)
        print(f" STRATEGY BACKTEST COMPARISON (Objective: Maximize {self.objective.upper()})")
        print("=" * 112)

        rows = []
        for entry in self.entries:
            m = entry.result.metrics
            is_best = entry.key == self.best_entry.key
            alpha_str = f"{m.alpha * 100:+.2f}%" if m.alpha is not None else "N/A"

            rows.append([
                entry.key.upper(),
                entry.strategy_name[:34],
                f"${m.ending_equity:,.2f}",
                f"{m.total_return_pct * 100:+.2f}%",
                f"{m.cagr * 100:+.2f}%",
                f"{m.annualized_volatility * 100:.2f}%",
                f"{m.sharpe_ratio:.2f}",
                f"{m.max_drawdown_pct * 100:.2f}%",
                f"${m.dividends_collected:,.2f}",
                alpha_str,
                "<-- BEST" if is_best else "",
            ])

        headers = [
            "Key", "Strategy", "Ending Equity", "Total Return", "CAGR",
            "Volatility", "Sharpe", "Max Drawdown", "Dividends", "Alpha", "Winner"
        ]
        print("\n" + tabulate(rows, headers=headers, tablefmt="grid"))

        print(
            f"\nWinning Strategy: [{self.best_entry.strategy_name}] "
            f"(by {self.objective.upper()})"
        )
        self.best_entry.result.print_summary()


class StrategyBacktestComparator:
    """
    Runs historical backtests across multiple ranking strategies on the exact
    same universe, prices, dividends, and filters to identify the strongest performer.
    """

    def __init__(
        self,
        data_provider: BaseDataProvider,
        filter_chain: Optional[FilterChain] = None,
        strategies: Optional[List[Tuple[str, BaseRankingStrategy]]] = None,
        initial_capital: float = 100_000.0,
        risk_free_rate: float = 0.03,
        fee_per_trade: float = 5.0,
        objective: str = "sharpe",
    ):
        obj_key = objective.lower().strip()
        if obj_key not in OBJECTIVE_EXTRACTORS:
            valid = ", ".join(OBJECTIVE_EXTRACTORS.keys())
            raise ValueError(f"Unsupported optimization objective '{objective}'. Choose from: {valid}")

        self.data_provider = data_provider
        self.filter_chain = filter_chain or FilterChain.default_magic_formula_chain()
        self.strategies = strategies if strategies is not None else list(DEFAULT_STRATEGIES)
        if not self.strategies:
            raise ValueError("At least one strategy must be provided for comparison.")

        self.initial_capital = float(initial_capital)
        self.risk_free_rate = float(risk_free_rate)
        self.fee_per_trade = float(fee_per_trade)
        self.objective = obj_key
        self._score_fn = OBJECTIVE_EXTRACTORS[obj_key]

    def compare(
        self,
        tickers: List[str],
        start_date: str = "2023-01-01",
        end_date: str = "2025-01-01",
        top_n: int = 40,
        rebalance_months: int = 12,
        benchmark_ticker: str = "SPY",
        drip: bool = False,
        price_history_df: Optional[pd.DataFrame] = None,
        dividend_history_df: Optional[pd.DataFrame] = None,
    ) -> StrategyComparisonReport:
        """
        Executes a backtest for every configured strategy using shared market data
        and returns a `StrategyComparisonReport`.
        """
        # 1. Pre-load prices & dividends once
        if price_history_df is None:
            probe_screener = MagicFormulaScreener(
                data_provider=self.data_provider,
                ranking_strategy=self.strategies[0][1],
                filter_chain=self.filter_chain,
            )
            probe_engine = BacktestEngine(
                screener=probe_screener,
                initial_capital=self.initial_capital,
                risk_free_rate=self.risk_free_rate,
                fee_per_trade=self.fee_per_trade,
            )
            price_history_df, dividend_history_df = probe_engine.fetch_market_data(
                tickers=tickers,
                benchmark=benchmark_ticker,
                start_date=start_date,
                end_date=end_date,
            )

        # 2. Pre-warm company fundamentals cache once
        self.data_provider.fetch_universe(tickers)

        # 3. Backtest each strategy identically
        entries: List[StrategyComparisonEntry] = []
        for key, strategy in self.strategies:
            screener = MagicFormulaScreener(
                data_provider=self.data_provider,
                ranking_strategy=strategy,
                filter_chain=self.filter_chain,
            )
            engine = BacktestEngine(
                screener=screener,
                initial_capital=self.initial_capital,
                risk_free_rate=self.risk_free_rate,
                fee_per_trade=self.fee_per_trade,
            )
            result = engine.run(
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
            entries.append(
                StrategyComparisonEntry(
                    key=key,
                    strategy_name=strategy.name,
                    result=result,
                )
            )

        best_entry = max(entries, key=lambda e: self._score_fn(e.result))
        return StrategyComparisonReport(
            objective=self.objective,
            entries=entries,
            best_entry=best_entry,
        )
