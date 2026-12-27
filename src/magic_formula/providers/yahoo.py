"""
yahoo.py
--------
Live data provider using yfinance with Trailing Twelve Months (TTM) fundamentals.

OOP Concept: Encapsulating External I/O & API Mapping
- Wraps complex raw nested financial data from yfinance into clean domain objects.
- Computes TTM income/cashflow figures from the 4 latest quarters (with annual fallback)
  and reads the latest quarterly balance sheet so ratios reflect up-to-date filings.
"""

from typing import Optional, Dict, List
import yfinance as yf
from magic_formula.models.company import Company
from magic_formula.models.financials import FinancialStatement
from magic_formula.providers.base import BaseDataProvider


class YahooFinanceProvider(BaseDataProvider):
    """Fetches latest TTM & quarterly fundamental data via Yahoo Finance."""

    def __init__(self, cache_data: bool = True):
        self.cache_data = cache_data
        self._cache: Dict[str, Optional[Company]] = {}

    def fetch_company(self, ticker: str) -> Optional[Company]:
        symbol = ticker.upper().strip()

        if self.cache_data and symbol in self._cache:
            return self._cache[symbol]

        try:
            ytick = yf.Ticker(symbol)
            info = ytick.info or {}

            # Basic metadata
            name = info.get("shortName") or info.get("longName") or symbol
            sector = info.get("sector") or "Unknown"
            industry = info.get("industry") or "Unknown"
            market_cap = float(info.get("marketCap") or ytick.fast_info.get("market_cap") or 0.0)
            enterprise_value = float(info.get("enterpriseValue") or market_cap)

            # Quarterly (for TTM & latest Balance Sheet) + Annual fallbacks
            q_income = ytick.quarterly_financials
            a_income = ytick.financials
            q_balance = ytick.quarterly_balance_sheet
            a_balance = ytick.balance_sheet
            q_cashflow = ytick.quarterly_cashflow
            a_cashflow = ytick.cashflow

            # TTM Income Statement metrics
            ebit = self._extract_ttm_field(
                q_income, a_income, ["EBIT", "Operating Income", "Total Operating Income As Reported"]
            )
            net_income = self._extract_ttm_field(
                q_income, a_income, ["Net Income", "Net Income Common Stockholders"]
            )
            ebitda = self._extract_ttm_field(
                q_income, a_income, ["EBITDA", "Normalized EBITDA"]
            )

            # TTM Free Cash Flow
            fcf = self._extract_ttm_field(q_cashflow, a_cashflow, ["Free Cash Flow"])
            if fcf == 0.0:
                op_cf = self._extract_ttm_field(q_cashflow, a_cashflow, ["Operating Cash Flow"])
                capex = self._extract_ttm_field(q_cashflow, a_cashflow, ["Capital Expenditure"])
                if op_cf != 0.0:
                    fcf = op_cf - abs(capex)
                elif info.get("freeCashflow") is not None:
                    fcf = float(info["freeCashflow"])

            # Latest Quarterly Balance Sheet metrics
            curr_assets = self._extract_latest_with_fallback(
                q_balance, a_balance, ["Current Assets", "Total Current Assets"]
            )
            curr_liab = self._extract_latest_with_fallback(
                q_balance, a_balance, ["Current Liabilities", "Total Current Liabilities"]
            )
            net_ppe = self._extract_latest_with_fallback(
                q_balance, a_balance, ["Net PPE", "Properties", "Net Property Plant And Equipment"]
            )
            tot_assets = self._extract_latest_with_fallback(
                q_balance, a_balance, ["Total Assets"]
            )
            tot_debt = self._extract_latest_with_fallback(
                q_balance, a_balance, ["Total Debt", "Long Term Debt And Capital Lease Obligation"]
            )
            short_term_debt = self._extract_latest_with_fallback(
                q_balance, a_balance, ["Current Debt", "Current Debt And Capital Lease Obligation", "Short Long Term Debt"]
            )
            tot_equity = self._extract_latest_with_fallback(
                q_balance, a_balance, ["Stockholders Equity", "Total Stockholder Equity"]
            )
            cash = self._extract_latest_with_fallback(
                q_balance, a_balance, ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"]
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
                self._cache[symbol] = company

            return company

        except Exception:
            if self.cache_data:
                self._cache[symbol] = None
            return None

    def _extract_ttm_field(self, quarterly_df, annual_df, field_names: List[str]) -> float:
        """
        Sums the 4 most recent quarters for Trailing Twelve Months (TTM).
        Falls back to the latest annual figure if fewer than 4 quarters exist.
        """
        if quarterly_df is not None and not quarterly_df.empty:
            for name in field_names:
                if name in quarterly_df.index:
                    series = quarterly_df.loc[name].dropna()
                    if len(series) >= 4:
                        ttm_val = float(series.iloc[:4].sum())
                        if ttm_val != 0.0:
                            return ttm_val

        return self._extract_field(annual_df, field_names)

    def _extract_latest_with_fallback(self, quarterly_df, annual_df, field_names: List[str]) -> float:
        """Reads the latest quarterly balance sheet value, falling back to annual."""
        val = self._extract_field(quarterly_df, field_names)
        if val != 0.0:
            return val
        return self._extract_field(annual_df, field_names)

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
