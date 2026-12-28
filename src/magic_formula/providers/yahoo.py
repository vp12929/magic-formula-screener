"""
yahoo.py
--------
Live data provider using yfinance with Trailing Twelve Months (TTM) fundamentals,
lazy annual fallbacks, persistent daily disk cache, live progress reporting,
and responsive concurrent universe fetching.

OOP Concept: Encapsulating External I/O & Performance Optimizations
- Keeps external API details, caching, and concurrency hidden behind `BaseDataProvider`.
- Allows `MagicFormulaScreener` and `BacktestEngine` to scan 500+ tickers smoothly
  and resume immediately if interrupted.
"""

from concurrent.futures import ThreadPoolExecutor, FIRST_COMPLETED, wait
from dataclasses import asdict
import json
from pathlib import Path
import sys
import threading
import time
from typing import Callable, Dict, List, Optional, Union

import yfinance as yf

from magic_formula.models.company import Company
from magic_formula.models.financials import FinancialStatement
from magic_formula.providers.base import BaseDataProvider


class YahooFinanceProvider(BaseDataProvider):
    """Fetches latest TTM & quarterly fundamental data via Yahoo Finance."""

    def __init__(
        self,
        cache_data: bool = True,
        cache_dir: Optional[Union[str, Path]] = "yfinance_cache",
        cache_ttl_hours: float = 24.0,
        max_workers: int = 4,
        show_progress: bool = True,
    ):
        self.cache_data = cache_data
        self.cache_dir: Optional[Path] = Path(cache_dir) if (cache_data and cache_dir is not None) else None
        self.cache_ttl_seconds = float(cache_ttl_hours) * 3600.0
        self.max_workers = max(1, int(max_workers))
        self.show_progress = show_progress

        self._cache: Dict[str, Optional[Company]] = {}
        self._lock = threading.Lock()

        if self.cache_dir is not None:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    def fetch_company(self, ticker: str) -> Optional[Company]:
        symbol = ticker.upper().strip()

        if self.cache_data:
            with self._lock:
                if symbol in self._cache:
                    return self._cache[symbol]

            disk_company = self._load_from_disk_cache(symbol)
            if disk_company is not None:
                with self._lock:
                    self._cache[symbol] = disk_company
                return disk_company

        try:
            ytick = yf.Ticker(symbol)
            info = ytick.info or {}

            # Basic metadata
            name = info.get("shortName") or info.get("longName") or symbol
            sector = info.get("sector") or "Unknown"
            industry = info.get("industry") or "Unknown"
            market_cap = float(info.get("marketCap") or ytick.fast_info.get("market_cap") or 0.0)
            enterprise_value = float(info.get("enterpriseValue") or market_cap)

            # Lazy-loaded statement accessors: only fetch annual statements if quarterly lacks a field
            q_income = ytick.quarterly_financials
            a_income_cache: Dict[str, object] = {}

            def get_a_income():
                if "df" not in a_income_cache:
                    a_income_cache["df"] = ytick.financials
                return a_income_cache["df"]

            ebit = self._extract_ttm_field(
                q_income, get_a_income, ["EBIT", "Operating Income", "Total Operating Income As Reported"]
            )
            net_income = self._extract_ttm_field(
                q_income, get_a_income, ["Net Income", "Net Income Common Stockholders"]
            )
            ebitda = self._extract_ttm_field(
                q_income, get_a_income, ["EBITDA", "Normalized EBITDA"]
            )

            # Free Cash Flow (TTM)
            q_cashflow = ytick.quarterly_cashflow
            a_cashflow_cache: Dict[str, object] = {}

            def get_a_cashflow():
                if "df" not in a_cashflow_cache:
                    a_cashflow_cache["df"] = ytick.cashflow
                return a_cashflow_cache["df"]

            fcf = self._extract_ttm_field(q_cashflow, get_a_cashflow, ["Free Cash Flow"])
            if fcf == 0.0:
                op_cf = self._extract_ttm_field(q_cashflow, get_a_cashflow, ["Operating Cash Flow"])
                capex = self._extract_ttm_field(q_cashflow, get_a_cashflow, ["Capital Expenditure"])
                if op_cf != 0.0:
                    fcf = op_cf - abs(capex)
                elif info.get("freeCashflow") is not None:
                    fcf = float(info["freeCashflow"])

            # Latest Quarterly Balance Sheet (lazy annual fallback)
            q_balance = ytick.quarterly_balance_sheet
            a_balance_cache: Dict[str, object] = {}

            def get_a_balance():
                if "df" not in a_balance_cache:
                    a_balance_cache["df"] = ytick.balance_sheet
                return a_balance_cache["df"]

            curr_assets = self._extract_latest_with_fallback(
                q_balance, get_a_balance, ["Current Assets", "Total Current Assets"]
            )
            curr_liab = self._extract_latest_with_fallback(
                q_balance, get_a_balance, ["Current Liabilities", "Total Current Liabilities"]
            )
            net_ppe = self._extract_latest_with_fallback(
                q_balance, get_a_balance, ["Net PPE", "Properties", "Net Property Plant And Equipment"]
            )
            tot_assets = self._extract_latest_with_fallback(
                q_balance, get_a_balance, ["Total Assets"]
            )
            tot_debt = self._extract_latest_with_fallback(
                q_balance, get_a_balance, ["Total Debt", "Long Term Debt And Capital Lease Obligation"]
            )
            short_term_debt = self._extract_latest_with_fallback(
                q_balance, get_a_balance, ["Current Debt", "Current Debt And Capital Lease Obligation", "Short Long Term Debt"]
            )
            tot_equity = self._extract_latest_with_fallback(
                q_balance, get_a_balance, ["Stockholders Equity", "Total Stockholder Equity"]
            )
            cash = self._extract_latest_with_fallback(
                q_balance, get_a_balance, ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"]
            )

            # Fallback if EBIT not explicitly in table
            if ebit == 0.0:
                ebit = float(info.get("operatingCashflow") or net_income or 0.0)

            # Dividend Yield (normalize yfinance percentage vs decimal inconsistency)
            trailing_div = info.get("trailingAnnualDividendYield")
            forward_div = info.get("dividendYield")
            if trailing_div is not None:
                dividend_yield = float(trailing_div)
            elif forward_div is not None:
                val = float(forward_div)
                dividend_yield = val / 100.0 if val > 0.25 else val
            else:
                dividend_yield = None

            # 12-Month Price Momentum
            raw_mom = info.get("52WeekChange")
            momentum_12m = float(raw_mom) if raw_mom is not None else None

            fin = FinancialStatement(
                ebit=ebit,
                enterprise_value=enterprise_value,
                market_cap=market_cap,
                net_income=net_income,
                ebitda=ebitda if ebitda != 0.0 else None,
                free_cash_flow=fcf if fcf != 0.0 else None,
                dividend_yield=dividend_yield,
                momentum_12m=momentum_12m,
                current_assets=curr_assets,
                current_liabilities=curr_liab,
                net_fixed_assets=net_ppe,
                total_assets=tot_assets,
                total_debt=tot_debt,
                short_term_debt=short_term_debt,
                total_equity=tot_equity,
                cash_and_equivalents=cash,
            )

            company = Company(
                ticker=symbol,
                name=name,
                sector=sector,
                industry=industry,
                market_cap=market_cap,
                financials=fin,
            )

            if self.cache_data:
                with self._lock:
                    self._cache[symbol] = company
                self._save_to_disk_cache(company)

            return company

        except Exception:
            if self.cache_data:
                with self._lock:
                    self._cache[symbol] = None
            return None

    def fetch_universe(self, tickers: List[str]) -> List[Company]:
        """
        Fetches financial data concurrently with progress reporting and clean Ctrl+C support.
        """
        if not tickers:
            return []

        unique_tickers = list(dict.fromkeys(t.upper().strip() for t in tickers))
        total = len(unique_tickers)
        results: Dict[str, Optional[Company]] = {}
        to_fetch: List[str] = []

        # 1. Resolve cached entries first (instant)
        for sym in unique_tickers:
            cached = self._get_cached_only(sym) if self.cache_data else None
            if cached is not None:
                results[sym] = cached
            else:
                to_fetch.append(sym)

        completed = len(results)
        if self.show_progress and completed > 0:
            self._print_progress(completed, total, f"Loaded {completed} from cache")

        if not to_fetch:
            if self.show_progress:
                print()
            return [results[t] for t in unique_tickers if results.get(t) and results[t].has_financials]

        # 2. Fetch remaining tickers concurrently with responsive Ctrl+C polling
        stop_event = threading.Event()
        executor = ThreadPoolExecutor(max_workers=self.max_workers)

        def worker(sym: str) -> Optional[Company]:
            if stop_event.is_set():
                return None
            return self.fetch_company(sym)

        pending = {executor.submit(worker, sym): sym for sym in to_fetch}
        try:
            while pending:
                done, _ = wait(pending.keys(), timeout=0.25, return_when=FIRST_COMPLETED)
                for fut in done:
                    sym = pending.pop(fut)
                    completed += 1
                    try:
                        results[sym] = fut.result()
                    except Exception:
                        results[sym] = None

                    if self.show_progress:
                        self._print_progress(completed, total, sym)

            executor.shutdown(wait=True)
            if self.show_progress:
                print()

        except KeyboardInterrupt:
            stop_event.set()
            executor.shutdown(wait=False, cancel_futures=True)
            if self.show_progress:
                print(f"\nInterrupted at {completed}/{total} tickers. Completed tickers are cached for instant resume.")
                sys.stdout.flush()
            raise

        return [results[t] for t in unique_tickers if results.get(t) and results[t].has_financials]

    # -------------------------------------------------------------
    # Caching & Extraction Helpers
    # -------------------------------------------------------------
    def _get_cached_only(self, symbol: str) -> Optional[Company]:
        with self._lock:
            if symbol in self._cache:
                return self._cache[symbol]

        disk_company = self._load_from_disk_cache(symbol)
        if disk_company is not None:
            with self._lock:
                self._cache[symbol] = disk_company
        return disk_company

    def _cache_file_path(self, symbol: str) -> Optional[Path]:
        if self.cache_dir is None:
            return None
        safe_sym = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in symbol)
        return self.cache_dir / f"{safe_sym}.json"

    def _load_from_disk_cache(self, symbol: str) -> Optional[Company]:
        path = self._cache_file_path(symbol)
        if path is None or not path.exists():
            return None

        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            cached_at = float(payload.get("timestamp", 0.0))
            if (time.time() - cached_at) > self.cache_ttl_seconds:
                return None

            comp_data = payload.get("company")
            if not comp_data:
                return None

            fin_data = comp_data.get("financials")
            fin = FinancialStatement(**fin_data) if fin_data else None
            return Company(
                ticker=comp_data["ticker"],
                name=comp_data["name"],
                sector=comp_data["sector"],
                industry=comp_data.get("industry", "Unknown"),
                market_cap=float(comp_data.get("market_cap", 0.0)),
                financials=fin,
            )
        except Exception:
            return None

    def _save_to_disk_cache(self, company: Company) -> None:
        path = self._cache_file_path(company.ticker)
        if path is None:
            return
        try:
            payload = {
                "timestamp": time.time(),
                "company": asdict(company),
            }
            tmp_path = path.with_suffix(".tmp")
            tmp_path.write_text(json.dumps(payload), encoding="utf-8")
            tmp_path.replace(path)
        except Exception:
            pass

    @staticmethod
    def _print_progress(done: int, total: int, label: str) -> None:
        pct = (done / total) * 100.0 if total > 0 else 100.0
        sys.stdout.write(f"\r  Progress: [{done:3d}/{total:3d}] ({pct:5.1f}%) - {label:<24}")
        sys.stdout.flush()

    def _extract_ttm_field(
        self,
        quarterly_df,
        annual_df_loader: Callable[[], object],
        field_names: List[str],
    ) -> float:
        """
        Sums the 4 most recent quarters for Trailing Twelve Months (TTM).
        Lazily loads and falls back to the latest annual figure only if needed.
        """
        if quarterly_df is not None and not quarterly_df.empty:
            for name in field_names:
                if name in quarterly_df.index:
                    series = quarterly_df.loc[name].dropna()
                    if len(series) >= 4:
                        ttm_val = float(series.iloc[:4].sum())
                        if ttm_val != 0.0:
                            return ttm_val

        return self._extract_field(annual_df_loader(), field_names)

    def _extract_latest_with_fallback(
        self,
        quarterly_df,
        annual_df_loader: Callable[[], object],
        field_names: List[str],
    ) -> float:
        """Reads the latest quarterly balance sheet value, lazily falling back to annual."""
        val = self._extract_field(quarterly_df, field_names)
        if val != 0.0:
            return val
        return self._extract_field(annual_df_loader(), field_names)

    def _extract_field(self, df, field_names: List[str]) -> float:
        """Extracts the most recent valid figure from a yfinance DataFrame."""
        if df is None or df.empty:
            return 0.0

        for name in field_names:
            if name in df.index:
                series = df.loc[name].dropna()
                if not series.empty:
                    val = float(series.iloc[0])
                    if val != 0.0:
                        return val
        return 0.0
