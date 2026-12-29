# Magic Formula Stock Screener & Historical Backtester

A Python application designed to find and backtest top investment opportunities using **Joel Greenblatt's Magic Formula Investing** methodology, built with clean **Object-Oriented Programming (OOP)** design patterns.

---

## 🎯 What is the Magic Formula?

Joel Greenblatt's Magic Formula ranks companies based on two fundamental metrics:
1. **Earnings Yield (EY)**: How cheap the company is relative to operating earnings:
   $$\text{Earnings Yield} = \frac{\text{EBIT}}{\text{Enterprise Value (EV)}}$$
2. **Return on Capital (ROC)**: How efficiently the company uses its operational capital to generate profits:
   $$\text{Return on Capital} = \frac{\text{EBIT}}{\text{Net Working Capital} + \text{Net Fixed Assets}}$$

### Screening & Portfolio Rules:
- **Excludes Financials & Utilities**: Due to distinct debt/capital structures.
- **Market Capitalization Limits**: Filters micro-caps ($\ge \$50\text{M}$ default) or targets specific tiers (`small`, `mid`, `large`).
- **Tangible Capital Employed Limit**: Requires a minimum physical/working capital ($\ge \$10\text{M}$ default) using Greenblatt operational NWC `(Current Assets - Cash) - (Current Liabilities - Short-Term Debt)`.
- **Leverage Safety Filter (Optional)**: `--max-debt-to-ebit` excludes debt-heavy value traps (e.g., Net Debt / EBIT > 4.0x).
- **Strategies**: Supports `strict` (EBIT/EV & ROC), `proxy` (1/PE & ROA), `fcf` (Free Cash Flow / EV & ROC), and `momentum` (3-factor Value + Quality + 12M Momentum).
- **Trailing 12 Months (TTM)**: `YahooFinanceProvider` sums the 4 latest quarterly reports (with annual fallback) and uses the latest quarterly balance sheet.
- **Ranking**: Companies are ranked on both EY and ROC. The two ranks are added to form the **Combined Rank**. Stocks with the lowest combined score are the top picks.
- **Annual Rebalancing**: Hold equal-weight positions for 12 months, sell non-qualifying stocks, and rotate into new top picks.
- **Cash Dividend Accounting**: Automatically tracks cash dividend distributions on ex-dates, crediting cash balances and calculating Total Net Benefit ($\text{Capital Gains} + \text{Dividends} - \text{Fees}$).

---

## 🧠 OOP Architecture & Design Patterns

| Pattern / Concept | Where it is Used | Explanation |
| :--- | :--- | :--- |
| **Encapsulation & State Invariants** | [`src/magic_formula/backtest/portfolio.py`](file:///src/magic_formula/backtest/portfolio.py) | `Portfolio` controls cash invariants, two-pass rebalancing, and cash dividend crediting (`credit_dividend`). |
| **Single Responsibility Principle** | [`src/magic_formula/backtest/analyzer.py`](file:///src/magic_formula/backtest/analyzer.py) | `PerformanceAnalyzer` produces the Net Benefit breakdown ($\text{Capital Gains} + \text{Dividends} - \text{Fees}$) and risk analytics. |
| **Facade & Coordinator** | [`src/magic_formula/backtest/engine.py`](file:///src/magic_formula/backtest/engine.py) | `BacktestEngine` coordinates the Screener, Data Providers, Portfolio, Dividends, and Analyzer over simulation timelines. |
| **Configurable Rule Objects & Factory** | [`src/magic_formula/filters/market_cap.py`](file:///src/magic_formula/filters/market_cap.py) | `MarketCapFilter.from_tier()` constructs preset tier filters; accepts friendly strings like `50M` or `2B`. |
| **Domain Quality Filters** | [`src/magic_formula/filters/`](file:///src/magic_formula/filters/) | `MinCapitalEmployedFilter` ensures tangible operational capital; `LeverageFilter` rejects debt-heavy value traps. |
| **Strategy Pattern** | [`src/magic_formula/strategies/`](file:///src/magic_formula/strategies/) | `BaseRankingStrategy` with `StrictMagicFormulaStrategy`, `ProxyRankingStrategy`, `FreeCashFlowMagicFormulaStrategy`, and `MomentumMagicFormulaStrategy`. |
| **Polymorphism & DIP** | [`src/magic_formula/providers/`](file:///src/magic_formula/providers/) | `BaseDataProvider` interface with `MockDataProvider` (offline) and TTM `YahooFinanceProvider` (live market data). |
| **Composite & Open/Closed** | [`src/magic_formula/filters/`](file:///src/magic_formula/filters/) | `FilterChain` composing `SectorFilter`, `MarketCapFilter`, `PositiveEarningsFilter`, `MinCapitalEmployedFilter`, and optional `LeverageFilter`. |

---

## 🚀 Quickstart & Usage

### 1. Offline Screener Demo
```bash
python main.py --provider mock
```

### 2. Market Cap Filtering & Tiers
```bash
# Filter for Mid-Cap companies only ($2B - $10B)
python main.py --provider mock --cap-tier mid

# Custom market cap bounds ($500M to $5B) and minimum $25M operating capital
python main.py --provider mock --min-mcap 500M --max-mcap 5B --min-capital-employed 25M
```

### 3. Alternative Formulas, Leverage Filter & Comparison
```bash
# Side-by-side Strict vs. Proxy comparison
python main.py --provider mock --compare

# Free Cash Flow Magic Formula excluding high-debt companies (Net Debt / EBIT > 4x)
python main.py --provider yahoo --universe sp500 --limit 100 --top 40 --strategy fcf --max-debt-to-ebit 4.0

# 3-Factor Magic Formula + 12M Momentum
python main.py --provider yahoo --universe sp500 --limit 100 --top 40 --strategy momentum --max-debt-to-ebit 4.0
```

### 4. Historical Backtesting Simulation
```bash
# Offline backtest (2023 - 2025 with mock universe)
python main.py --provider mock --backtest

# Offline backtest with immediate dividend reinvestment (DRIP)
python main.py --provider mock --backtest --drip

# Live historical backtest against S&P 500 (SPY benchmark) with DRIP
python main.py --provider yahoo --backtest --drip --start-date 2023-01-01 --end-date 2024-01-01 --limit 10 --top 5 --export-csv

# Sweep basket sizes (e.g. 10 to 50 with step 10) to find best Sharpe Ratio
python main.py --provider yahoo --universe sp500 --limit 100 --backtest --drip --optimize-top 10 50 10 --optimize-by sharpe --export-csv

# Backtest and compare ALL 4 strategies (strict, proxy, fcf, momentum) side-by-side
python main.py --provider yahoo --universe sp500 --limit 500 --top 40 --backtest --drip --compare --optimize-by sharpe --export-csv
```

### 5. Running Unit Tests
```bash
pytest -v tests/
```
*(All 40 unit tests pass across models, filters, providers, strategies, portfolio, analyzer, backtest engine, optimizer, and strategy comparator).*
