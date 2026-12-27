"""
momentum.py
-----------
Three-factor Value + Quality + Momentum Magic Formula strategy.

OOP Concept: Extending Template Methods cleanly
- Uses Greenblatt's EY and ROC ranks from the base class, then adds a third ranking
  dimension (12-month price momentum) to avoid "falling-knife" value traps.
- Combined Rank = Rank(EY) + Rank(ROC) + Rank(12M Momentum).
"""

from typing import List
from magic_formula.models.company import Company
from magic_formula.models.metrics import MetricScores, RankedCompany
from magic_formula.strategies.base import BaseRankingStrategy


class MomentumMagicFormulaStrategy(BaseRankingStrategy):
    """
    Three-factor Magic Formula + 12-Month Momentum strategy.

    Value Metric: EBIT / Enterprise Value
    Quality Metric: EBIT / (Net Fixed Assets + Operational Net Working Capital)
    Momentum Metric: 12-Month Price Return (higher is better)
    """

    @property
    def name(self) -> str:
        return "Magic Formula + 12M Momentum (3-Factor)"

    def calculate_scores(self, company: Company) -> MetricScores:
        if not company.financials:
            raise ValueError(f"Company {company.ticker} has no financial data.")

        fin = company.financials
        return self._build_scores(
            fin=fin,
            earnings_yield=fin.earnings_yield,
            return_on_capital=fin.return_on_capital,
        )

    def rank_companies(self, companies: List[Company]) -> List[RankedCompany]:
        """Ranks companies by Combined Rank = EY Rank + ROC Rank + 12M Momentum Rank."""
        ranked_list = self._compute_two_factor_ranks(companies)
        if not ranked_list:
            return []

        # Sort by 12-month momentum descending (missing momentum placed at the bottom)
        sorted_by_mom = sorted(
            ranked_list,
            key=lambda r: r.scores.momentum_12m if r.scores.momentum_12m is not None else float("-inf"),
            reverse=True,
        )
        mom_ranks = {r.ticker: rank + 1 for rank, r in enumerate(sorted_by_mom)}

        for r in ranked_list:
            mom_r = mom_ranks[r.ticker]
            r.momentum_rank = mom_r
            r.combined_rank += mom_r

        ranked_list.sort()
        return ranked_list
