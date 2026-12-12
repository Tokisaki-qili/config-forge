"""度量（stats）的测试：调用次数、命中数、耗时，以及它怎么进 JSON 报告。"""
from pathlib import Path

from config_forge.loader import LoadResult, load_schema, load_table
from config_forge.report import build_report
from config_forge.rules import load_rules
from config_forge.validator import HANDLERS, TABLE_HANDLERS, Context, validate_table

ROOT = Path(__file__).resolve().parent.parent


def _run_real():
    """跑一遍真实数据，返回 (findings, ctx)。"""
    contract = load_schema(ROOT / "config" / "schema.yaml")
    rules = load_rules(ROOT / "config" / "rules.yaml")
    tables = {
        name: load_table(name, spec, ROOT / "data")
        for name, spec in contract["tables"].items()
    }
    ctx = Context(contract=contract, tables=tables)

    findings = []
    for name, spec in contract["tables"].items():
        usable = [
            r for r in rules
            if r.table == name and (r.kind in HANDLERS or r.kind in TABLE_HANDLERS)
        ]
        findings.extend(validate_table(spec, tables[name], usable, ctx))
    return findings, ctx


def test_row_rule_runs_once_per_row():
    """行级规则：R01 只作用于 activities，而 activities 有 5 行 → runs=5。"""
    _, ctx = _run_real()
    assert ctx.stats["R01"].runs == 5


def test_table_rule_runs_once_per_table():
    """表级规则：R11 重叠整表只跑一次 → runs=1。"""
    _, ctx = _run_real()
    assert ctx.stats["R11-activity-overlap"].runs == 1


def test_hits_match_findings():
    """命中数加总必须等于实际报出的 Finding 数（不多不少）。"""
    findings, ctx = _run_real()
    assert sum(st.hits for st in ctx.stats.values()) == len(findings) == 11


def test_stats_record_kind_and_time():
    """账目要带 kind，耗时必须非负（计时没接上会是 0 永远，但不该是负数）。"""
    _, ctx = _run_real()
    stat = ctx.stats["R10-activity-reward"]
    assert stat.kind == "foreign_key"
    assert stat.ms >= 0


def test_report_carries_stats():
    """给了 stats，报告里就要多出 stats 段；不给则保持旧格式。"""
    _, ctx = _run_real()
    result = LoadResult(table="items")
    result.records = [{"a": "1"}]
    result.line_nos = [2]

    with_stats = build_report({"items": result}, [], ctx.stats)
    assert "stats" in with_stats
    assert with_stats["stats"]["R01"]["kind"] == "required"
    assert with_stats["stats"]["R01"]["runs"] == 5

    without = build_report({"items": result}, [])
    assert "stats" not in without
