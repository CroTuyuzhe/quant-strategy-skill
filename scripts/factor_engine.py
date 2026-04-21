#!/usr/bin/env python3
"""合并30因子引擎 (8个策略组)

组1-6: 从 quant-stock-screener/scripts/factor_engine.py 迁移
组7-8: 从 cn-stock-quant/scripts/quant_analysis.py 提取并向量化
"""

from __future__ import annotations
import pandas as pd
import numpy as np
from typing import Dict, Optional


# ============================================================
# 通用工具
# ============================================================

def zscore_neutralize(series: pd.Series, winsorize_pct: float = 0.025) -> pd.Series:
    s = series.copy().astype(float)
    if winsorize_pct > 0 and s.notna().sum() > 10:
        lo, hi = s.quantile(winsorize_pct), s.quantile(1 - winsorize_pct)
        s = s.clip(lo, hi)
    if s.std() > 1e-8:
        s = (s - s.mean()) / s.std()
    return s.clip(-3, 3).fillna(0)


def safe_div(a, b):
    return a / b.replace(0, np.nan)


def _calc_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss
    return 100 - 100 / (1 + rs)


def _skewness(x: np.ndarray) -> float:
    n = len(x)
    if n < 3:
        return 0.0
    mean = np.mean(x)
    std = np.std(x, ddof=1)
    if std < 1e-12:
        return 0.0
    return float(np.mean(((x - mean) / std) ** 3))


# ============================================================
# 组1: 低估值 (6因子)
# ============================================================

def calc_valuation_factors(
    df: pd.DataFrame,
    financials: Optional[Dict[str, dict]] = None,
    daily_data: Optional[Dict[str, pd.DataFrame]] = None,
) -> pd.DataFrame:
    result = pd.DataFrame(index=df.index)
    pe = pd.to_numeric(df.get("pe", pd.Series(dtype=float, index=df.index)), errors="coerce")
    pb = pd.to_numeric(df.get("pb", pd.Series(dtype=float, index=df.index)), errors="coerce")
    mcap = pd.to_numeric(df.get("market_cap", pd.Series(dtype=float, index=df.index)), errors="coerce")

    result["EP"] = safe_div(1.0, pe)
    result["BP"] = safe_div(1.0, pb)

    revenues, pegs, dys = [], [], []
    for code in df.index:
        fin = (financials or {}).get(code, {})
        rev = fin.get("revenue", 0) or 0
        revenues.append(rev)
        eps_g = fin.get("eps_growth") or fin.get("profit_growth") or 0
        stock_pe = pe.get(code, np.nan) if code in pe.index else np.nan
        if not pd.isna(stock_pe) and stock_pe > 0 and eps_g > 0:
            pegs.append(eps_g / stock_pe)
        else:
            pegs.append(0)
        dps = fin.get("dividend_per_share", 0) or 0
        close_p = float(df.loc[code].get("close", 0) or 0)
        dys.append(dps / close_p * 100 if close_p > 0 and dps > 0 else 0)

    rev_s = pd.Series(revenues, index=df.index)
    result["PS_inv"] = safe_div(rev_s.replace(0, np.nan), mcap) if mcap.notna().sum() > 0 else pd.Series(0, index=df.index)
    result["PEG_inv"] = pd.Series(pegs, index=df.index)
    result["DY"] = pd.Series(dys, index=df.index)

    if pe.notna().sum() > 20:
        pe_rank = pe.rank(pct=True, na_option="keep")
        result["PE_cross_rank"] = -(pe_rank - 0.5)
    else:
        result["PE_cross_rank"] = pd.Series(0, index=df.index)

    for col in result.columns:
        result[col] = zscore_neutralize(result[col])
    return result


# ============================================================
# 组2: 成长性 (4因子)
# ============================================================

def calc_growth_factors(
    df: pd.DataFrame,
    financials: Optional[Dict[str, dict]] = None,
    daily_data: Optional[Dict[str, pd.DataFrame]] = None,
) -> pd.DataFrame:
    result = pd.DataFrame(index=df.index)
    rgs, pgs, cons, accs = [], [], [], []

    for code in df.index:
        fin = (financials or {}).get(code, {})
        rg = fin.get("rev_growth", 0) or 0
        pg = fin.get("profit_growth", 0) or 0
        rgs.append(rg)
        pgs.append(pg)
        cons.append(1.0 if rg > 0 and pg > 0 else (0.5 if rg > 0 or pg > 0 else 0))
        accs.append(1.0 if pg > rg else 0)

    result["rev_growth"] = pd.Series(rgs, index=df.index)
    result["profit_growth"] = pd.Series(pgs, index=df.index)
    result["consistency"] = pd.Series(cons, index=df.index)
    result["earn_accel"] = pd.Series(accs, index=df.index)

    for col in result.columns:
        result[col] = zscore_neutralize(result[col])
    return result


