# 测试用例设计说明

> 本文档解释 `tests/` 里 **128 条断言为什么这么写**，不是测试运行记录。
> 输入全部来自项目真实数据（`data/*.csv`、`config/*.yaml`）或真实数据的变形。
> 想知道"跑了没跑过"，看 CI 的绿勾；想知道"为什么这么测"，看这里。

## 0. 断言分布（128 条，实测）

| 文件 | 断言数 | 覆盖对象 | 主要方法 |
|---|---|---|---|
| `tests/test_validator.py` | 78 | 12 条规则 + 分发 + 表级钩子 | 等价类 + 边界值 + 场景法 |
| `tests/test_model.py` | 18 | `from_row` 类型转换 | 等价类 + 边界值 |
| `tests/test_loader.py` | 15 | schema / CSV 装载契约 | 异常路径 |
| `tests/test_rules.py` | 7 | `rules.yaml` 装载契约 | 异常路径 |
| `tests/test_compare.py` | 6 | 本地 vs 服务端一致性 | 场景法 |
| `tests/test_report.py` | 3 | JSON 报告结构 | 契约 |
| `tests/test_baseline.py` | 1 | 真实数据的 11 个已知问题 | 场景法（基线） |
| **合计** | **128** | | |

## 1. 三条设计原则

1. **一个测试只回答一个问题** —— 测试函数名就是这个问题：`test_range_boundaries_are_valid`
2. **边界取"合法端点 + 端点外一点点"**，不取随机值。错误几乎总住在端点旁边
3. **失败路径优先** —— 128 条里约六成断言在验证"应该报错 / 应该跳过"，成功路径只占少量

## 2. 规则层：12 条规则的边界取值表

| 规则 | 取值 | 期望 | 为什么这个值会出错（设计依据） | 对应用例 |
|---|---|---|---|---|
| R01 required | `""`、`"   "`、正常值 | 前两者报错 | CSV 空白格读出来是 `""` 而不是 `None`，所以判空必须先 `strip()` | `test_required_multiple_empty_fields` |
| R02 type | `" 12 "`、`"12.5"`（int 列）、`""` | 带空格转成功；小数报错；空值**跳过** | 策划手填最常见的脏数据是空格；空值留给 R01，否则同一行报两次 | `test_type_empty_is_skipped`、`test_type_bad_float` |
| R03 regex | `ACT-0001`、`ACT5`、`ACT-0001x` | 只有第一个通过 | `re.match` 会让 `ACT-0001x` 通过（前缀匹配），必须用 `fullmatch` | `test_regex_is_full_match_not_prefix_match` |
| R04 range（闭区间） | `0.0`、`1.0`、`-0.1`、`1.1` | 端点合法、越界报错 | 端点写成 `<` 而不是 `<=` 就会被误报；"差一点"（1.05）才是真错 | `test_range_boundaries_are_valid` |
| R05 length（1–40） | `1`、`40`、`41` | 端点合法、41 报错 | 长度按字符数算，中文一个字算 1；空白串长度 0 已被 R01 拦 | `test_length_boundaries_are_inclusive` |
| R06 enum | `draft`、`Draft`、`""` | 大小写不同报错 | 自动纠正会掩盖策划的填写错误；`Draft` 多半是复制粘贴来的 | `test_enum_reports_unknown_value` |
| R07 unique | 单列重复、同一值出现 3 次、空值 | 出现 3 次报 2 条 | 只报一次会让人以为只有一个重复 | `test_unique_reports_every_extra_occurrence` |
| R10 foreign_key | 存在的键、`RG-09`、`""` | 空值跳过 | 空值可能是合法可选外键，不报比误报好 | `test_foreign_key_skips_empty_value` |
| R09 datetime_order | 正确顺序、**相等**、倒挂、不可解析 | 相等也报错 | 相等意味着活动持续 0 秒，是配置错误而不是"刚好对上" | `test_datetime_order_rejects_equal_times` |
| R11 overlap | 相邻（`end == start`）、相交、包含、乱序、不同 `type` | 相邻不算重叠 | `end == start` 是"紧挨着"；乱序输入会破坏"只和上一段比"的算法 | `test_overlap_passes_when_disjoint` |
| R08 table_unique | 复合主键重复（`RG-02+IT-002`） | 第 2 次出现报错 | 单列不重复 ≠ 组合不重复，这是最容易漏的一种唯一性 | `test_unique_composite_key` |
| R12 soft_threshold | `0.94`、`0.95`、`0.96`、`festival`、超 `upper` | 0.95 也报错 | "大于等于就提醒"这种含糊表述，边界含义必须用测试钉死 | `test_soft_threshold_exactly_at_threshold_warns` |

