"""
leverage.py
-----------
Balance-sheet leverage filter to avoid debt-heavy "value traps".

OOP Concept: Single Responsibility Filter
- A company can look cheap on EV/EBIT while carrying excessive debt relative to earnings.
- `LeverageFilter` rejects companies whose Net Debt / EBIT exceeds a configured threshold.
"""

from magic_formula.models.company import Company
from magic_formula.filters.base import BaseFilter


class LeverageFilter(BaseFilter):
    """Filters out companies with excessive Net Debt relative to EBIT."""

    def __init__(self, max_net_debt_to_ebit: float = 4.0):
        if max_net_debt_to_ebit < 0:
            raise ValueError(f"max_net_debt_to_ebit must be non-negative, got {max_net_debt_to_ebit}")
        self.max_net_debt_to_ebit = float(max_net_debt_to_ebit)

    @property
    def name(self) -> str:
        return f"Leverage Filter (Max Net Debt/EBIT: {self.max_net_debt_to_ebit:.1f}x)"

    def passes(self, company: Company) -> bool:
        if not company.financials:
            return False
        ratio = company.financials.net_debt_to_ebit
        if ratio is None:
            return False
        return ratio <= self.max_net_debt_to_ebit

    def rejection_reason(self, company: Company) -> str:
        if not company.financials:
            return "No financial statement data available to compute leverage"
        ratio = company.financials.net_debt_to_ebit
        if ratio is None:
            return "EBIT <= 0; leverage ratio cannot be satisfied"
        return f"Net Debt / EBIT ({ratio:.2f}x) exceeds max allowed {self.max_net_debt_to_ebit:.2f}x"
