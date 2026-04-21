#!/usr/bin/env python3
"""Walk-forward组合回测引擎"""

from __future__ import annotations
import sys, os, time
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field
import pandas as pd
import numpy as np

from config_schema import StrategyConfig, NAME_TO_ID
from data_fetcher import (
    fetch_index_constituents, fetch_daily_batch,
    fetch_financial_batch, fetch_index_daily,
)
from factor_engine import FACTOR_CALCULATORS
from scorer import compute_strategy_score, compute_composite_score, rank_and_select


@dataclass
class Position:
    code: str
    shares: float
    entry_price: float
    entry_date: str
    peak_price: float
    weight: float


@dataclass
class Trade:
    code: str
    date: str
    direction: str
    price: float
    shares: float
    value: float
    cost: float
    reason: str


@dataclass
class DaySnapshot:
    date: str
    portfolio_value: float
    benchmark_value: float
    positions_count: int
    cash: float


class BacktestEngine:
    def __init__(self, config: StrategyConfig, verbose: bool = False):
        self.config = config
        self.verbose = verbose
        self.initial_capital = 1_000_000.0

    def run(self) -> dict:
        print("=" * 60)
        print(f"  回测引擎启动: {self.config.name}")
        print("=" * 60)

        t0 = time.time()
        self._load_data()
        print(f"\n数据加载完成 ({time.time()-t0:.1f}s)")

        t1 = time.time()
        self._simulate()
        print(f"模拟完成 ({time.time()-t1:.1f}s)")

        results = self._compute_results()
        results["elapsed_seconds"] = round(time.time() - t0, 1)
        return results

    # ============================================================
    # Phase 1: 数据加载
    # ============================================================

    def _load_data(self):
        cfg = self.config
        start_padded = str(int(cfg.backtest_start[:4]) - 1) + cfg.backtest_start[4:]

        print(f"\n[1/4] 获取{cfg.index}成分股...")
        self.constituents = fetch_index_constituents(cfg.index)
        if not self.constituents:
            raise RuntimeError(f"无法获取{cfg.index}成分股")

        print(f"[2/4] 获取日线数据 ({len(self.constituents)}只)...")
        self.daily_data = fetch_daily_batch(
            self.constituents,
            start_padded.replace("-", ""),
            cfg.backtest_end.replace("-", ""),
        )
        print(f"  有效股票: {len(self.daily_data)}只")

        needs_fin = any(NAME_TO_ID.get(n, 0) in (1, 2, 3) for n in cfg.factors)
        if needs_fin:
            print(f"[3/4] 获取财务数据...")
            self.financials = fetch_financial_batch(list(self.daily_data.keys()))
        else:
            self.financials = {}
            print("[3/4] 跳过财务数据 (策略不需要)")

        print(f"[4/4] 获取基准指数...")
        self.benchmark_daily = fetch_index_daily(
            cfg.benchmark, start_padded, cfg.backtest_end
        )

        self._build_calendar()

    def _build_calendar(self):
        cfg = self.config
        all_dates = set()
        for df in self.daily_data.values():
            all_dates.update(df["date"].tolist())
        self.trading_days = sorted(
            d for d in all_dates
            if cfg.backtest_start <= d <= cfg.backtest_end
        )

        freq = cfg.portfolio.get("rebalance_freq", "monthly")
        self.rebal_dates = []
        if freq == "monthly":
            seen_months = set()
            for d in self.trading_days:
                ym = d[:7]
                if ym not in seen_months:
                    seen_months.add(ym)
                    self.rebal_dates.append(d)
        elif freq == "biweekly":
            for i, d in enumerate(self.trading_days):
                if i % 10 == 0:
                    self.rebal_dates.append(d)
        elif freq == "weekly":
            for i, d in enumerate(self.trading_days):
                if i % 5 == 0:
                    self.rebal_dates.append(d)

        print(f"  交易日: {len(self.trading_days)} | 调仓日: {len(self.rebal_dates)}")

    # ============================================================
    # Phase 2: 模拟
    # ============================================================

    def _simulate(self):
        self.cash = self.initial_capital
        self.positions: Dict[str, Position] = {}
        self.snapshots: List[DaySnapshot] = []
        self.trades: List[Trade] = []
        self.turnover_records: List[float] = []

        rebal_set = set(self.rebal_dates)
        rebal_idx = 0

        for day_i, date in enumerate(self.trading_days):
            self._mark_to_market(date)
            self._check_exit_rules(date)

            if date in rebal_set:
                rebal_idx += 1
                if self.verbose:
                    print(f"  调仓 #{rebal_idx}: {date}")
                self._rebalance(date)

            pv = self._portfolio_value(date)
            bv = self._benchmark_value(date)
            self.snapshots.append(DaySnapshot(date, pv, bv, len(self.positions), self.cash))

    def _get_close(self, code: str, date: str) -> Optional[float]:
        df = self.daily_data.get(code)
        if df is None:
            return None
        rows = df[df["date"] <= date]
        if rows.empty:
            return None
        return float(rows.iloc[-1]["close"])

    def _mark_to_market(self, date: str):
        for pos in self.positions.values():
            price = self._get_close(pos.code, date)
            if price:
                pos.peak_price = max(pos.peak_price, price)

    def _portfolio_value(self, date: str) -> float:
        total = self.cash
        for pos in self.positions.values():
            price = self._get_close(pos.code, date)
            if price:
                total += pos.shares * price
        return total

    def _benchmark_value(self, date: str) -> float:
        if self.benchmark_daily is None:
            return 1.0
        rows = self.benchmark_daily[self.benchmark_daily["date"] <= date]
        if rows.empty:
            return 1.0
        return float(rows.iloc[-1]["close"])

    def _check_exit_rules(self, date: str):
        sl = self.config.exit_rules.get("stop_loss", -0.08)
        ts = self.config.exit_rules.get("trailing_stop", -0.10)
        to_exit = []

        for code, pos in self.positions.items():
            price = self._get_close(code, date)
            if price is None:
                continue
            pnl = price / pos.entry_price - 1
            trail = price / pos.peak_price - 1

            if pnl <= sl:
                to_exit.append((code, price, "stop_loss"))
            elif trail <= ts:
                to_exit.append((code, price, "trailing_stop"))

        for code, price, reason in to_exit:
            self._sell(code, date, price, reason)

    def _sell(self, code: str, date: str, price: float, reason: str):
        pos = self.positions.get(code)
        if not pos:
            return
        value = pos.shares * price
        commission = self.config.costs.get("commission", 0.0003)
        stamp = self.config.costs.get("stamp_tax", 0.001)
        slippage = self.config.costs.get("slippage", 0.001)
        cost = value * (commission + stamp + slippage)
        self.cash += value - cost
        self.trades.append(Trade(code, date, "SELL", price, pos.shares, value, cost, reason))
        del self.positions[code]

    def _buy(self, code: str, date: str, price: float, target_value: float, weight: float):
        commission = self.config.costs.get("commission", 0.0003)
        slippage = self.config.costs.get("slippage", 0.001)
        cost = target_value * (commission + slippage)
        if self.cash < target_value + cost:
            target_value = self.cash * 0.95
            cost = target_value * (commission + slippage)
        if target_value <= 0 or price <= 0:
            return
        shares = target_value / price
        self.cash -= target_value + cost
        self.positions[code] = Position(code, shares, price, date, price, weight)
        self.trades.append(Trade(code, date, "BUY", price, shares, target_value, cost, "rebalance"))

    def _rebalance(self, date: str):
        target = self._compute_target(date)
        if not target:
            return

        total_before = self._portfolio_value(date)
        turnover = 0.0

        # 卖出不在target中的
        for code in list(self.positions.keys()):
            if code not in target:
                price = self._get_close(code, date)
                if price:
                    turnover += self.positions[code].shares * price / total_before
                    self._sell(code, date, price, "rebalance")

        total_after = self._portfolio_value(date)

        # 买入新股 & 调整权重
        for code, weight in target.items():
            price = self._get_close(code, date)
            if not price:
                continue
            target_value = total_after * weight
            if code in self.positions:
                cur_value = self.positions[code].shares * price
                diff = target_value - cur_value
                if abs(diff) > total_after * 0.02:
                    if diff < 0:
                        sell_shares = abs(diff) / price
                        old = self.positions[code]
                        old.shares -= sell_shares
                        cost = abs(diff) * (self.config.costs.get("commission", 0.0003) + self.config.costs.get("stamp_tax", 0.001))
                        self.cash += abs(diff) - cost
                        turnover += abs(diff) / total_before
                    else:
                        cost = diff * (self.config.costs.get("commission", 0.0003) + self.config.costs.get("slippage", 0.001))
                        if self.cash >= diff + cost:
                            old = self.positions[code]
                            old.shares += diff / price
                            self.cash -= diff + cost
                            turnover += diff / total_before
            else:
                self._buy(code, date, price, target_value, weight)
                turnover += target_value / total_before

        self.turnover_records.append(turnover)

    def _compute_target(self, date: str) -> Dict[str, float]:
        cfg = self.config
        truncated = self._truncate_to_date(date)
        snapshot = self._build_snapshot(date, truncated)
        if snapshot.empty:
            return {}

        fin_flat = self._flatten_financials(date)

        strategy_scores = {}
        for name, weight in cfg.factors.items():
            gid = NAME_TO_ID.get(name)
            if gid is None:
                continue
            _, calc_fn = FACTOR_CALCULATORS[gid]
            factor_df = calc_fn(snapshot, financials=fin_flat, daily_data=truncated)
            score = compute_strategy_score(factor_df, gid)
            strategy_scores[gid] = score

        if not strategy_scores:
            return {}

        sw = {NAME_TO_ID[n]: w for n, w in cfg.factors.items() if n in NAME_TO_ID}
        composite = compute_composite_score(strategy_scores, sw)
        selected = rank_and_select(composite, cfg.top_n, cfg.min_score)
        if not selected:
            return {}

        return self._allocate_weights(selected, composite, truncated, date)

    def _truncate_to_date(self, date: str) -> Dict[str, pd.DataFrame]:
        result = {}
        for code, df in self.daily_data.items():
            cut = df[df["date"] <= date]
            if len(cut) >= 20:
                result[code] = cut
        return result

    def _build_snapshot(self, date: str, truncated: Dict[str, pd.DataFrame]) -> pd.DataFrame:
        records = []
        for code, df in truncated.items():
            last = df.iloc[-1]
            close = float(last["close"])
            fin = self.financials.get(code, {})
            latest = fin.get("latest", {}) if fin else {}
            eps = latest.get("eps")
            bvps = latest.get("bvps")
            pe = close / eps if eps and eps > 0 else np.nan
            pb = close / bvps if bvps and bvps > 0 else np.nan
            mcap = close * 1e8  # 近似

            records.append({
                "code": code,
                "close": close,
                "pe": pe,
                "pb": pb,
                "market_cap": mcap,
                "turnover_rate": float(last.get("turnover_rate", 0) or 0),
                "amount": float(last.get("amount", 0) or 0),
                "volume": float(last.get("volume", 0) or 0),
            })

        if not records:
            return pd.DataFrame()
        snap = pd.DataFrame(records).set_index("code")
        return snap

    def _flatten_financials(self, date: str) -> Dict[str, dict]:
        result = {}
        for code, fin in self.financials.items():
            if not fin or "periods" not in fin:
                continue
            best = None
            for p in fin["periods"]:
                pd_str = p.get("period", "")
                if pd_str <= date:
                    best = p
            if best:
                result[code] = best
        return result

    def _allocate_weights(
        self, codes: List[str], scores: pd.Series,
        truncated: Dict[str, pd.DataFrame], date: str,
    ) -> Dict[str, float]:
        method = self.config.portfolio.get("weighting", "equal")
        max_pos = self.config.portfolio.get("max_position", 0.10)
        n = len(codes)
        if n == 0:
            return {}

        if method == "equal":
            raw = {c: 1.0 / n for c in codes}
        elif method == "score_weighted":
            sc = scores[codes]
            sc = sc - sc.min() + 0.01
            total = sc.sum()
            raw = {c: float(sc[c]) / total for c in codes}
        elif method == "risk_parity":
            vols = {}
            for c in codes:
                df = truncated.get(c)
                if df is not None and len(df) >= 20:
                    rets = df["close"].pct_change().dropna().values[-60:]
                    vols[c] = np.std(rets) * np.sqrt(252) if len(rets) > 0 else 0.3
                else:
                    vols[c] = 0.3
            inv = {c: 1.0 / max(v, 0.01) for c, v in vols.items()}
            total = sum(inv.values())
            raw = {c: inv[c] / total for c in codes}
        else:
            raw = {c: 1.0 / n for c in codes}

        weights = {c: min(w, max_pos) for c, w in raw.items()}
        total_w = sum(weights.values())
        if total_w > 1:
            weights = {c: w / total_w for c, w in weights.items()}
        return weights

    # ============================================================
    # Phase 3: 结果分析
    # ============================================================

    def _compute_results(self) -> dict:
        if not self.snapshots:
            return {"error": "无交易数据"}

        navs = pd.Series(
            [s.portfolio_value for s in self.snapshots],
            index=[s.date for s in self.snapshots],
        )
        bench = pd.Series(
            [s.benchmark_value for s in self.snapshots],
            index=[s.date for s in self.snapshots],
        )

        nav_norm = navs / navs.iloc[0]
        bench_norm = bench / bench.iloc[0]
        rets = nav_norm.pct_change().dropna()
        bench_rets = bench_norm.pct_change().dropna()

        n_days = len(rets)
        n_years = n_days / 252

        total_ret = float(nav_norm.iloc[-1] - 1)
        ann_ret = float((1 + total_ret) ** (1 / n_years) - 1) if n_years > 0 else 0
        vol = float(rets.std() * np.sqrt(252))
        sharpe = (ann_ret - 0.025) / vol if vol > 0.001 else 0

        neg_rets = rets[rets < 0]
        down_vol = float(neg_rets.std() * np.sqrt(252)) if len(neg_rets) > 0 else vol
        sortino = (ann_ret - 0.025) / down_vol if down_vol > 0.001 else 0

        cum = (1 + rets).cumprod()
        peak = cum.cummax()
        dd = (cum - peak) / peak
        max_dd = float(dd.min())
        dd_end_idx = dd.idxmin()
        dd_start_idx = cum[:dd_end_idx].idxmax() if dd_end_idx else ""
        calmar = ann_ret / abs(max_dd) if abs(max_dd) > 0.001 else 0

        # vs benchmark
        bench_total = float(bench_norm.iloc[-1] - 1)
        bench_ann = float((1 + bench_total) ** (1 / n_years) - 1) if n_years > 0 else 0
        excess = rets - bench_rets
        excess = excess.dropna()
        tracking_error = float(excess.std() * np.sqrt(252)) if len(excess) > 0 else 0
        info_ratio = float(excess.mean() * 252 / (tracking_error + 1e-8))

        alpha, beta = 0.0, 1.0
        if len(rets) > 20 and len(bench_rets) > 20:
            common = rets.index.intersection(bench_rets.index)
            if len(common) > 20:
                r, b = rets[common].values, bench_rets[common].values
                cov_rb = np.cov(r, b)
                if cov_rb.shape == (2, 2) and cov_rb[1, 1] > 1e-12:
                    beta = float(cov_rb[0, 1] / cov_rb[1, 1])
                    alpha = float(np.mean(r) * 252 - beta * np.mean(b) * 252)

        # 月度收益矩阵
        monthly = {}
        for d, r in rets.items():
            y, m = d[:4], d[5:7]
            monthly.setdefault(y, {})[m] = monthly.get(y, {}).get(m, 0) + r

        # 换手率
        avg_turnover = float(np.mean(self.turnover_records)) if self.turnover_records else 0
        total_costs = sum(t.cost for t in self.trades)

        # 持仓分析
        pos_counts = [s.positions_count for s in self.snapshots]

        # 胜率
        buy_trades = [t for t in self.trades if t.direction == "BUY"]
        sell_trades = [t for t in self.trades if t.direction == "SELL"]
        paired_profits = []
        for st in sell_trades:
            buys = [bt for bt in buy_trades if bt.code == st.code and bt.date <= st.date]
            if buys:
                paired_profits.append(st.price / buys[-1].price - 1)
        win_rate = len([p for p in paired_profits if p > 0]) / max(len(paired_profits), 1)

        return {
            "summary": {
                "name": self.config.name,
                "index": self.config.index,
                "factors": self.config.factors,
                "top_n": self.config.top_n,
                "rebalance_freq": self.config.portfolio.get("rebalance_freq"),
                "weighting": self.config.portfolio.get("weighting"),
                "period": f"{self.config.backtest_start} ~ {self.config.backtest_end}",
                "initial_capital": self.initial_capital,
            },
            "performance": {
                "total_return": round(total_ret * 100, 2),
                "annual_return": round(ann_ret * 100, 2),
                "volatility": round(vol * 100, 2),
                "sharpe": round(sharpe, 3),
                "sortino": round(sortino, 3),
                "max_drawdown": round(max_dd * 100, 2),
                "dd_start": str(dd_start_idx),
                "dd_end": str(dd_end_idx),
                "calmar": round(calmar, 3),
                "win_rate": round(win_rate * 100, 1),
            },
            "vs_benchmark": {
                "benchmark_return": round(bench_total * 100, 2),
                "benchmark_annual": round(bench_ann * 100, 2),
                "alpha": round(alpha * 100, 2),
                "beta": round(beta, 3),
                "info_ratio": round(info_ratio, 3),
                "tracking_error": round(tracking_error * 100, 2),
                "excess_annual": round((ann_ret - bench_ann) * 100, 2),
            },
            "turnover": {
                "avg_turnover": round(avg_turnover * 100, 1),
                "total_costs": round(total_costs, 0),
                "cost_drag_pct": round(total_costs / self.initial_capital * 100, 2),
                "total_trades": len(self.trades),
            },
            "holdings": {
                "avg_positions": round(np.mean(pos_counts), 1) if pos_counts else 0,
                "max_positions": max(pos_counts) if pos_counts else 0,
                "min_positions": min(pos_counts) if pos_counts else 0,
            },
            "monthly_matrix": monthly,
            "trades": [
                {"code": t.code, "date": t.date, "dir": t.direction,
                 "price": round(t.price, 2), "value": round(t.value, 0),
                 "reason": t.reason}
                for t in self.trades
            ] if self.verbose else [],
            "nav_series": {s.date: round(s.portfolio_value, 0) for s in self.snapshots[::5]},
        }
