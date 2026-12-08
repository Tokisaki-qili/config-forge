# 规则清单（12 条，全部要由 `rules.yaml` 驱动）

> 核心验收：**加一条规则只改 YAML，不改 Python 代码。**

## 级别

| 级别 | 含义 | 例子 |
|---|---|---|
| `error` | 绝对不能进引擎，必须改 | 外键指向不存在的道具 |
| `warn` | 能进，但策划该看一眼 | 活动权重过强、奖励组被反复复用 |

## 规则

| ID | kind | 目标 | 条件 | 级别 | 期望报错文案（示例） |
|---|---|---|---|---|---|
| R01 | `required` | 各表非空列 | 值缺失或空字符串 | error | `activities 第 3 行：name 不能为空` |
| R02 | `type` | 各表声明列 | 无法转换为声明类型 | error | `activities 第 4 行：weight=「1.5x」不是合法小数` |
| R03 | `regex` | `activities.activity_id`、`items.item_id` | 不匹配 `^ACT-\d{4}$` / `^IT-\d{3}$` | error | `activities 第 5 行：activity_id=「ACT5」不符合格式 ACT-0001` |
| R04 | `range` | `activities.weight` [0.0, 1.0]、`max_claims` [1, 999]、`min_level` [1, 100]；`reward_groups.count` [1, 99]；`items.stack` [1, 9999] | 超出闭区间 | error | `activities 第 4 行：weight=1.5 超出范围 [0.0, 1.0]` |
| R05 | `length` | `activities.name`(1–40)、`items.name`(1–30) | 长度越界 | error | `activities 第 3 行：name 长度 0，应在 [1, 40]` |
| R06 | `enum` | `type` / `status` / `quality` | 不在允许值集合 | error | `activities 第 4 行：status=「online」不在 [draft, review, live, offline]` |
| R07 | `unique` | `activities.activity_id`；`reward_groups.(group_id,item_id)` | 重复出现 | error | `reward_groups 第 5 行：group_id=RG-01 + item_id=IT-001 重复（首次出现在第 1 行）` |
| R08 | `table_unique` | `items.item_id` | 重复 | error | `items 第 6 行：item_id=IT-001 重复` |
| R09 | `datetime_order` | `activities.start_time` / `end_time` | `end_time <= start_time` | error | `activities 第 3 行：end_time(2026-10-04) 早于 start_time(2026-10-05)` |
| R10 | `foreign_key` | `activities.reward_group`；`reward_groups.item_id` | 目标表不存在该键 | error | `activities 第 3 行：reward_group=RG-09 在 reward_groups 中不存在` |
| R11 | `overlap` | `activities`（同 `type`，状态 ∈ {review, live}） | 两个活动时间区间重叠 | error | `ACT-0001 与 ACT-0004 同为 festival 且时间重叠 2026-10-01~2026-10-07` |
| R12 | `soft_threshold` | `activities.weight` | `weight >= threshold`（0.95）且 `weight <= upper`（1.0）且 `type` 不在 `exclude_types`（[festival]）中 | warn | `activities 第 3 行：weight=0.98 应低于 0.95，或在 festival 中` |

## 文案要求

1. **说清是哪张表第几行（或主键）、哪个字段、什么值、期望什么**。只报 "invalid" 的报错等于没报。
2. 不要暴露 Python 异常栈给策划；异常只在日志里。
3. 一个字段多条规则命中时，按 R01→R02→R06→R04→R05 的顺序报，**别刷屏**（同一字段同类错误只报第一条）。
4. 报告结尾给一行汇总：`13 行 / error 10 / warn 1`（以当前 `data/` 为准）。

## 规则文件格式（`config/rules.yaml`）

见 [rules.example.yaml]，它只给了 3 条（覆盖 `required` / `range` / `unique` 三种 kind）。

`config/rules.yaml` 已把上面 12 条全部落地，共 20 条配置项（R04 按字段拆成 5 条，
因为 `min` / `max` 是每条规则自己的参数）。当前数据跑出来的基线：

```
合计：13行 10错误 1警告
```

R12 的两个可选参数（`rule.params` 里读，都有默认值）：

- `upper`：值的上界，超过它就交给 R04，R12 不再重复报（默认不设＝不限制）
- `exclude_types`：这些 `type` 不参与判定（默认 `[]`）

