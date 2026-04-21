---
name: quant-strategy
description: |
  量化策略构建与回测系统。当用户说"构建策略"、"回测"、"量化策略"、"策略回测"、
  "建一个策略"、"跑回测"、"因子策略"时触发。
  支持两种模式：build模式交互式构建策略配置，backtest模式运行历史回测。
  覆盖8大因子策略组（低估值/成长/质量/动量/低波动/情绪/技术反转/技术量能），
  30个因子，沪深300/中证500股票池，月/双周/周度调仓。
---

# 量化策略构建与回测

## 快速使用

### Build模式 — 构建策略

```bash
cd {baseDir}/scripts && python3 main.py build \
  --name "价值动量混合" \
  --index hs300 \
  --factors "低估值:0.4,动量:0.3,质量型:0.3" \
  --top-n 20 \
  --rebalance monthly \
  --start 2022-01-01 \
  --end 2025-12-31
```

### Backtest模式 — 运行回测

```bash
cd {baseDir}/scripts && python3 main.py backtest \
  --strategy ../strategies/价值动量混合_xxx.json

# 含交易明细
python3 main.py backtest --strategy ../strategies/xxx.json --verbose
```

## Build参数说明

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `--name` | 策略名称 | 必填 |
| `--index` | 股票池 (hs300/zz500) | hs300 |
| `--factors` | 因子组合与权重 | 必填 |
| `--top-n` | 选股数量 | 20 |
| `--rebalance` | 调仓频率 (weekly/biweekly/monthly) | monthly |
| `--start` | 回测起始日 | 2022-01-01 |
| `--end` | 回测结束日 | 2025-12-31 |
| `--stop-loss` | 个股止损线 | -0.08 |
| `--trailing-stop` | 追踪止损 | -0.10 |
| `--weighting` | 权重方式 (equal/score_weighted/risk_parity) | equal |
| `--max-position` | 单只最大仓位 | 0.10 |

## 8大因子策略组

| 组 | 名称 | 因子数 | 来源 |
|----|------|--------|------|
| 1 | 低估值 | 6 | EP, BP, PS_inv, PEG_inv, DY, PE_cross_rank |
| 2 | 成长性 | 4 | rev_growth, profit_growth, consistency, earn_accel |
| 3 | 质量型 | 4 | ROE, debt_score, cashflow_quality, gross_margin |
| 4 | 动量 | 5 | mom_3m/6m/12m_skip1, trend_strength, vol_momentum |
| 5 | 低波动 | 6 | vol_60d, downside_dev, sortino, VaR, skewness, vol_rank |
| 6 | 情绪 | 5 | turnover, volume_burst, price_position, reversal, amount |
| 7 | 技术反转 | 3 | rsi_reversal, bollinger_deviation, mean_reversion |
| 8 | 技术量能 | 3 | macd_momentum, obv_trend, volatility_regime |

## 输出报告结构

```
一、策略概要（参数/因子/调仓频率）
二、收益概览（总收益/年化/夏普/最大回撤/Calmar）
三、月度收益矩阵
四、对比基准（alpha/beta/信息比率/跟踪误差）
五、换手率与交易成本
六、持仓分析（平均持仓数/集中度）
七、交易明细（verbose模式）
```

## 数据源

- **成分股:** akshare `index_stock_cons` (沪深300/中证500)
- **日线数据:** akshare `stock_zh_a_hist` (前复权)
- **财务数据:** akshare `stock_financial_abstract_ths` (同花顺)
- **基准指数:** akshare `stock_zh_index_daily_em`

依赖：`pip install akshare pandas numpy`

## 注意事项

- 首次拉取300只股票数据约需4-5分钟，后续通过pickle缓存秒级加载
- 成分股使用当前列表回测历史，存在存活偏差（报告中会标注）
- 财务数据按季报发布时间过滤，避免前视偏差
