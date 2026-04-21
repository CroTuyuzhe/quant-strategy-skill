#!/usr/bin/env python3
"""策略配置定义与校验"""

from __future__ import annotations
import json, os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

STRATEGY_GROUPS = {
    1: "低估值",
    2: "成长性",
    3: "质量型",
    4: "动量",
    5: "低波动",
    6: "情绪",
    7: "技术反转",
    8: "技术量能",
}

NAME_TO_ID = {name: gid for gid, name in STRATEGY_GROUPS.items()}
VALID_NAMES = set(STRATEGY_GROUPS.values())


@dataclass
class StrategyConfig:
    name: str
    index: str = "hs300"
    factors: Dict[str, float] = field(default_factory=lambda: {"低估值": 0.4, "动量": 0.3, "质量型": 0.3})
    top_n: int = 20
    min_score: Optional[float] = None
    exit_rules: Dict = field(default_factory=lambda: {
        "stop_loss": -0.08,
        "trailing_stop": -0.10,
        "rank_drop": 50,
    })
    portfolio: Dict = field(default_factory=lambda: {
        "weighting": "equal",
        "max_position": 0.10,
        "rebalance_freq": "monthly",
    })
    costs: Dict = field(default_factory=lambda: {
        "commission": 0.0003,
        "slippage": 0.001,
        "stamp_tax": 0.001,
    })
    backtest_start: str = "2022-01-01"
    backtest_end: str = "2025-12-31"
    benchmark: str = "000300"

    def validate(self) -> List[str]:
        errors = []
        if self.index not in ("hs300", "zz500"):
            errors.append(f"index必须为hs300或zz500, 当前: {self.index}")
        for name in self.factors:
            if name not in VALID_NAMES:
                errors.append(f"未知因子组: {name}, 可选: {VALID_NAMES}")
        wsum = sum(self.factors.values())
        if abs(wsum - 1.0) > 0.05:
            errors.append(f"因子权重之和应为1.0, 当前: {wsum:.2f}")
        if not 2 <= self.top_n <= 100:
            errors.append(f"top_n应在2-100之间, 当前: {self.top_n}")
        if self.backtest_start >= self.backtest_end:
            errors.append("backtest_start必须早于backtest_end")
        mp = self.portfolio.get("max_position", 0.1)
        if not 0.01 <= mp <= 1.0:
            errors.append(f"max_position应在0.01-1.0之间, 当前: {mp}")
        sl = self.exit_rules.get("stop_loss", -0.08)
        if sl >= 0:
            errors.append("stop_loss应为负数")
        ts = self.exit_rules.get("trailing_stop", -0.10)
        if ts >= 0:
            errors.append("trailing_stop应为负数")
        return errors

    def to_json(self, path: str) -> None:
        d = {
            "name": self.name,
            "index": self.index,
            "factors": self.factors,
            "top_n": self.top_n,
            "min_score": self.min_score,
            "exit_rules": self.exit_rules,
            "portfolio": self.portfolio,
            "costs": self.costs,
            "backtest_start": self.backtest_start,
            "backtest_end": self.backtest_end,
            "benchmark": self.benchmark,
        }
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)

    @classmethod
    def from_json(cls, path: str) -> "StrategyConfig":
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        return cls(
            name=d["name"],
            index=d.get("index", "hs300"),
            factors=d.get("factors", {}),
            top_n=d.get("top_n", 20),
            min_score=d.get("min_score"),
            exit_rules=d.get("exit_rules", {"stop_loss": -0.08, "trailing_stop": -0.10, "rank_drop": 50}),
            portfolio=d.get("portfolio", {"weighting": "equal", "max_position": 0.10, "rebalance_freq": "monthly"}),
            costs=d.get("costs", {"commission": 0.0003, "slippage": 0.001, "stamp_tax": 0.001}),
            backtest_start=d.get("backtest_start", "2022-01-01"),
            backtest_end=d.get("backtest_end", "2025-12-31"),
            benchmark=d.get("benchmark", "000300"),
        )

    @classmethod
    def from_cli_args(cls, args) -> "StrategyConfig":
        factors = {}
        for pair in args.factors.split(","):
            pair = pair.strip()
            if ":" in pair:
                name, weight = pair.rsplit(":", 1)
                factors[name.strip()] = float(weight.strip())
        return cls(
            name=args.name,
            index=args.index,
            factors=factors,
            top_n=args.top_n,
            min_score=getattr(args, "min_score", None),
            exit_rules={
                "stop_loss": args.stop_loss,
                "trailing_stop": args.trailing_stop,
                "rank_drop": getattr(args, "rank_drop", 50),
            },
            portfolio={
                "weighting": args.weighting,
                "max_position": args.max_position,
                "rebalance_freq": args.rebalance,
            },
            costs={
                "commission": getattr(args, "commission", 0.0003),
                "slippage": getattr(args, "slippage", 0.001),
                "stamp_tax": getattr(args, "stamp_tax", 0.001),
            },
            backtest_start=args.start,
            backtest_end=args.end,
            benchmark=getattr(args, "benchmark", "000300"),
        )
