# quant-strategy-skill

量化策略构建与回测系统，Claude Code Skill。

## 功能

- **Build模式**：交互式/CLI构建多因子策略配置
- **Backtest模式**：Walk-forward历史回测，输出完整绩效报告

## 因子体系

覆盖8大策略组、30个因子：

| 组 | 名称 | 因子数 | 因子 |
|---|------|-------|------|
| 1 | 低估值 | 6 | EP, BP, PS_inv, PEG_inv, DY, PE_cross_rank |
| 2 | 成长性 | 4 | rev_growth, profit_growth, consistency, earn_accel |
| 3 | 质量型 | 4 | ROE, debt_score, cashflow_quality, gross_margin |
| 4 | 动量 | 5 | mom_3m/6m/12m_skip1, trend_strength, vol_momentum |
| 5 | 低波动 | 6 | vol_60d, downside_dev, sortino_proxy, VaR_5pct, skewness, vol_pct_rank |
| 6 | 情绪 | 5 | turnover_log, volume_burst, price_position, short_reversal, amount_rank |
| 7 | 技术反转 | 3 | rsi_reversal, bollinger_deviation, mean_reversion |
| 8 | 技术量能 | 3 | macd_momentum, obv_trend, volatility_regime |

## 快速使用

```bash
# 安装依赖
pip install akshare pandas numpy

# 构建策略
cd scripts
python3 main.py build --name "价值动量" --index hs300 \
  --factors "低估值:0.4,动量:0.3,质量型:0.3" --top-n 20

# 运行回测
python3 main.py backtest --strategy ../strategies/价值动量_xxx.json

# 查看已有策略
python3 main.py list
```

## 回测报告示例

```
── 一、收益概览 ────────────────────────────────
  总收益:     -0.48%
  年化收益:   -0.84%
  夏普比率:   -0.132
  最大回撤:   -13.60%

── 二、月度收益矩阵(%) ────────────────────────
  年份   1月  2月  3月 ... 12月  全年
  2024    -    -    -  ...  +0.9  +1.3

── 三、对比基准 ────────────────────────────────
  基准总收益:   +9.65%
  超额年化:     -18.46%
  Alpha/Beta/IR/跟踪误差
```

## 架构

```
scripts/
├── main.py              # CLI入口 (build/backtest/list)
├── config_schema.py     # 策略配置 dataclass + 校验
├── strategy_builder.py  # Build模式策略生成
├── data_fetcher.py      # akshare数据层 + pickle缓存
├── factor_engine.py     # 8组30因子引擎
├── scorer.py            # ICIR加权评分 + 交互项
├── backtester.py        # Walk-forward回测引擎
└── reporter.py          # 中文报告格式化
```

## 数据源

- **行情数据**：akshare `stock_zh_a_daily`（A股日线，前复权）
- **财务数据**：akshare `stock_financial_abstract_ths`（同花顺财务摘要）
- **指数成分**：akshare `index_stock_cons`（沪深300/中证500）
- **基准指数**：akshare `stock_zh_index_daily_em` + 腾讯API备用

缓存：pickle文件，首次拉取约15分钟（300只），后续走缓存秒级完成。

## 已知限制

- 使用当前指数成分股回测历史，存在存活偏差
- 财务数据按季报发布时间回溯，仍可能存在微量前视偏差
- 结论仅供研究参考，不构成投资建议

## License

MIT