## 3. 真实数据用例（场景法）

以下 11 条全部来自 `data/` 的实测输出（不是编的），跑一条命令即可复现：

```bash
python -m config_forge.cli --schema config/schema.yaml --data data --rules config/rules.yaml
```

| 编号 | 位置 | 字段 | 实际值 | 规则 | 为什么这是 bug |
|---|---|---|---|---|---|
| S-01 | activities 第 4 行 ACT-0003 | `name` | 空 | R01 | 客户端活动列表渲染出空白卡 |
| S-02 | activities 第 4 行 ACT-0003 | `weight` | `1.5` | R04 | 权重超过 1.0，会让奖励概率算出 >100% |
| S-03 | activities 第 4 行 ACT-0003 | `end_time` < `start_time` | `2026-10-04` < `2026-10-05` | R09 | 活动在开始前就结束，永远不生效 |
| S-04 | activities 第 4 行 ACT-0003 | `reward_group` | `RG-09` | R10 | 引用了不存在的奖励组，领奖时查不到配置 |
| S-05 | activities 第 4 行 ACT-0003 | `max_claims` | `0` | R04 | 0 次可领 = 活动发不出去 |
| S-06 | activities 第 4 行 ACT-0003 | `min_level` | `-1` | R04 | 负数等级门槛，表示配置写错 |
| S-07 | activities 第 6 行 ACT5 | `activity_id` | `ACT5` | R03 | 不符合 `^ACT-\d{4}$`，程序按格式解析会失败 |
| S-08 | activities 第 5 行 ACT-0004 | `start_time` | 与 ACT-0001 重叠 | R11 | 两个 festival 同期同组，玩家会看到两个入口 |
| S-09 | activities 第 3 行 ACT-0002 | `weight` | `0.98` | R12（warn） | 非 festival 且权重 ≥0.95，可能挤占其他活动 |
| S-10 | reward_groups 第 5 行 | `item_id` | `IT-999` | R10 | 引用了不存在的道具，发奖时为空 |
| S-11 | reward_groups 第 6 行 | `group_id+item_id` | `RG-02+IT-002` | R08 | 同一奖励组里同一个道具出现两次，奖励翻倍 |

### 3.1 S-xx 与单测的对应关系（逐条核对过）

| S | 对应单测 | 对应程度 |
|---|---|---|
| S-01 name 空 | `test_required_on_real_data`（真实数据，`row == 4`） | ✅ 精确 |
| S-02 weight=1.5 | `test_range_over_max`（断言 value=`1.5`、expected=`[0.0, 1.0]`） | ✅ 精确 |
| S-03 时间倒挂 | `test_datetime_order_rejects_reversed_times`（`row == 4`） | ✅ 精确 |
| S-04 RG-09 | `test_foreign_key_reports_missing_key`（value=`RG-09`、`row == 4`） | ✅ 精确 |
| S-05 max_claims=0 | — | ❌ 无单测，只靠 CLI 实测暴露 |
| S-06 min_level=-1 | — | ❌ 无单测，只靠 CLI 实测暴露 |
| S-07 ACT5 | `test_regex_rejects_short_value`（value=`ACT5`） | ✅ 精确 |
| S-08 ACT-0004 重叠 | — | ❌ 无单测（`test_overlap_*` 全部是合成数据） |
| S-09 weight=0.98 | `test_soft_threshold_warns_when_above` | ⚠️ 同值不同行（合成 `event`，真实是 `season`） |
| S-10 IT-999 | — | ❌ 无单测 |
| S-11 RG-02+IT-002 | `test_unique_composite_key` | ⚠️ 同规则不同键（测试用 `RG-01+IT-001`） |

**结论：11 条真实错误里，7 条有精确单测，4 条只靠 CLI 实测。** 这 4 条是回归风险——数据被"顺手改好"没人知道，改坏了也没人知道。

**注意 S-01 ~ S-06 全部落在同一行 ACT-0003。** 这不是巧合：一行模板数据没填完，就会同时违反多条规则。报告层按"表 / 行号"聚合输出，就是为了让人一眼看出"这条数据整行都是坏的"。

## 4. 契约层用例（loader / rules / compare / report）

契约层的测试对象不是业务数据，而是**"别人给的配置长得不对时，程序是否说人话"**。

