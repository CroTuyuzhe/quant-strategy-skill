#!/usr/bin/env python3
"""回测报告格式化输出"""

from __future__ import annotations


def format_report(results: dict, verbose: bool = False) -> str:
    sections = [
        _section_overview(results.get("summary", {})),
        _section_returns(results.get("performance", {})),
        _section_monthly(results.get("monthly_matrix", {})),
        _section_benchmark(results.get("vs_benchmark", {})),
        _section_turnover(results.get("turnover", {})),
        _section_holdings(results.get("holdings", {})),
    ]
    if verbose:
        sections.append(_section_trades(results.get("trades", [])))
    sections.append(_section_disclaimer())
    return "\n".join(s for s in sections if s)


def _section_overview(s: dict) -> str:
    factors_str = ", ".join(f"{k}({v:.0%})" for k, v in s.get("factors", {}).items())
    lines = [
        "=" * 60,
        f"  策略回测报告: {s.get('name', '未命名')}",
        "=" * 60,
        f"  股票池:   {s.get('index', 'hs300').upper()} 成分股",
        f"  因子组合: {factors_str}",
        f"  持仓数:   {s.get('top_n', 20)}",
        f"  调仓频率: {s.get('rebalance_freq', 'monthly')}",
        f"  权重方式: {s.get('weighting', 'equal')}",
        f"  回测区间: {s.get('period', '')}",
        f"  初始资金: {s.get('initial_capital', 1_000_000):,.0f}",
    ]
    return "\n".join(lines)


def _section_returns(p: dict) -> str:
    lines = [
        "",
        "── 一、收益概览 " + "─" * 40,
        f"  总收益:     {p.get('total_return', 0):+.2f}%",
        f"  年化收益:   {p.get('annual_return', 0):+.2f}%",
        f"  波动率:     {p.get('volatility', 0):.2f}%",
        f"  夏普比率:   {p.get('sharpe', 0):.3f}",
        f"  Sortino:    {p.get('sortino', 0):.3f}",
        f"  最大回撤:   {p.get('max_drawdown', 0):.2f}%",
        f"  回撤区间:   {p.get('dd_start', '')} → {p.get('dd_end', '')}",
        f"  Calmar:     {p.get('calmar', 0):.3f}",
        f"  胜率:       {p.get('win_rate', 0):.1f}%",
    ]
    return "\n".join(lines)


def _section_monthly(matrix: dict) -> str:
    if not matrix:
        return ""
    lines = ["", "── 二、月度收益矩阵(%) " + "─" * 34]
    months = ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12"]
    header = "  年份  " + "".join(f"{'%s月' % int(m):>7}" for m in months) + "   全年"
    lines.append(header)

    for year in sorted(matrix.keys()):
        m_data = matrix[year]
        parts = [f"  {year} "]
        yr_total = 0.0
        for m in months:
            val = m_data.get(m)
            if val is not None:
                pct = val * 100
                parts.append(f"{pct:>+7.1f}")
                yr_total += pct
            else:
                parts.append("      -")
        parts.append(f"{yr_total:>+7.1f}")
        lines.append("".join(parts))
    return "\n".join(lines)


def _section_benchmark(bm: dict) -> str:
    if not bm:
        return ""
    lines = [
        "",
        "── 三、对比基准 " + "─" * 40,
        f"  基准总收益:   {bm.get('benchmark_return', 0):+.2f}%",
        f"  基准年化:     {bm.get('benchmark_annual', 0):+.2f}%",
        f"  超额年化:     {bm.get('excess_annual', 0):+.2f}%",
        f"  Alpha:        {bm.get('alpha', 0):+.2f}%",
        f"  Beta:         {bm.get('beta', 0):.3f}",
        f"  信息比率:     {bm.get('info_ratio', 0):.3f}",
        f"  跟踪误差:     {bm.get('tracking_error', 0):.2f}%",
    ]
    return "\n".join(lines)


def _section_turnover(t: dict) -> str:
    lines = [
        "",
        "── 四、换手与成本 " + "─" * 38,
        f"  总交易次数:   {t.get('total_trades', 0)}",
        f"  平均单次换手: {t.get('avg_turnover', 0):.1f}%",
        f"  总交易成本:   {t.get('total_costs', 0):,.0f}元",
        f"  成本拖累:     {t.get('cost_drag_pct', 0):.2f}%",
    ]
    return "\n".join(lines)


def _section_holdings(h: dict) -> str:
    if not h:
        return ""
    lines = [
        "",
        "── 五、持仓分析 " + "─" * 40,
        f"  平均持仓数: {h.get('avg_positions', 0):.1f}",
        f"  最大持仓数: {h.get('max_positions', 0)}",
        f"  最小持仓数: {h.get('min_positions', 0)}",
    ]
    return "\n".join(lines)


def _section_trades(trades: list) -> str:
    if not trades:
        return ""
    lines = [
        "",
        "── 六、交易明细 " + "─" * 40,
        f"  {'日期':<12}{'代码':<8}{'方向':<6}{'价格':>10}{'金额':>12}{'原因':<12}",
    ]
    for t in trades[-100:]:
        lines.append(
            f"  {t.get('date', ''):<12}"
            f"{t.get('code', ''):<8}"
            f"{t.get('dir', ''):<6}"
            f"{t.get('price', 0):>10.2f}"
            f"{t.get('value', 0):>12,.0f}"
            f"{t.get('reason', ''):<12}"
        )
    if len(trades) > 100:
        lines.append(f"  ... 共{len(trades)}笔交易，仅显示最近100笔")
    return "\n".join(lines)


def _section_disclaimer() -> str:
    return (
        "\n" + "─" * 60 + "\n"
        "  ⚠ 本回测使用当前指数成分股，存在存活偏差。\n"
        "  ⚠ 财务数据按季报发布日期回溯，但仍可能存在数据延迟。\n"
        "  ⚠ 结论仅供研究参考，不构成投资建议。\n"
        + "─" * 60
    )