# ============================================================
# 组3: 质量型 (4因子)
# ============================================================

def calc_quality_factors(
    df: pd.DataFrame,
    financials: Optional[Dict[str, dict]] = None,
    daily_data: Optional[Dict[str, pd.DataFrame]] = None,
) -> pd.DataFrame:
    result = pd.DataFrame(index=df.index)
    roes, debts, cfs, gms = [], [], [], []

    for code in df.index:
        fin = (financials or {}).get(code, {})
        roes.append(fin.get("roe", 0) or 0)
        debts.append(-(fin.get("debt_ratio", 50) or 50))
        cfo = fin.get("cfo_per_share") or fin.get("cfo", 0) or 0
        np_ = fin.get("net_profit", 0) or 0
        if abs(np_) > 1e6:
            cfs.append(min(max(cfo / np_, -2), 3))
        else:
            cfs.append(0)
        gms.append(fin.get("gross_margin", 0) or 0)

    result["ROE"] = pd.Series(roes, index=df.index)
    result["debt_score"] = pd.Series(debts, index=df.index)
    result["cashflow_quality"] = pd.Series(cfs, index=df.index)
    result["gross_margin"] = pd.Series(gms, index=df.index)

    for col in result.columns:
        result[col] = zscore_neutralize(result[col])
    return result


# ============================================================
# 组4: 动量 (5因子)
# ============================================================

def calc_momentum_factors(
    df: pd.DataFrame,
    financials: Optional[Dict[str, dict]] = None,
    daily_data: Optional[Dict[str, pd.DataFrame]] = None,
) -> pd.DataFrame:
    result = pd.DataFrame(index=df.index)
    m3s, m6s, m12s, trends, vms = [], [], [], [], []

    for code in df.index:
        hist = (daily_data or {}).get(code)
        if hist is None or len(hist) < 20:
            m3s.append(0); m6s.append(0); m12s.append(0)
            trends.append(0); vms.append(0)
            continue

        close = hist["close"].values.astype(float)
        n = len(close)

        m3s.append((close[-20] / close[-60] - 1) * 100 if n >= 60 else 0)
        m6s.append((close[-20] / close[-120] - 1) * 100 if n >= 120 else 0)
        m12s.append((close[-20] / close[-240] - 1) * 100 if n >= 240 else 0)

        ma20 = np.mean(close[-20:])
        ma60 = np.mean(close[-60:]) if n >= 60 else np.mean(close)
        trends.append((ma20 - ma60) / ma60 * 100 if ma60 > 0 else 0)

        if "volume" in hist.columns and n >= 20:
            vol = hist["volume"].values.astype(float)
            vr = np.mean(vol[-5:]) / np.mean(vol[-20:]) if np.mean(vol[-20:]) > 0 else 1
            ps = np.sign(close[-1] / close[-5] - 1) if n >= 5 else 0
            vms.append(vr * ps)
        else:
            vms.append(0)

    result["mom_3m_skip1"] = pd.Series(m3s, index=df.index)
    result["mom_6m_skip1"] = pd.Series(m6s, index=df.index)
    result["mom_12m_skip1"] = pd.Series(m12s, index=df.index)
    result["trend_strength"] = pd.Series(trends, index=df.index)
    result["vol_momentum"] = pd.Series(vms, index=df.index)

    for col in result.columns:
        result[col] = zscore_neutralize(result[col])
    return result


# ============================================================
# 组5: 低波动 (6因子)
# ============================================================

