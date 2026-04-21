#!/usr/bin/env python3
"""Build模式：交互式/CLI构建策略配置"""

from __future__ import annotations
import os, json
from datetime import datetime
from config_schema import StrategyConfig, STRATEGY_GROUPS, NAME_TO_ID

STRATEGIES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "strategies")


def build_from_cli(args) -> StrategyConfig:
    config = StrategyConfig.from_cli_args(args)
    errors = config.validate()
    if errors:
        raise ValueError("策略配置校验失败:\n" + "\n".join(f"  - {e}" for e in errors))
    return config


def save_strategy(config: StrategyConfig) -> str:
    os.makedirs(STRATEGIES_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_name = config.name.replace("/", "_").replace(" ", "_")
    filename = f"{safe_name}_{ts}.json"
    path = os.path.join(STRATEGIES_DIR, filename)
    config.to_json(path)
    return path


def list_strategies() -> list[dict]:
    if not os.path.exists(STRATEGIES_DIR):
        return []
    result = []
    for f in sorted(os.listdir(STRATEGIES_DIR)):
        if f.endswith(".json"):
            path = os.path.join(STRATEGIES_DIR, f)
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    d = json.load(fh)
                result.append({
                    "file": f,
                    "path": path,
                    "name": d.get("name", ""),
                    "index": d.get("index", ""),
                    "factors": list(d.get("factors", {}).keys()),
                    "top_n": d.get("top_n", 20),
                })
            except Exception:
                continue
    return result
