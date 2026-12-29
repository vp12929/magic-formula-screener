"""
main.py
-------
CLI Entry Point for Magic Formula Stock Screener and Historical Backtester.

Usage Examples:
    # 1. Run instant offline demo with 25 mock companies (Strict Greenblatt):
    python main.py --provider mock

    # 2. Run side-by-side comparison of Strict vs Proxy formulas on mock data:
    python main.py --provider mock --compare

    # 3. Run instant offline historical backtest (2023 - 2025, annual rebalance):
    python main.py --provider mock --backtest

    # 4. Run live historical backtest on curated S&P companies against SPY benchmark:
    python main.py --provider yahoo --backtest --start-date 2023-01-01 --end-date 2024-12-31 --limit 30 --export-csv
"""

import os
import sys
import argparse
import csv
from pathlib import Path

# Add src/ to Python module search path
sys.path.insert(0, str(Path(__file__).parent / "src"))

from magic_formula.providers.mock import MockDataProvider
from magic_formula.providers.yahoo import YahooFinanceProvider
from magic_formula.providers.universes import UniverseLoader
from magic_formula.strategies.strict import StrictMagicFormulaStrategy
from magic_formula.strategies.proxy import ProxyRankingStrategy
from magic_formula.strategies.fcf import FreeCashFlowMagicFormulaStrategy
from magic_formula.strategies.momentum import MomentumMagicFormulaStrategy
from magic_formula.filters.chain import FilterChain
from magic_formula.screener import MagicFormulaScreener
from magic_formula.reporters.console import ConsoleReporter
from magic_formula.reporters.csv_reporter import CsvReporter
from magic_formula.backtest.engine import BacktestEngine, BacktestResult
from magic_formula.backtest.optimizer import BasketSizeOptimizer
from magic_formula.backtest.comparator import StrategyBacktestComparator


def _metrics_csv_row(result: BacktestResult) -> list:
    """Formats standard backtest performance columns for summary CSV exports."""
    m = result.metrics
    return [
        round(m.ending_equity, 2),
        round(m.total_return_pct * 100, 2),
        round(m.cagr * 100, 2),
        round(m.annualized_volatility * 100, 2),
        round(m.sharpe_ratio, 2),
        round(m.max_drawdown_pct * 100, 2),
        round(m.dividends_collected, 2),
        round(m.alpha * 100, 2) if m.alpha is not None else "N/A",
    ]


_SUMMARY_METRICS_HEADER = [
    "Ending_Equity", "Total_Return_Pct", "CAGR_Pct", "Volatility_Pct",
    "Sharpe_Ratio", "Max_Drawdown_Pct", "Dividends_Collected", "Alpha_Pct",
]


def _export_equity_curve_csv(result: BacktestResult, csv_path: Path = Path("backtest_equity_curve.csv")) -> None:
    """Exports daily strategy and benchmark equity curve to CSV."""
    with open(csv_path, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "Date", "Cash", "Holdings_Value", "Strategy_Total_Equity",
            "Strategy_Return_Pct", "Benchmark_Equity", "Benchmark_Return_Pct",
        ])
        for idx, snap in enumerate(result.portfolio.snapshots):
            bm_snap = result.benchmark_snapshots[idx] if idx < len(result.benchmark_snapshots) else None
            writer.writerow([
                snap.date,
                round(snap.cash, 2),
                round(snap.holdings_value, 2),
                round(snap.total_equity, 2),
                round(snap.cumulative_return_pct * 100, 2),
                round(bm_snap.total_equity, 2) if bm_snap else "N/A",
                round(bm_snap.cumulative_return_pct * 100, 2) if bm_snap else "N/A",
            ])
    print(f"Equity curve exported successfully to: {csv_path.resolve()}")