def calc_lowvol_factors(
    df: pd.DataFrame,
    financials: Optional[Dict[str, dict]] = None,
    daily_data: Optional[Dict[str, pd.DataFrame]] = None,
) -> pd.DataFrame:
    result = pd.DataFrame(index=df.index)
    vols, dds, srs, v5s, sks = [], [], [], [], []
    raw_vols = {}

    for code in df.index:
        hist = (daily_data or {}).get(code)
        if hist is None or len(hist) < 20:
            vols.append(0); dds.append(0); srs.append(0)
            v5s.append(0); sks.append(0); raw_vols[code] = 0
            continue

        close = hist["close"].values.astype(float)
        rets = np.diff(np.log(close))
        n = len(rets)
        lb = min(n, 60)

        vol = np.std(rets[-lb:]) * np.sqrt(252) * 100
        vols.append(-vol)
        raw_vols[code] = vol

        neg = rets[rets < 0]
        dd = np.std(neg[-min(len(neg), 60):]) * np.sqrt(252) * 100 if len(neg) >= 10 else vol * 0.6
        dds.append(-dd)

        mr = np.mean(rets[-lb:]) * 252 * 100
        srs.append(min(max(mr / dd, -3), 3) if dd > 0.1 else 0)
        v5s.append(-abs(np.percentile(rets[-lb:], 5) * 100) if lb >= 20 else 0)
        sks.append(-_skewness(rets[-lb:]) if lb >= 30 else 0)

    vol_s = pd.Series(raw_vols)
    if vol_s.notna().sum() > 20:
        vr = vol_s.rank(pct=True, na_option="keep")
        vol_pct = (-(vr - 0.5)).tolist()
    else:
        vol_pct = [0.0] * len(df)

    result["vol_60d"] = pd.Series(vols, index=df.index)
    result["downside_dev"] = pd.Series(dds, index=df.index)
    result["sortino_proxy"] = pd.Series(srs, index=df.index)
    result["VaR_5pct"] = pd.Series(v5s, index=df.index)
    result["skewness"] = pd.Series(sks, index=df.index)
    result["vol_pct_rank"] = pd.Series(vol_pct, index=df.index)

    for col in result.columns:
        result[col] = zscore_neutralize(result[col])
    return result


# ============================================================
# 组6: 情绪 (5因子)
# ============================================================

def calc_sentiment_factors(
    df: pd.DataFrame,
    financials: Optional[Dict[str, dict]] = None,
    daily_data: Optional[Dict[str, pd.DataFrame]] = None,
) -> pd.DataFrame:
    result = pd.DataFrame(index=df.index)

    turnover = pd.to_numeric(df.get("turnover_rate", pd.Series(dtype=float, index=df.index)), errors="coerce")
    result["turnover_log"] = np.log1p(turnover.clip(0, 50).fillna(0))

    amount = pd.to_numeric(df.get("amount", pd.Series(dtype=float, index=df.index)), errors="coerce")
    result["amount_rank"] = np.log1p(amount.fillna(0)).rank(pct=True) if amount.notna().sum() > 10 else pd.Series(0.5, index=df.index)

    pps, revs, vbs = [], [], []
    for code in df.index:
        hist = (daily_data or {}).get(code)
        if hist is not None and len(hist) >= 20:
            close = hist["close"].values.astype(float)
            h20, l20 = np.max(close[-20:]), np.min(close[-20:])
            pps.append((close[-1] - l20) / (h20 - l20) if h20 > l20 else 0.5)
            revs.append(-(close[-1] / close[-5] - 1) * 100 if len(close) >= 5 else 0)
            if "volume" in hist.columns and len(hist) >= 20:
                vol = hist["volume"].values.astype(float)
                vbs.append(np.log1p(np.mean(vol[-5:]) / np.mean(vol[-20:])) if np.mean(vol[-20:]) > 0 else 0)
            else:
                vbs.append(0)
        else:
            pps.append(0.5); revs.append(0); vbs.append(0)

    result["price_position"] = pd.Series(pps, index=df.index)
    result["short_reversal"] = pd.Series(revs, index=df.index)
    result["volume_burst"] = pd.Series(vbs, index=df.index)

    for col in result.columns:
        result[col] = zscore_neutralize(result[col])
    return result


# ============================================================
# 组7: 技术反转 (3因子) — 新增，源自cn-stock-quant
# ============================================================

