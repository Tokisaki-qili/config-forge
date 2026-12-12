"""真实数据的已知问题基线。

跑一遍 ``data/`` 下的三张表，断言"**恰好**"暴露这 11 个问题（10 error + 1 warn）。
写成集合相等（而不是逐条 ``in``），是为了连"多报一条"也能抓住 —— 误报比漏报更难发现。

**这个测试为什么会红，以及红了该怎么办：**
- 数据被有意修改（修好了 / 新增了坏数据）→ 同步更新下面的期望集合，这是设计意图
- 规则被改了导致漏报 / 误报 → 就是 bug，去修规则，别来改这个测试
"""
from pathlib import Path

from config_forge.loader import load_schema, load_table
from config_forge.rules import load_rules
from config_forge.validator import HANDLERS, TABLE_HANDLERS, Context, validate_table

ROOT = Path(__file__).resolve().parent.parent


def test_real_data_known_errors():
    """真实数据必须恰好暴露 11 个已知问题：10 个 error + 1 个 warn。"""
    contract = load_schema(ROOT / "config" / "schema.yaml")
    all_rules = load_rules(ROOT / "config" / "rules.yaml")
    tables = {
        name: load_table(name, spec, ROOT / "data")
        for name, spec in contract["tables"].items()
    }
    ctx = Context(contract=contract, tables=tables)

    got = set()
    for name, spec in contract["tables"].items():
        usable = [
            r for r in all_rules
            if r.table == name and (r.kind in HANDLERS or r.kind in TABLE_HANDLERS)
        ]
        for f in validate_table(spec, tables[name], usable, ctx):
            got.add((f.id, f.table, f.row, f.field, f.value, f.level))

    assert got == {
        # activities：ACT-0003 一行同时坏了 6 处（模板数据没填完）
        ("R01", "activities", 4, "name", "", "error"),
        ("R04-weight", "activities", 4, "weight", "1.5", "error"),
        ("R09-activity-time", "activities", 4, "end_time", "2026-10-04T00:00:00", "error"),
        ("R10-activity-reward", "activities", 4, "reward_group", "RG-09", "error"),
        ("R04-claims", "activities", 4, "max_claims", "0", "error"),
        ("R04-level", "activities", 4, "min_level", "-1", "error"),
        # activities：主键格式错（ACT5 少了横线和 4 位编号）
        ("R03-activity-id", "activities", 6, "activity_id", "ACT5", "error"),
        # activities：两个 festival 时间重叠
        ("R11-activity-overlap", "activities", 5, "start_time", "2026-10-01T00:00:00", "error"),
        # reward_groups：引用了不存在的道具 / 奖励重复
        ("R10-reward-item", "reward_groups", 5, "item_id", "IT-999", "error"),
        ("R07-reward", "reward_groups", 6, "group_id+item_id", "RG-02+IT-002", "error"),
        # activities：非 festival 且权重 ≥ 0.95，只提醒不拦截
        ("R12-activity-weight", "activities", 3, "weight", "0.98", "warn"),
    }
