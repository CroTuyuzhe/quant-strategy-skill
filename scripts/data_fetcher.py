#!/usr/bin/env python3
"""数据获取层：akshare + pickle缓存"""

from __future__ import annotations
import os, pickle, time, sys
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Literal
import pandas as pd
import numpy as np

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cache")

# ============================================================
# 缓存基础设施
# ============================================================

def _cache_path(namespace: str, key: str) -> str:
    d = os.path.join(CACHE_DIR, namespace)
    os.makedirs(d, exist_ok=True)
    safe_key = key.replace("/", "_").replace("\\", "_")
    return os.path.join(d, f"{safe_key}.pkl")


def _cache_get(namespace: str, key: str, max_age_hours: float = 24.0):
    path = _cache_path(namespace, key)
    if not os.path.exists(path):
        return None
    age_hours = (time.time() - os.path.getmtime(path)) / 3600
    if age_hours > max_age_hours:
        return None
    try:
        with open(path, "rb") as f:
            return pickle.load(f)
    except Exception:
        return None


def _cache_set(namespace: str, key: str, data):
    path = _cache_path(namespace, key)
    with open(path, "wb") as f:
        pickle.dump(data, f, protocol=pickle.HIGHEST_PROTOCOL)


# ============================================================
# 指数成分股
# ============================================================

def fetch_index_constituents(index: Literal["hs300", "zz500"]) -> List[str]:
    """获取指数成分股代码列表，缓存7天"""
    cache_key = index
    cached = _cache_get("constituents", cache_key, max_age_hours=168)
    if cached is not None:
        return cached

    import akshare as ak
    symbol = "000300" if index == "hs300" else "000905"
    try:
        df = ak.index_stock_cons(symbol=symbol)
        codes = df["品种代码"].astype(str).str.zfill(6).tolist()
        _cache_set("constituents", cache_key, codes)
        print(f"[OK] {index}成分股: {len(codes)}只")
        return codes
    except Exception as e:
        print(f"[ERROR] 获取{index}成分股失败: {e}", file=sys.stderr)
        return []


# ============================================================
# 日线数据
# ============================================================

def fetch_daily_data(
    code: str,
    start_date: str,
    end_date: str,
    force_refresh: bool = False,
) -> Optional[pd.DataFrame]:
    """获取单只股票日线(前复权)，缓存24h"""
    cache_key = f"{code}_{start_date}_{end_date}"
    if not force_refresh:
        cached = _cache_get("daily", cache_key, max_age_hours=24)
        if cached is not None:
            return cached

    import akshare as ak
    prefix = "sh" if code.startswith(("6", "9")) else "sz"
    try:
        df = ak.stock_zh_a_daily(
            symbol=f"{prefix}{code}",
            start_date=start_date.replace("-", ""),
            end_date=end_date.replace("-", ""),
            adjust="qfq",
        )
        if df is None or df.empty:
            return None
        df = df.rename(columns={
            "date": "date", "open": "open", "close": "close",
            "high": "high", "low": "low", "volume": "volume",
        })
        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
        if "outstanding_share" in df.columns:
            df["turnover_rate"] = df["volume"] / df["outstanding_share"] * 100
        else:
            df["turnover_rate"] = 0.0
        if "amount" not in df.columns:
            df["amount"] = df["close"] * df["volume"]
        df["pct_chg"] = df["close"].pct_change() * 100
        df = df.reset_index(drop=True)
        _cache_set("daily", cache_key, df)
        return df
    except Exception:
        return None


def fetch_daily_batch(
    codes: List[str],
    start_date: str,
    end_date: str,
    min_rows: int = 60,
) -> Dict[str, pd.DataFrame]:
    """批量获取日线，带进度显示和速率控制"""
    result = {}
    total = len(codes)
    cached_count = 0
    fetched_count = 0

    for i, code in enumerate(codes):
        cache_key = f"{code}_{start_date}_{end_date}"
        cached = _cache_get("daily", cache_key, max_age_hours=24)

        if cached is not None:
            if len(cached) >= min_rows:
                result[code] = cached
            cached_count += 1
        else:
            df = fetch_daily_data(code, start_date, end_date)
            if df is not None and len(df) >= min_rows:
                result[code] = df
            fetched_count += 1
            time.sleep(0.3)

        if (i + 1) % 50 == 0 or i == total - 1:
            print(f"  日线进度: {i+1}/{total} (缓存{cached_count}, API{fetched_count}, 有效{len(result)})")

    return result


# ============================================================
# 财务数据
# ============================================================

def fetch_financial_data(code: str) -> Optional[dict]:
    """获取单只财务摘要(同花顺)，缓存72h"""
    cached = _cache_get("financial", code, max_age_hours=72)
    if cached is not None:
        return cached

    import akshare as ak
    try:
        df = ak.stock_financial_abstract_ths(symbol=code)
        if df is None or df.empty:
            return None
        result = _parse_financial(df)
        if result:
            _cache_set("financial", code, result)
        return result
    except Exception:
        return None