def calc_technical_reversal_factors(
    df: pd.DataFrame,
    financials: Optional[Dict[str, dict]] = None,
    daily_data: Optional[Dict[str, pd.DataFrame]] = None,
) -> pd.DataFrame:
    result = pd.DataFrame(index=df.index)
    rsis, bolls, mrs = [], [], []

    for code in df.index:
        hist = (daily_data or {}).get(code)
        if hist is None or len(hist) < 20:
            rsis.append(0); bolls.append(0); mrs.append(0)
            continue

        close = pd.Series(hist["close"].values.astype(float))

        rsi14 = _calc_rsi(close, 14)
        rsi_val = rsi14.iloc[-1]
        rsis.append(float((50 - rsi_val) / 50) if not pd.isna(rsi_val) else 0)

        ma20 = close.rolling(20).mean()
        std20 = close.rolling(20).std()
        upper = ma20 + 2 * std20
        lower = ma20 - 2 * std20
        bw = (upper - lower).replace(0, np.nan)
        boll_val = ((ma20 - close) / bw).iloc[-1]
        bolls.append(float(boll_val) if not pd.isna(boll_val) else 0)

        ma5 = close.rolling(5).mean()
        mr_val = ((ma20 - ma5) / ma20).iloc[-1]
        mrs.append(float(mr_val) if not pd.isna(mr_val) else 0)

    result["rsi_reversal"] = pd.Series(rsis, index=df.index)
    result["bollinger_deviation"] = pd.Series(bolls, index=df.index)
    result["mean_reversion"] = pd.Series(mrs, index=df.index)

    for col in result.columns:
        result[col] = zscore_neutralize(result[col])
    return result


# ============================================================
# 组8: 技术量能 (3因子) — 新增，源自cn-stock-quant
# ============================================================

def calc_technical_volume_factors(
    df: pd.DataFrame,
    financials: Optional[Dict[str, dict]] = None,
    daily_data: Optional[Dict[str, pd.DataFrame]] = None,
) -> pd.DataFrame:
    result = pd.DataFrame(index=df.index)
    macds, obvs, vols = [], [], []

    for code in df.index:
        hist = (daily_data or {}).get(code)
        if hist is None or len(hist) < 26:
            macds.append(0); obvs.append(0); vols.append(0)
            continue

        close = pd.Series(hist["close"].values.astype(float))
        volume = pd.Series(hist["volume"].values.astype(float)) if "volume" in hist.columns else pd.Series(np.ones(len(close)))
        high = pd.Series(hist["high"].values.astype(float)) if "high" in hist.columns else close
        low = pd.Series(hist["low"].values.astype(float)) if "low" in hist.columns else close

        # MACD动量 = histogram / ATR14
        ema12 = close.ewm(span=12).mean()
        ema26 = close.ewm(span=26).mean()
        dif = ema12 - ema26
        dea = dif.ewm(span=9).mean()
        macd_hist = (dif - dea) * 2
        tr = pd.concat([high - low, (high - close.shift()).abs(), (low - close.shift()).abs()], axis=1).max(axis=1)
        atr14 = tr.rolling(14).mean().replace(0, np.nan)
        macd_val = (macd_hist / atr14).clip(-3, 3).iloc[-1]
        macds.append(float(macd_val) if not pd.isna(macd_val) else 0)

        # OBV趋势
        obv = (np.sign(close.diff()) * volume).cumsum()
        obv_ma = obv.rolling(20).mean()
        obv_std = obv.rolling(20).std().replace(0, np.nan)
        obv_val = ((obv - obv_ma) / obv_std).clip(-3, 3).iloc[-1]
        obvs.append(float(obv_val) if not pd.isna(obv_val) else 0)

        # 波动率体制 = 1 - short_vol/long_vol
        vs = close.pct_change().rolling(10).std()
        vl = close.pct_change().rolling(60).std().replace(0, np.nan)
        vr_val = (1 - vs / vl).clip(-2, 2).iloc[-1]
        vols.append(float(vr_val) if not pd.isna(vr_val) else 0)

    result["macd_momentum"] = pd.Series(macds, index=df.index)
    result["obv_trend"] = pd.Series(obvs, index=df.index)
    result["volatility_regime"] = pd.Series(vols, index=df.index)

    for col in result.columns:
        result[col] = zscore_neutralize(result[col])
    return result


# ============================================================
# 注册表
# ============================================================

FACTOR_CALCULATORS = {
    1: ("低估值", calc_valuation_factors),
    2: ("成长性", calc_growth_factors),
    3: ("质量型", calc_quality_factors),
    4: ("动量", calc_momentum_factors),
    5: ("低波动", calc_lowvol_factors),
    6: ("情绪", calc_sentiment_factors),
    7: ("技术反转", calc_technical_reversal_factors),
    8: ("技术量能", calc_technical_volume_factors),
}

NAME_TO_ID = {name: gid for gid, (name, _) in FACTOR_CALCULATORS.items()}
