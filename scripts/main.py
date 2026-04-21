#!/usr/bin/env python3
"""量化策略构建 & 回测 CLI入口

用法:
  # 构建策略
  python3 main.py build --name "价值动量" --index hs300 \
    --factors "低估值:0.4,动量:0.3,质量型:0.3" --top-n 20

  # 运行回测
  python3 main.py backtest --strategy strategies/价值动量_xxx.json

  # 列出已有策略
  python3 main.py list
"""

from __future__ import annotations
import argparse, json, sys, os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config_schema import StrategyConfig, STRATEGY_GROUPS
from strategy_builder import build_from_cli, save_strategy, list_strategies
from backtester import BacktestEngine
from reporter import format_report


def cmd_build(args):
    print("构建策略配置...\n")
    config = build_from_cli(args)
    path = save_strategy(config)
    print(f"策略已保存: {path}")
    print(f"\n策略概要:")
    print(f"  名称: {config.name}")
    print(f"  股票池: {config.index}")
    print(f"  因子: {config.factors}")
    print(f"  持仓数: {config.top_n}")
    print(f"  调仓: {config.portfolio['rebalance_freq']}")
    print(f"  回测区间: {config.backtest_start} ~ {config.backtest_end}")
    print(f"\n运行回测:")
    print(f"  python3 main.py backtest --strategy {path}")


def cmd_backtest(args):
    config = StrategyConfig.from_json(args.strategy)
    errors = config.validate()
    if errors:
        print("策略配置校验失败:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(1)

    engine = BacktestEngine(config, verbose=args.verbose)
    results = engine.run()

    if "error" in results:
        print(f"\n回测失败: {results['error']}", file=sys.stderr)
        sys.exit(1)

    report = format_report(results, verbose=args.verbose)
    print(report)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            if args.output.endswith(".json"):
                json.dump(results, f, ensure_ascii=False, indent=2)
            else:
                f.write(report)
        print(f"\n报告已保存: {args.output}")

    print(f"\n耗时: {results.get('elapsed_seconds', 0):.1f}s")


def cmd_list(args):
    strategies = list_strategies()
    if not strategies:
        print("暂无已保存的策略。")
        print(f"使用 'python3 main.py build' 创建策略。")
        return
    print(f"已有策略 ({len(strategies)}个):\n")
    for s in strategies:
        factors = ", ".join(s["factors"])
        print(f"  [{s['index'].upper():>5}] {s['name']:<20} 因子: {factors}  top{s['top_n']}")
        print(f"         {s['path']}")


def main():
    parser = argparse.ArgumentParser(description="量化策略构建与回测")
    sub = parser.add_subparsers(dest="command")

    # build
    p_build = sub.add_parser("build", help="构建策略配置")
    p_build.add_argument("--name", required=True, help="策略名称")
    p_build.add_argument("--index", default="hs300", choices=["hs300", "zz500"])
    p_build.add_argument("--factors", required=True,
                         help="因子组合，格式: '低估值:0.4,动量:0.3,质量型:0.3'")
    p_build.add_argument("--top-n", type=int, default=20, dest="top_n")
    p_build.add_argument("--min-score", type=float, default=None, dest="min_score")
    p_build.add_argument("--rebalance", default="monthly",
                         choices=["monthly", "biweekly", "weekly"])
    p_build.add_argument("--weighting", default="equal",
                         choices=["equal", "score_weighted", "risk_parity"])
    p_build.add_argument("--max-position", type=float, default=0.10, dest="max_position")
    p_build.add_argument("--stop-loss", type=float, default=-0.08, dest="stop_loss")
    p_build.add_argument("--trailing-stop", type=float, default=-0.10, dest="trailing_stop")
    p_build.add_argument("--start", default="2022-01-01")
    p_build.add_argument("--end", default="2025-12-31")
    p_build.add_argument("--benchmark", default="000300")
    p_build.set_defaults(func=cmd_build)

    # backtest
    p_bt = sub.add_parser("backtest", help="运行回测")
    p_bt.add_argument("--strategy", required=True, help="策略JSON文件路径")
    p_bt.add_argument("--verbose", action="store_true", help="显示交易明细")
    p_bt.add_argument("--output", "-o", help="输出文件路径 (.txt或.json)")
    p_bt.set_defaults(func=cmd_backtest)

    # list
    p_list = sub.add_parser("list", help="列出已有策略")
    p_list.set_defaults(func=cmd_list)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        print(f"\n可用因子组: {', '.join(STRATEGY_GROUPS.values())}")
        sys.exit(0)

    args.func(args)


if __name__ == "__main__":
    main()
