"""
Unit tests for Ranking Strategies (Strict vs Proxy).
"""

import pytest
from magic_formula.models.financials import FinancialStatement
from magic_formula.models.company import Company
from magic_formula.strategies.strict import StrictMagicFormulaStrategy
from magic_formula.strategies.proxy import ProxyRankingStrategy
from magic_formula.strategies.fcf import FreeCashFlowMagicFormulaStrategy
from magic_formula.strategies.momentum import MomentumMagicFormulaStrategy


@pytest.fixture
def sample_companies():
    # Company A: Great ROC (High EBIT on low capital), moderate EY
    # EBIT = 100, EV = 1000 => EY = 10%
    # Fixed = 100, NWC = 100 => Capital = 200 => ROC = 100 / 200 = 50%
    comp_a = Company(
        ticker="COMP_A",
        name="Company A Quality",
        sector="Technology",
        financials=FinancialStatement(
            ebit=100.0,
            enterprise_value=1000.0,
            market_cap=900.0,
            net_income=70.0,
            current_assets=200.0,
            current_liabilities=100.0,
            net_fixed_assets=100.0,
            total_assets=400.0,
        )
    )

    # Company B: Very Cheap (High EY), moderate ROC
    # EBIT = 200, EV = 1000 => EY = 20%
    # Fixed = 500, NWC = 500 => Capital = 1000 => ROC = 200 / 1000 = 20%
    comp_b = Company(
        ticker="COMP_B",
        name="Company B Cheap",
        sector="Healthcare",
        financials=FinancialStatement(
            ebit=200.0,
            enterprise_value=1000.0,
            market_cap=800.0,
            net_income=140.0,
            current_assets=700.0,
            current_liabilities=200.0,
            net_fixed_assets=500.0,
            total_assets=1500.0,
        )
    )

    # Company C: Mediocre on both
    # EBIT = 30, EV = 1000 => EY = 3%
    # Fixed = 300, NWC = 300 => Capital = 600 => ROC = 30 / 600 = 5%
    comp_c = Company(
        ticker="COMP_C",
        name="Company C Mediocre",
        sector="Consumer Discretionary",
        financials=FinancialStatement(
            ebit=30.0,
            enterprise_value=1000.0,
            market_cap=950.0,
            net_income=20.0,
            current_assets=400.0,
            current_liabilities=100.0,
            net_fixed_assets=300.0,
            total_assets=800.0,
        )
    )

    return [comp_a, comp_b, comp_c]


def test_strict_magic_formula_ranking(sample_companies):
    strategy = StrictMagicFormulaStrategy()
    ranked = strategy.rank_companies(sample_companies)

    assert len(ranked) == 3
    # Both Comp A and Comp B will tie on combined rank (1+2=3), Comp C is worst (3+3=6)
    assert ranked[2].ticker == "COMP_C"
    assert ranked[2].combined_rank == 6


def test_polymorphism_strategy_swap(sample_companies):
    strict_strat = StrictMagicFormulaStrategy()
    proxy_strat = ProxyRankingStrategy()

    strict_ranked = strict_strat.rank_companies(sample_companies)
    proxy_ranked = proxy_strat.rank_companies(sample_companies)

    assert strict_strat.name.startswith("Strict")
    assert proxy_strat.name.startswith("Proxy")
    assert len(strict_ranked) == len(proxy_ranked) == 3


def test_fcf_and_momentum_strategies():
    # C1: High FCF (180 / 1000 = 18%), high ROC, negative momentum (-10%)
    c1 = Company(
        ticker="CASH_COW", name="Cash Cow", sector="Tech",
        financials=FinancialStatement(
            ebit=120.0, free_cash_flow=180.0, enterprise_value=1000.0, market_cap=950.0, net_income=100.0,
            current_assets=200.0, current_liabilities=100.0, net_fixed_assets=100.0,
            momentum_12m=-0.10,
        )
    )
    # C2: Lower FCF (50 / 1000 = 5%), higher EBIT (150), strong momentum (+45%)
    c2 = Company(
        ticker="MOMO_STAR", name="Momentum Star", sector="Tech",
        financials=FinancialStatement(
            ebit=150.0, free_cash_flow=50.0, enterprise_value=1000.0, market_cap=950.0, net_income=90.0,
            current_assets=300.0, current_liabilities=100.0, net_fixed_assets=200.0,
            momentum_12m=0.45,
        )
    )

    fcf_strat = FreeCashFlowMagicFormulaStrategy()
    fcf_ranked = fcf_strat.rank_companies([c1, c2])
    assert fcf_ranked[0].ticker == "CASH_COW"
    assert pytest.approx(fcf_ranked[0].scores.earnings_yield, 0.001) == 0.18

    mom_strat = MomentumMagicFormulaStrategy()
    mom_ranked = mom_strat.rank_companies([c1, c2])
    assert all(r.momentum_rank is not None for r in mom_ranked)
    # C2 is rank 1 on EY (15% > 12%) and rank 1 on Momentum (+45% > -10%), rank 2 on ROC -> combined 4 vs 5
    assert mom_ranked[0].ticker == "MOMO_STAR"
    assert mom_ranked[0].momentum_rank == 1
    assert mom_ranked[0].combined_rank == 4
