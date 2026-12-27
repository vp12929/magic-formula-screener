"""
financials.py
-------------
Defines the FinancialStatement class.

OOP Concept: Encapsulation & Properties
- We encapsulate raw financial figures (EBIT, Assets, Liabilities, EV) inside one class.
- Instead of computing metrics across separate loose functions, we define @property
  getters directly on the object. This ensures data and the operations on that data
  live together in one cohesive unit.
"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class FinancialStatement:
    """Represents core financial figures and ratios for a company."""
    
    # Core Income Statement & Valuation figures
    ebit: float                     # Operating income (Earnings Before Interest & Taxes)
    enterprise_value: float         # Market Cap + Total Debt - Cash
    market_cap: float               # Total equity market value
    net_income: float               # Bottom-line profit
    ebitda: Optional[float] = None  # EBIT + Depreciation & Amortization
    free_cash_flow: Optional[float] = None  # Operating Cash Flow - CapEx
    dividend_yield: Optional[float] = None  # Annual dividend yield as a decimal (e.g. 0.025 = 2.5%)
    momentum_12m: Optional[float] = None    # 12-month price return as a decimal (e.g. 0.20 = +20%)
    
    # Balance Sheet figures for Greenblatt ROC calculation
    current_assets: float = 0.0
    current_liabilities: float = 0.0
    net_fixed_assets: float = 0.0   # Net Property, Plant & Equipment (PPE)
    total_assets: float = 0.0
    total_debt: float = 0.0
    short_term_debt: float = 0.0
    total_equity: float = 0.0
    cash_and_equivalents: float = 0.0

    @property
    def operating_current_assets(self) -> float:
        """Current Assets excluding cash & equivalents (non-operating cash)."""
        return max(0.0, self.current_assets - self.cash_and_equivalents)

    @property
    def operating_current_liabilities(self) -> float:
        """Current Liabilities excluding short-term debt (financing item)."""
        return max(0.0, self.current_liabilities - self.short_term_debt)

    @property
    def net_working_capital(self) -> float:
        """
        Greenblatt Operational Net Working Capital:
            (Current Assets - Cash) - (Current Liabilities - Short-Term Debt)
        When cash and short-term debt are 0, equals Current Assets - Current Liabilities.
        """
        return self.operating_current_assets - self.operating_current_liabilities

    @property
    def capital_employed(self) -> float:
        """
        Tangible Capital Employed = Net Fixed Assets + Net Working Capital.
        This is the denominator in Joel Greenblatt's Return on Capital (ROC) formula.
        We ensure it does not return zero or negative values to prevent division errors.
        """
        tangible_capital = self.net_fixed_assets + self.net_working_capital
        return tangible_capital if tangible_capital > 0 else 1.0

    @property
    def net_debt(self) -> float:
        """Net Debt = Total Debt - Cash and Equivalents."""
        return self.total_debt - self.cash_and_equivalents

    @property
    def net_debt_to_ebit(self) -> Optional[float]:
        """Leverage ratio: Net Debt / EBIT (None if EBIT <= 0)."""
        if self.ebit <= 0:
            return None
        return self.net_debt / self.ebit

    # -------------------------------------------------------------
    # 1. Strict Greenblatt Magic Formula Metrics
    # -------------------------------------------------------------
    @property
    def earnings_yield(self) -> float:
        """
        Earnings Yield = EBIT / Enterprise Value (EV)
        Measures how cheap the company is relative to operating earnings.
        """
        if self.enterprise_value <= 0:
            return 0.0
        return self.ebit / self.enterprise_value

    @property
    def return_on_capital(self) -> float:
        """
        Return on Capital (ROC) = EBIT / Capital Employed
        Measures how efficiently the company generates profits from its operational assets.
        """
        return self.ebit / self.capital_employed

    @property
    def fcf_yield(self) -> float:
        """
        Free Cash Flow Yield = Free Cash Flow / Enterprise Value (EV).
        Falls back to 0.0 if FCF is unavailable or EV <= 0.
        """
        if self.free_cash_flow is None or self.enterprise_value <= 0:
            return 0.0
        return self.free_cash_flow / self.enterprise_value

    # -------------------------------------------------------------
    # 2. Modern Proxy Metrics (For Comparison & Analysis)
    # -------------------------------------------------------------
    @property
    def return_on_assets(self) -> float:
        """ROA = Net Income / Total Assets"""
        if self.total_assets <= 0:
            return 0.0
        return self.net_income / self.total_assets

    @property
    def return_on_equity(self) -> float:
        """ROE = Net Income / Total Equity"""
        if self.total_equity <= 0:
            return 0.0
        return self.net_income / self.total_equity

    @property
    def pe_ratio(self) -> Optional[float]:
        """P/E = Market Cap / Net Income"""
        if self.net_income <= 0:
            return None
        return self.market_cap / self.net_income

    @property
    def ev_to_ebitda(self) -> Optional[float]:
        """EV / EBITDA"""
        if not self.ebitda or self.ebitda <= 0:
            return None
        return self.enterprise_value / self.ebitda