| 层 | 用例 | 期望 | 设计理由 |
|---|---|---|---|
| loader | 空 schema 文件 | `SchemaError` | `yaml.safe_load("")` 返回 `None`，不拦就会 `NoneType.get` |
| loader | 缺 `tables` / `tables` 是列表 / 缺 `version` | `SchemaError` | 三种结构错误，报错要指明缺哪个键 |
| loader | 表缺 `file` / 缺 `columns` / `columns` 不是字典 | `SchemaError` | 每个键单独一条，避免"一个大 try 包住全部"导致报错张冠李戴 |
| loader | CSV 缺列 / 多出列 | 缺列 `SchemaError`，多列 `warning` | 缺列会让校验假通过（致命）；多列可能是拼写错误（不致命） |
| loader | 末尾空行 | 不计入记录 | 策划常在文件末尾留空行，不能算一条数据 |
| rules | 缺 `rules` 键 / 规则项不是字典 | `SchemaError` | 规则文件是给策划改的，报错必须带"第几条" |
| compare | 完全一致 / 服务端少 / 多 / 值不同 | 0 / error / warn / error | 少一条影响资损（error），多一条可能是灰度（warn） |
| compare | JSON 缺主键 / 坏 JSON | `SchemaError`，不崩 | 缺主键的行会变成 `""`，不拦会刷屏假差异 |
| report | 计数 / 中文不被转义 | `summary` 正确、含 `中文` 原文 | `ensure_ascii=True` 会把中文写成 `\u4e2d`，人读不了 |

## 5. 已知缺口（诚实）

| 缺口 | 现状 | 为什么不补 |
|---|---|---|
| ~~真实数据的 4 个错误无单测~~ | ✅ **已补**：`tests/test_baseline.py` 把 11 个已知问题钉死（见 §7） | 已解决 |
| `cli.py` 覆盖率 0% | 靠 4 项手动验收（正常 / 退出码 2 / 缺文件 / 缺参数） | CLI 测试要造临时目录和子进程，属 C1.5 之后的事 |
| 性能无断言 | "单次运行 < 1s"是观测值，不是测试 | 13 行数据测性能没有意义 |
| 并发 / 编码 / 大文件 | 未覆盖 | 当前数据规模不涉及 |

## 6. 怎么维护这份文档

1. **新增一条规则** → 先在 §2 加一行（取值 + 为什么这个值会错）→ 再写测试 → 最后写实现
2. **修好一个真实 bug** → 在 §3 补一条 S-xx，写清"为什么这是 bug"
3. **发现测试没覆盖的分支** → 补进 §5 缺口，别假装它不存在

## 7. 已知错误基线测试（`tests/test_baseline.py`）

把真实数据的 11 个问题**钉死**，防止"改坏没人知道、改好也没人知道"：

```python
def test_real_data_known_errors():
    """真实数据必须恰好暴露这 11 个问题；多一个少一个，都要有人来解释。"""
    contract = load_schema(ROOT / "config" / "schema.yaml")
    all_rules = load_rules(ROOT / "config" / "rules.yaml")
    tables = {name: load_table(name, spec, ROOT / "data")
              for name, spec in contract["tables"].items()}
    ctx = Context(contract=contract, tables=tables)

    got = set()
    for name, spec in contract["tables"].items():
        usable = [r for r in all_rules
                  if r.table == name and (r.kind in HANDLERS or r.kind in TABLE_HANDLERS)]
        for f in validate_table(spec, tables[name], usable, ctx):
            got.add((f.id, f.table, f.row, f.field, f.value, f.level))

    assert got == {
        # 注意：f.id 是"规则编号-后缀"（如 R04-weight），不是 kind
        ("R01", "activities", 4, "name", "", "error"),
        ("R04-weight", "activities", 4, "weight", "1.5", "error"),
        ("R09-activity-time", "activities", 4, "end_time", "2026-10-04T00:00:00", "error"),
        ("R10-activity-reward", "activities", 4, "reward_group", "RG-09", "error"),
        ("R04-claims", "activities", 4, "max_claims", "0", "error"),
        ("R04-level", "activities", 4, "min_level", "-1", "error"),
        ("R03-activity-id", "activities", 6, "activity_id", "ACT5", "error"),
        ("R11-activity-overlap", "activities", 5, "start_time", "2026-10-01T00:00:00", "error"),
        ("R10-reward-item", "reward_groups", 5, "item_id", "IT-999", "error"),
        ("R07-reward", "reward_groups", 6, "group_id+item_id", "RG-02+IT-002", "error"),
        ("R12-activity-weight", "activities", 3, "weight", "0.98", "warn"),
    }
```

写成集合相等（不是逐条 `in`），是因为**"多报了一条"同样是 bug**——误报比漏报更难发现。