def _parse_financial(df: pd.DataFrame) -> Optional[dict]:
    """解析财务摘要为标准化dict"""
    if df.empty:
        return None
    recent = df.tail(8)
    result = {"periods": []}

    for _, row in recent.iterrows():
        period = str(row.get("报告期", ""))
        entry = {"period": period}
        for field, key in [
            ("净利润", "net_profit"),
            ("营业总收入", "revenue"),
            ("基本每股收益", "eps"),
            ("每股净资产", "bvps"),
            ("净资产收益率", "roe"),
            ("销售毛利率", "gross_margin"),
            ("销售净利率", "net_margin"),
            ("资产负债率", "debt_ratio"),
            ("每股经营现金流", "cfo_per_share"),
            ("净利润同比增长率", "profit_growth"),
            ("营业总收入同比增长率", "rev_growth"),
        ]:
            val = row.get(field)
            entry[key] = _parse_fin_value(val)
        result["periods"].append(entry)

    if result["periods"]:
        result["latest"] = result["periods"][-1]
    return result


def _parse_fin_value(val) -> Optional[float]:
    """解析财务数值（处理'亿'、'%'等）"""
    if val is None or val is False or (isinstance(val, float) and np.isnan(val)):
        return None
    s = str(val).strip()
    if not s or s in ("False", "--", "nan"):
        return None
    multiplier = 1.0
    if s.endswith("亿"):
        s = s[:-1]
        multiplier = 1e8
    elif s.endswith("万"):
        s = s[:-1]
        multiplier = 1e4
    if s.endswith("%"):
        s = s[:-1]
        try:
            return float(s)
        except ValueError:
            return None
    try:
        return float(s) * multiplier
    except ValueError:
        return None


def fetch_financial_batch(codes: List[str]) -> Dict[str, dict]:
    """批量获取财务数据"""
    result = {}
    total = len(codes)
    cached_count = 0

    for i, code in enumerate(codes):
        cached = _cache_get("financial", code, max_age_hours=72)
        if cached is not None:
            result[code] = cached
            cached_count += 1
        else:
            data = fetch_financial_data(code)
            if data:
                result[code] = data
            time.sleep(0.5)

        if (i + 1) % 50 == 0 or i == total - 1:
            print(f"  财务进度: {i+1}/{total} (缓存{cached_count}, 有效{len(result)})")

    return result


# ============================================================
# 基准指数
# ============================================================

def fetch_index_daily(
    symbol: str,
    start_date: str,
    end_date: str,
) -> Optional[pd.DataFrame]:
    """获取指数日线，缓存24h"""
    cache_key = f"idx_{symbol}_{start_date}_{end_date}"
    cached = _cache_get("index", cache_key, max_age_hours=24)
    if cached is not None:
        return cached

    import akshare as ak
    try:
        df = ak.stock_zh_index_daily_em(symbol=f"sh{symbol}")
        if df is None or df.empty:
            return None
        df = df.rename(columns={
            "date": "date", "open": "open", "close": "close",
            "high": "high", "low": "low", "volume": "volume",
        })
        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
        df = df[(df["date"] >= start_date) & (df["date"] <= end_date)]
        df = df.reset_index(drop=True)
        _cache_set("index", cache_key, df)
        print(f"[OK] 指数{symbol}: {len(df)}条日线")
        return df
    except Exception as e:
        print(f"[WARN] akshare指数失败，尝试腾讯API: {e}", file=sys.stderr)
        return _fetch_index_tencent(symbol, start_date, end_date)


def _fetch_index_tencent(symbol: str, start_date: str, end_date: str) -> Optional[pd.DataFrame]:
    """腾讯API备用"""
    import urllib.request, ssl, json as _json
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh{symbol},day,,,1000,qfq"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
            text = resp.read().decode("utf-8", errors="replace")
        data = _json.loads(text)
        klines = data.get("data", {}).get(f"sh{symbol}", {}).get("day", [])
        if not klines:
            return None
        records = []
        for k in klines:
            if len(k) >= 6:
                records.append({
                    "date": k[0],
                    "open": float(k[1]),
                    "close": float(k[2]),
                    "high": float(k[3]),
                    "low": float(k[4]),
                    "volume": float(k[5]),
                })
        df = pd.DataFrame(records)
        df = df[(df["date"] >= start_date) & (df["date"] <= end_date)]
        return df.reset_index(drop=True)
    except Exception:
        return None


# ============================================================
# 缓存管理
# ============================================================

def clear_cache(namespace: Optional[str] = None) -> int:
    count = 0
    if namespace:
        d = os.path.join(CACHE_DIR, namespace)
        if os.path.exists(d):
            for f in os.listdir(d):
                os.remove(os.path.join(d, f))
                count += 1
    else:
        for ns in os.listdir(CACHE_DIR):
            ns_path = os.path.join(CACHE_DIR, ns)
            if os.path.isdir(ns_path):
                for f in os.listdir(ns_path):
                    os.remove(os.path.join(ns_path, f))
                    count += 1
    return count


def cache_stats() -> dict:
    stats = {}
    if not os.path.exists(CACHE_DIR):
        return stats
    for ns in os.listdir(CACHE_DIR):
        ns_path = os.path.join(CACHE_DIR, ns)
        if os.path.isdir(ns_path):
            files = os.listdir(ns_path)
            total_size = sum(os.path.getsize(os.path.join(ns_path, f)) for f in files)
            stats[ns] = {"files": len(files), "size_mb": round(total_size / 1e6, 1)}
    return stats
