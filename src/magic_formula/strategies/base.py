"""
base.py
-------
Defines the abstract base strategy for metric calculations.

OOP Concept: Abstract Base Classes (ABC) & Strategy Pattern
- `abc.ABC` defines an "interface" or abstract contract in Python.
- Any subclass MUST implement `@abstractmethod` methods, otherwise Python will
  raise a TypeError when trying to instantiate it.
- This enforces consistency across all calculation formulas without hardcoding
  `if/else` logic throughout the application.
"""

from abc import ABC, abstractmethod
from typing import List, Tuple
from magic_formula.models.company import Company
from magic_formula.models.financials import FinancialStatement
from magic_formula.models.metrics import MetricScores, RankedCompany


class BaseRankingStrategy(ABC):
    """Abstract Base Class for stock scoring and ranking strategies."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable name of the strategy."""
        pass

    @abstractmethod
    def calculate_scores(self, company: Company) -> MetricScores:
        """
        Calculates valuation and efficiency scores for a single company.
        Must be implemented by concrete strategy subclasses.
        """
        pass

    @staticmethod
    def _build_scores(
        fin: FinancialStatement,
        earnings_yield: float,
        return_on_capital: float,
    ) -> MetricScores:
        """Shared helper to construct MetricScores with common supplementary metrics."""
        return MetricScores(
            earnings_yield=earnings_yield,
            return_on_capital=return_on_capital,
            return_on_invested_capital=fin.return_on_assets,
            pe_ratio=fin.pe_ratio,
            ev_to_ebitda=fin.ev_to_ebitda,
            dividend_yield=fin.dividend_yield,
            momentum_12m=fin.momentum_12m,
            net_debt_to_ebit=fin.net_debt_to_ebit,
        )

    def _compute_two_factor_ranks(self, companies: List[Company]) -> List[RankedCompany]:
        """Computes EY and ROC ranks and initial two-factor combined ranks."""
        if not companies:
            return []

        company_scores: List[Tuple[Company, MetricScores]] = [
            (c, self.calculate_scores(c)) for c in companies if c.has_financials
        ]

        if not company_scores:
            return []

        sorted_by_ey = sorted(company_scores, key=lambda item: item[1].earnings_yield, reverse=True)
        ey_ranks = {item[0].ticker: rank + 1 for rank, item in enumerate(sorted_by_ey)}

        sorted_by_roc = sorted(company_scores, key=lambda item: item[1].return_on_capital, reverse=True)
        roc_ranks = {item[0].ticker: rank + 1 for rank, item in enumerate(sorted_by_roc)}

        ranked_list: List[RankedCompany] = []
        for comp, score in company_scores:
            ey_r = ey_ranks[comp.ticker]
            roc_r = roc_ranks[comp.ticker]
            ranked_list.append(
                RankedCompany(
                    company=comp,
                    scores=score,
                    ey_rank=ey_r,
                    roc_rank=roc_r,
                    combined_rank=ey_r + roc_r,
                )
            )
        return ranked_list

    def rank_companies(self, companies: List[Company]) -> List[RankedCompany]:
        """
        Template Method Pattern:
        Common ranking algorithm shared across strategies.
        """
        ranked_list = self._compute_two_factor_ranks(companies)
        ranked_list.sort()
        return ranked_list
