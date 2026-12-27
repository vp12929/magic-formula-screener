"""
fcf.py
------
Free Cash Flow Magic Formula ranking strategy.

OOP Concept: Polymorphism & Strategy Extension
- Replaces accounting EBIT in the valuation yield with Free Cash Flow (FCF / EV),
  measuring actual cash generated for capital providers relative to Enterprise Value.
- Retains Return on Capital (EBIT / Capital Employed) as the quality metric.
"""

from magic_formula.models.company import Company
from magic_formula.models.metrics import MetricScores
from magic_formula.strategies.base import BaseRankingStrategy


class FreeCashFlowMagicFormulaStrategy(BaseRankingStrategy):
    """
    Free Cash Flow Magic Formula strategy.

    Value Metric: Free Cash Flow / Enterprise Value (falls back to EBIT/EV if FCF is unavailable)
    Quality Metric: EBIT / (Net Fixed Assets + Operational Net Working Capital)
    """

    @property
    def name(self) -> str:
        return "Free Cash Flow Magic Formula (FCF/EV & ROC)"

    def calculate_scores(self, company: Company) -> MetricScores:
        if not company.financials:
            raise ValueError(f"Company {company.ticker} has no financial data.")

        fin = company.financials
        value_yield = fin.fcf_yield if fin.free_cash_flow is not None else fin.earnings_yield

        return self._build_scores(
            fin=fin,
            earnings_yield=value_yield,
            return_on_capital=fin.return_on_capital,
        )
