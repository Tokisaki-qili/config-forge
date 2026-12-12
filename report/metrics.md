# 度量指标

> 全部数字来自一次真实运行，非手写。
> 生成日期：2026-12-12
> 命令：`python -m config_forge.cli --schema config/schema.yaml --data data --rules config/rules.yaml --stats`
> 退出码：1（有 error）；整条命令 167 ms（含 Python 解释器启动）

| 指标 | 值 |
|---|---|
| 配置规模 | 3 张表 / 13 条记录 |
| 规则规模 | 20 条配置项，覆盖 12 种 kind |
| 校验命中 | 10 error + 1 warn（与人工校验记录零漏报） |
| 端到端耗时 | 167 ms（其中规则本身合计约 3.5 ms） |
| 最慢规则 | `R02` type — 3.13 ms（13 行类型转换） |
| 错误分布（按 kind） | range 3 / foreign_key 2 / required 1 / regex 1 / datetime_order 1 / unique 1 / overlap 1 / soft_threshold 1(warn) |
| 命中最多的表 | activities 9 条（内含 ACT-0003 一行同时坏 6 处） |

## 结论

20 条规则跑 13 行数据，端到端 167 ms，真正花在校验上的时间只有约 3.5 ms ——
**瓶颈是解释器启动和 CSV 读取，不是规则逻辑本身**。

行级规则的复杂度是 O(行数 × 规则数)：表放大到 10 万行时，需要关注 `R02` 的类型转换
与 `R10` 的外键查找（后者已经用 `state["keys"]` 缓存了目标表主键集合）。

## 如何复现

```bash
python -m config_forge.cli --schema config/schema.yaml --data data --rules config/rules.yaml --stats
```

统计表按规则 id 排序，三列含义：`调用` = 该规则被执行多少次（行级规则 = 行数，
表级规则 = 1）；`命中` = 产出多少条 Finding；`耗时` = 累计毫秒。