def main():
    parser = argparse.ArgumentParser(
        description="Magic Formula Stock Screener & Backtester (Joel Greenblatt) with OOP Architecture"
    )
    parser.add_argument(
        "--provider",
        choices=["mock", "yahoo"],
        default="mock",
        help="Data provider to use: 'mock' (offline instant demo) or 'yahoo' (live market data via yfinance). Default: mock",
    )
    parser.add_argument(
        "--universe",
        choices=["curated", "sp500"],
        default="curated",
        help="Stock universe: 'curated' (50 diversified liquid stocks) or 'sp500' (S&P 500 index). Default: curated",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=25,
        help="Maximum number of tickers to analyze from the universe. Default: 25",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=20,
        help="Number of top ranked companies to display / hold in portfolio. Default: 20",
    )
    parser.add_argument(
        "--strategy",
        choices=["strict", "proxy", "fcf", "momentum"],
        default="strict",
        help="Ranking strategy: 'strict' (EBIT/EV), 'proxy' (ROA & 1/PE), 'fcf' (FCF/EV), or 'momentum' (3-factor + 12M momentum). Default: strict",
    )
    parser.add_argument(
        "--compare",
        action="store_true",
        help="Run both Strict Greenblatt and Modern Proxy strategies side-by-side for comparison.",
    )
    parser.add_argument(
        "--min-mcap",
        type=str,
        default="50M",
        help="Minimum market cap filter (e.g. 50M, 300M, 2B). Default: 50M",
    )
    parser.add_argument(
        "--max-mcap",
        type=str,
        default=None,
        help="Maximum market cap filter (e.g. 2B, 10B). Useful to target small/mid-caps. Default: None",
    )
    parser.add_argument(
        "--cap-tier",
        choices=["all", "micro", "small", "mid", "large"],
        default=None,
        help="Market cap tier preset: micro ($50M-$300M), small ($300M-$2B), mid ($2B-$10B), large ($10B+). Overrides min/max-mcap.",
    )
    parser.add_argument(
        "--min-capital-employed",
        type=str,
        default="10M",
        help="Minimum Tangible Capital Employed (Net Working Capital + Net Fixed Assets) in USD (e.g. 10M, 25M). Default: 10M",
    )
    parser.add_argument(
        "--max-debt-to-ebit",
        type=float,
        default=None,
        help="Maximum Net Debt / EBIT leverage ratio (e.g. 4.0) to exclude debt-heavy value traps. Default: None",
    )
    parser.add_argument(
        "--export-csv",
        action="store_true",
        help="Export final results and comparison tables to CSV files.",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Bypass the 24h local Yahoo Finance disk cache and re-fetch fresh data.",
    )

    # Backtesting specific arguments
    parser.add_argument(
        "--backtest",
        action="store_true",
        help="Execute historical portfolio backtest simulation instead of static screener.",
    )
    parser.add_argument(
        "--start-date",
        type=str,
        default="2023-01-01",
        help="Backtest start date (YYYY-MM-DD). Default: 2023-01-01",
    )
    parser.add_argument(
        "--end-date",
        type=str,
        default="2025-01-01",
        help="Backtest end date (YYYY-MM-DD). Default: 2025-01-01",
    )
    parser.add_argument(
        "--rebalance-months",
        type=int,
        default=12,
        help="Rebalancing interval in months (e.g. 12 = annual rebalancing). Default: 12",
    )
    parser.add_argument(
        "--capital",
        type=float,
        default=100_000.0,
        help="Initial capital for backtesting. Default: $100,000",
    )
    parser.add_argument(
        "--benchmark",
        type=str,
        default="SPY",
        help="Benchmark symbol for backtesting (e.g. SPY). Default: SPY",
    )
    parser.add_argument(
        "--drip",
        action="store_true",
        help="Dividend Reinvestment Plan: immediately reinvest cash dividends into the paying stock (commission-free).",
    )
    parser.add_argument(
        "--optimize-top",
        nargs=3,
        type=int,
        metavar=("START", "END", "STEP"),
        default=None,
        help="Sweep basket sizes in backtest mode from START to END by STEP (e.g. --optimize-top 10 50 10).",
    )
    parser.add_argument(
        "--optimize-by",
        choices=["sharpe", "cagr", "return", "alpha"],
        default="sharpe",
        help="Metric to maximize when using --optimize-top. Default: sharpe",
    )

    args = parser.parse_args()

    if args.optimize_top is not None and args.compare:
        parser.error("Cannot combine --compare and --optimize-top in one command. Run either --compare or --optimize-top.")

    if args.optimize_top is not None:
        args.backtest = True
        opt_start, opt_end, opt_step = args.optimize_top
        try:
            BasketSizeOptimizer.build_top_n_grid(opt_start, opt_end, opt_step)
        except ValueError as err:
            parser.error(f"Invalid --optimize-top range: {err}")
        required_top = opt_end
    else:
        required_top = args.top

    # CLI Validation: Ensure candidate pool is large enough for desired top results
    if args.limit < required_top:
        parser.error(
            f"--limit ({args.limit}) must be greater than or equal to {required_top}. "
            f"You cannot select the top {required_top} stocks from a candidate pool of only {args.limit}."
        )

    mode_title = "HISTORICAL BACKTESTER" if args.backtest else "STOCK SCREENER"
    top_display = f"{args.optimize_top[0]}..{args.optimize_top[1]} (step {args.optimize_top[2]})" if args.optimize_top else str(args.top)
    print("=" * 80)
    print(f" MAGIC FORMULA {mode_title} (Joel Greenblatt)")
    print(f" Provider: {args.provider.upper()} | Universe: {args.universe.upper()} | Top Results: {top_display}")
    if args.limit < int(required_top * 1.3):
        print(
            f" Advisory: Sector filters exclude ~20-30% of stocks. With --limit {args.limit}, you might "
            f"receive fewer than {required_top} qualifying stocks. (Recommended: --limit >= {int(required_top * 1.3)})"
        )
    print("=" * 80)

    # 1. Instantiate Data Provider (Polymorphism)
    if args.provider == "mock":
        data_provider = MockDataProvider()
        tickers = data_provider.get_all_tickers()[: args.limit]
    else:
        data_provider = YahooFinanceProvider(cache_data=not args.no_cache)
        if args.universe == "sp500":
            tickers = UniverseLoader.get_sp500_tickers()[: args.limit]
        else:
            tickers = UniverseLoader.get_curated_tickers(limit=args.limit)

    # 2. Instantiate Filters & Screener
    filter_chain = FilterChain.default_magic_formula_chain(
        min_market_cap=args.min_mcap,
        max_market_cap=args.max_mcap,
        min_capital_employed=args.min_capital_employed,
        cap_tier=args.cap_tier,
        max_net_debt_to_ebit=args.max_debt_to_ebit,
    )
    strategy_map = {
        "strict": StrictMagicFormulaStrategy,
        "proxy": ProxyRankingStrategy,
        "fcf": FreeCashFlowMagicFormulaStrategy,
        "momentum": MomentumMagicFormulaStrategy,
    }
    strategy = strategy_map[args.strategy]()

    screener = MagicFormulaScreener(
        data_provider=data_provider,
        ranking_strategy=strategy,
        filter_chain=filter_chain,
    )

    # 3. Execute Backtest or Screener
    if args.backtest:
        print(f"Initializing Backtest Engine with ${args.capital:,.2f} initial capital...")
        print(f"Simulation Period: {args.start_date} to {args.end_date} | Rebalancing Every {args.rebalance_months} Months")

        engine = BacktestEngine(
            screener=screener,
            initial_capital=args.capital,
            risk_free_rate=0.03,
            fee_per_trade=5.0,
        )

        if args.compare:
            print(
                f"Benchmark: {args.benchmark} | Comparing ALL 4 Strategies (strict, proxy, fcf, momentum) "
                f"for Top {args.top} Stocks by {args.optimize_by.upper()} | DRIP: {'ON' if args.drip else 'OFF'}"
            )
            comparator = StrategyBacktestComparator(
                data_provider=data_provider,
                filter_chain=filter_chain,
                initial_capital=args.capital,
                risk_free_rate=0.03,
                fee_per_trade=5.0,
                objective=args.optimize_by,
            )
            comp_report = comparator.compare(
                tickers=tickers,
                start_date=args.start_date,
                end_date=args.end_date,
                top_n=args.top,
                rebalance_months=args.rebalance_months,
                benchmark_ticker=args.benchmark,
                drip=args.drip,
            )
            comp_report.print_summary()

            if args.export_csv:
                comp_csv = Path("backtest_strategy_comparison.csv")
                with open(comp_csv, mode="w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(["Strategy_Key", "Strategy_Name", *_SUMMARY_METRICS_HEADER, "Is_Best"])
                    for entry in comp_report.entries:
                        writer.writerow([
                            entry.key,
                            entry.strategy_name,
                            *_metrics_csv_row(entry.result),
                            entry.key == comp_report.best_entry.key,
                        ])
                print(f"Strategy comparison exported successfully to: {comp_csv.resolve()}")
                _export_equity_curve_csv(comp_report.best_entry.result)

        elif args.optimize_top is not None:
            opt_start, opt_end, opt_step = args.optimize_top
            print(f"Benchmark: {args.benchmark} | Optimizing Top N: {opt_start}..{opt_end} (step {opt_step}) by {args.optimize_by.upper()} | DRIP: {'ON' if args.drip else 'OFF'}")
            optimizer = BasketSizeOptimizer(engine=engine, objective=args.optimize_by)
            report = optimizer.optimize(
                tickers=tickers,
                start_top=opt_start,
                end_top=opt_end,
                step=opt_step,
                start_date=args.start_date,
                end_date=args.end_date,
                rebalance_months=args.rebalance_months,
                benchmark_ticker=args.benchmark,
                drip=args.drip,
            )
            report.print_summary()

            if args.export_csv:
                opt_csv = Path("backtest_optimization_summary.csv")
                with open(opt_csv, mode="w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(["Top_N", "Avg_Held", *_SUMMARY_METRICS_HEADER, "Is_Best"])
                    for entry in report.entries:
                        writer.writerow([
                            entry.requested_top_n,
                            round(entry.avg_held, 1),
                            *_metrics_csv_row(entry.result),
                            entry.requested_top_n == report.best_entry.requested_top_n,
                        ])
                print(f"Optimization summary exported successfully to: {opt_csv.resolve()}")
                _export_equity_curve_csv(report.best_entry.result)
        else:
            print(f"Benchmark: {args.benchmark} | Basket Size: Top {args.top} Stocks | DRIP: {'ON' if args.drip else 'OFF'}")
            result = engine.run(
                tickers=tickers,
                start_date=args.start_date,
                end_date=args.end_date,
                top_n=args.top,
                rebalance_months=args.rebalance_months,
                benchmark_ticker=args.benchmark,
                drip=args.drip,
            )

            result.print_summary()

            if args.export_csv:
                _export_equity_curve_csv(result)

    else:
        # Standard Screener mode
        console_reporter = ConsoleReporter()
        csv_reporter = CsvReporter() if args.export_csv else None

        if args.compare:
            print("Running comparative analysis (Strict Magic Formula vs. Modern Proxy)...")
            comparison = screener.compare_strict_vs_proxy(tickers, top_n=args.top)
            console_reporter.report_comparison(comparison)
            if csv_reporter:
                csv_reporter.report_comparison(comparison)
        else:
            print(f"Executing screener using [{strategy.name}]...")
            top_stocks, summary = screener.run_screen(tickers, top_n=args.top)
            console_reporter.report_ranked(top_stocks, summary)
            if csv_reporter:
                csv_reporter.report_ranked(top_stocks, summary)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nOperation cancelled by user (Ctrl+C).")
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(130)
