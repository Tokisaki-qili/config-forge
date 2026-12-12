# config-forge

[![tests](https://github.com/Tokisaki-qili/config-forge/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/Tokisaki-qili/config-forge/actions/workflows/test.yml)

> 游戏配置表的质量门禁：**规则引擎兜底，报错说到策划能改**。

配置表（活动、奖励组、道具）在导进引擎之前，没人能一眼看出哪里错了。
漏填一个名字、权重写了 1.5、引用了一个不存在的奖励组、两个节日活动时间重叠——
这些错误要到打包进游戏、跑一遍流程才会暴露，而那时已经得重新走一遍打包。

`config-forge` 把这件事提前：读完 CSV 配置表，按 YAML 里声明的 12 条规则逐行检查，
输出一份**能直接照着改**的报告，并用退出码给 CI 一个明确的 pass / fail。

```
$ python -m config_forge.cli --schema config/schema.yaml --data data --rules config/rules.yaml

schema: config\schema.yaml (version 1, tables: 3 张表)
activities      5 行
  [error] activities 第 4 行：name=「」（ACT-0003）应非空
  [error] activities 第 4 行：weight=「1.5」（ACT-0003）应[0.0, 1.0]
  [error] activities 第 4 行：end_time=「2026-10-04T00:00:00」（ACT-0003）应晚于 start_time（2026-10-05T00:00:00）
  [error] activities 第 4 行：reward_group=「RG-09」（ACT-0003）应在 reward_groups 中存在
  [error] activities 第 4 行：max_claims=「0」（ACT-0003）应[1, 999]
  [error] activities 第 4 行：min_level=「-1」（ACT-0003）应[1, 100]
  [error] activities 第 6 行：activity_id=「ACT5」（ACT5）应匹配格式 ^ACT-\d{4}$
  [error] activities 第 5 行：start_time=「2026-10-01T00:00:00」（ACT-0004）应与 ACT-0001 时间不重叠（同为 festival）
  [warn] activities 第 3 行：weight=「0.98」（ACT-0002）应低于 0.95，或在 festival 中
reward_groups   5 行
  [error] reward_groups 第 5 行：item_id=「IT-999」（RG-03+IT-999）应在 items 中存在
  [error] reward_groups 第 6 行：group_id+item_id=「RG-02+IT-002」（RG-02+IT-002）应唯一（首次出现在第 4 行）
items           3 行
合计：13行 10错误 1警告

exit=1
```

每一条都回答四个问题：**哪张表、第几行、哪个字段、期望什么**。
`exit=1` 表示有 error，CI 直接红灯；`exit=0` 表示全部通过。

---

## 快速开始

```bash
git clone https://github.com/Tokisaki-qili/config-forge.git
cd config-forge

# 两种用法，任选其一
python -m pip install -e .                  # 装成包：之后直接用 config-forge 命令
python -m pip install -r requirements.txt   # 不装：用 python -m config_forge.cli

# 跑一遍校验（有错时退出码为 1）
config-forge --schema config/schema.yaml --data data --rules config/rules.yaml

# 看每条规则跑了多少次、抓到几条、耗时多少
config-forge --schema config/schema.yaml --data data --stats

# 跑测试
python -m pytest
```

要求 Python 3.10+。第三方依赖只有 `pyyaml`（读配置）和 `pytest`（测试），
**没有 pandas / pydantic / jsonschema / cerberus**——校验逻辑是自己手写的。

---

## 加一条规则，不用改 Python

这是整个项目的核心承诺。想给 `items.stack` 加一个上限，只改 `config/rules.yaml`：

```yaml
  - id: R04-stack
    kind: range
    table: items
    field: stack
    min: 1
    max: 9999
    level: error
    message: "{record}：stack={value} 超出范围 [1, 9999]"
```

所有 `kind` 的实现（`required` / `type` / `regex` / `range` / `length` / `enum` /
`unique` / `table_unique` / `datetime_order` / `foreign_key` / `overlap` / `soft_threshold`）
都在 `validator.py` 的 `HANDLERS` 与 `TABLE_HANDLERS` 两张注册表里，
YAML 只负责**声明**：查哪张表、哪个字段、什么参数、什么级别。

---

## 它是怎么工作的

```
        config/schema.yaml           config/rules.yaml
        （列名、类型、主键）          （12 条规则，YAML 声明）
                 │                          │
                 ▼                          ▼
          loader.load_schema()        rules.load_rules()
                 │                          │
                 │  data/*.csv              │  list[Rule]
                 ▼                          ▼
          loader.load_table()  ──────►  validator.validate_table()
       （列数、缺列、空行、编码）        （行级规则 + 表级规则）
                 │                          │
                 │  LoadResult              │  list[Finding]
                 └────────────┬─────────────┘
                              ▼
                       cli.py：渲染报告
                  （退出码 0 / 1，错误走 stderr）
```

**三层职责，每层只管一件事：**

| 层 | 负责 | 不负责 |
|---|---|---|
| `loader.py` | 形状对不对：文件在不在、列数是否一致、表头是否缺列 | 值合不合法 |
| `model.py` | 类型转不转得动：`"1.5"` → `1.5`，时间串 → `datetime` | 范围、枚举、外键 |
| `validator.py` | 业务规则：范围越界、枚举不合法、外键不存在、时间重叠 | 类型转换（转不动归 R02） |

这三分法是刻意的：**一条规则判定失败时，要能说清"错在哪一层"**。
`weight="abc"` 是类型错（R02），`weight="1.5"` 是范围错（R04），两者不该报同一个 id。

---

## 12 条规则

完整定义见 [`docs/rules.md`](docs/rules.md)，这里只列 ID 与用途：

| ID | kind | 检查什么 | 级别 |
|---|---|---|---|
| R01 | `required` | 必填列不能为空 | error |
| R02 | `type` | 值能否转成声明类型 | error |
| R03 | `regex` | `ACT-0001` / `IT-001` 格式 | error |
| R04 | `range` | 数值在闭区间内（weight / max_claims / min_level / count / stack） | error |
| R05 | `length` | 名称长度（1–40 / 1–30） | error |
| R06 | `enum` | 枚举值合法（type / status / quality） | error |
| R07 | `unique` | 行内唯一（含复合键 `group_id+item_id`） | error |
| R08 | `table_unique` | 表级唯一（`items.item_id`） | error |
| R09 | `datetime_order` | `end_time > start_time` | error |
| R10 | `foreign_key` | 引用的键在目标表中存在 | error |
| R11 | `overlap` | 同类型活动的时间区间不重叠 | error |
| R12 | `soft_threshold` | 权重过高但没到错误级别（软阈值） | warn |

`warn` 不会让退出码变 1——它代表"能进，但策划该看一眼"。

---

## 几个设计上的决定

**行号要能对上 CSV。** `LoadResult.line_nos` 与 `records` 平行存储，
`loader` 每 append 一条记录就 append 一个行号（表头算第 1 行，首条数据是第 2 行）。
两个列表长度必须永远相等，`validate_table` 里有断言兜着——否则报错会指到错误的行。

**R11 是 O(n log n)，不是两两比较。** 同组活动按开始时间排序后单遍扫描，
`prev` 始终保留"结束时间最晚"的那个：

```python
if cur[1] > prev[1]:
    prev = cur
```

少了这一行，A 套 B、B 套 C 的链条会漏掉 C。

**规则之间不抢活。** 每个 handler 遇到"不归自己管"的输入直接 `return []`：
空值归 R01、转不动归 R02、R12 只管 `weight <= upper` 的那一段。
宁可少报，也不要同一格报两遍——策划会失去对报告的信任。

**判据只写一次。** 类型的判据在 `schema.yaml`（声明即真相），
阈值的判据在 `rules.yaml`，`validator.py` 里不出现任何表名、字段名、魔法数字。

---

## 项目结构

```
pyproject.toml         打包配置（pip install -e . 后得到 config-forge 命令）
config/
  schema.yaml          三张表的列、类型、主键
  rules.yaml           12 条规则的 YAML 声明（20 条配置项）
  rules.example.yaml   只给 3 条的示例，供新人对照格式
config_forge/
  loader.py            CSV → LoadResult（含行号与解析错误）
  model.py             str → int/float/datetime，三张表的 dataclass
  rules.py             rules.yaml → list[Rule]
  validator.py         规则分发：HANDLERS（行级）+ TABLE_HANDLERS（表级）
  cli.py               参数解析、报告渲染、退出码
data/
  activities.csv       5 条（含 6 处故意埋的错）
  reward_groups.csv    5 条
  items.csv            3 条
docs/
  rules.md             12 条规则的口径与文案要求
  schema.md            字段契约
  人手校验记录.md       第一周不做代码、纯手工找茬的记录
report/
  metrics.md           度量指标（一次真实运行的产出，含耗时与错误分布）
tests/
  test_loader.py       15 条
  test_model.py        18 条
  test_rules.py         7 条
  test_validator.py    78 条
  test_report.py        3 条
  test_compare.py       6 条
  test_stats.py         5 条
  test_baseline.py      1 条
```

---

## 测试

```bash
python -m pytest                           # 133 passed
python -m pytest --cov=config_forge --cov-report=term-missing
```

`loader` / `model` / `rules` / `validator` / `report` 覆盖率 100%，`cli.py` 仍是 0% ——
命令行入口的验证靠端到端手跑（见 `docs/demo.md`），没写 subprocess 测试。

测试用例集中覆盖的东西，正好是这类工具最容易翻车的地方：

- 契约层错误（缺 `tables`、`columns` 写成数字、规则缺 `kind`）→ 抛 `SchemaError`，整份停
- 数据层错误（列数不一致、空行、坏时间串）→ 记 `ParseError` 继续，不拖垮整表
- 边界：区间端点、闭区间、仅空格的值、复合主键拼接、`end_time == start_time`
- 一条坏值只报一次（R02 与 R04 / R12 不重复报同一格）

---

## 限制与不做的事

- **只吃 CSV**：真实项目用 Excel，需要先导出。这是刻意的取舍——C0-1 的验收就是 CSV。
- **不写回、不标红单元格**：报告是终端文本与 JSON，不是 Excel 插件。
- **没有 GUI**：CLI 优先，界面留到最后。
- **12 条规则是够用，不是完备**：跨表逻辑（比如"每个活动必须至少有一条奖励"）还没做。

---

## 路线图

| 阶段 | 内容 | 状态 |
|---|---|---|
| C0 | 装载层：`loader` + `model` + CLI 打印统计 | ✅ |
| C1-1 | 规则引擎：12 条规则全部落地 | ✅ |
| C1-2 | 报告层：`--out report.json` + 退出码语义 | ✅ |
| C1.5 | 测试工程化：CI 门禁、配置一致性比对、用例与缺陷单文档 | ✅ |
| Sprint 4 | 度量：`--stats` 规则耗时统计 + `report/metrics.md` | ✅ |
| Sprint 6 | 打包：`pyproject.toml` + `config-forge` 命令 | ✅ |
| C7 | 运行时质量练习（不进代码库）：adb / 抓包 / PerfDog 笔记 | 可选 |

---

## 文档

- [`docs/rules.md`](docs/rules.md) —— 12 条规则的口径、"一个字段只报一次"的优先级、文案要求
- [`docs/schema.md`](docs/schema.md) —— 三张表的字段契约
- [`docs/人手校验记录.md`](docs/人手校验记录.md) —— 不用代码、纯人眼找出的 10 个 error 与 1 个 warn
- [`TICKETS.md`](TICKETS.md) —— 任务板与验收标准

---

## 关于 AI 协作

这个项目的代码大部分由 AI 辅助完成，但有一条硬规矩：
**`validator.py` 和 `rules.py` 是自己手写的**——它们是这个工具的心脏，
写不出来就等于不会。过程记录在 `AI_USAGE.md`：

- 哪些是 AI 写的（样板 dataclass、重复的测试、文档骨架）
- 哪些是自己写的（装载层、类型转换、8 个规则 handler、绝大部分测试）
- AI 提的方案被否掉的几次（比如"用 pydantic 省事"、"R12 和 R04 各报一条"）

---

## License

MIT
