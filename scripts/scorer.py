#!/usr/bin/env python3
"""ICIR加权 + 综合评分 (从screener scorer.py迁移并扩展组7-8)"""

from __future__ import annotations
import pandas as pd
import numpy as np
from typing import Dict, List, Optional

DEFAULT_STRATEGY_WEIGHTS = {
    1: {"EP": 0.25, "BP": 0.20, "PS_inv": 0.15, "PEG_inv": 0.15, "DY": 0.15, "PE_cross_rank": 0.10},
    2: {"rev_growth": 0.25, "profit_growth": 0.30, "consistency": 0.25, "earn_accel": 0.20},
    3: {"ROE": 0.30, "debt_score": 0.25, "cashflow_quality": 0.25, "gross_margin": 0.20},
    4: {"mom_3m_skip1": 0.25, "mom_6m_skip1": 0.25, "mom_12m_skip1": 0.15,
        "trend_strength": 0.20, "vol_momentum": 0.15},
    5: {"vol_60d": 0.20, "downside_dev": 0.20, "sortino_proxy": 0.15,
        "VaR_5pct": 0.15, "skewness": 0.15, "vol_pct_rank": 0.15},
    6: {"turnover_log": 0.20, "volume_burst": 0.20, "price_position": 0.15,
        "short_reversal": 0.20, "amount_rank": 0.25},
    7: {"rsi_reversal": 0.35, "bollinger_deviation": 0.35, "mean_reversion": 0.30},
    8: {"macd_momentum": 0.35, "obv_trend": 0.35, "volatility_regime": 0.30},
}


def compute_factor_icir(factor_series: pd.Series, min_periods: int = 30) -> float:
    s = factor_series.dropna()
    if len(s) < min_periods:
        return 0.0
    cv = abs(s.mean()) / (s.std() + 1e-8)
    pct_extreme = (s.abs() > 2).sum() / len(s)
    return float(np.clip(cv * 0.5 + pct_extreme * 0.5, 0, 2.0))


def compute_strategy_score(factor_df: pd.DataFrame, strategy_id: int) -> pd.Series:
    if factor_df.empty or factor_df.shape[1] == 0:
        return pd.Series(0.0, index=factor_df.index)

    icir_dict = {col: compute_factor_icir(factor_df[col]) for col in factor_df.columns}
    effective = [c for c, v in icir_dict.items() if v >= 0.3]

    if not effective:
        dw = DEFAULT_STRATEGY_WEIGHTS.get(strategy_id, {})
        avail = [c for c in dw if c in factor_df.columns]
        if not avail:
            avail = factor_df.columns.tolist()
        total = sum(dw.get(c, 1 / len(avail)) for c in avail)
        weights = {c: dw.get(c, 1 / len(avail)) / total for c in avail}
    else:
        total = sum(icir_dict[c] for c in effective)
        weights = {c: icir_dict[c] / total if total > 1e-8 else 1 / len(effective) for c in effective}

    score = pd.Series(0.0, index=factor_df.index)
    for col, w in weights.items():
        if col in factor_df.columns:
            score += w * factor_df[col].fillna(0)
    return score


def compute_interaction_terms(strategy_scores: Dict[int, pd.Series]) -> pd.Series:
    if not strategy_scores:
        return pd.Series(dtype=float)
    idx = list(strategy_scores.values())[0].index
    result = pd.Series(0.0, index=idx)
    pairs = [(4, 5, 0.15), (2, 3, 0.10), (1, 6, 0.10), (1, 7, 0.08)]
    for a, b, w in pairs:
        if a in strategy_scores and b in strategy_scores:
            result += w * strategy_scores[a] * strategy_scores[b]
    return result


def compute_composite_score(
    strategy_scores: Dict[int, pd.Series],
    strategy_weights: Optional[Dict[int, float]] = None,
) -> pd.Series:
    if not strategy_scores:
        return pd.Series(dtype=float)
    if strategy_weights is None:
        n = len(strategy_scores)
        strategy_weights = {sid: 1.0 / n for sid in strategy_scores}
    idx = list(strategy_scores.values())[0].index
    composite = pd.Series(0.0, index=idx)
    for sid, score in strategy_scores.items():
        composite += strategy_weights.get(sid, 0) * score.fillna(0)
    interaction = compute_interaction_terms(strategy_scores)
    if len(interaction) > 0:
        composite += interaction
    if composite.std() > 1e-8:
        composite = (composite - composite.mean()) / composite.std()
    return composite


def rank_and_select(
    composite_scores: pd.Series,
    top_n: int,
    min_score: Optional[float] = None,
) -> List[str]:
    ranked = composite_scores.sort_values(ascending=False)
    if min_score is not None:
        ranked = ranked[ranked >= min_score]
    return ranked.head(top_n).index.tolist()
