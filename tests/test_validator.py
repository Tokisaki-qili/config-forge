from pathlib import Path

import pytest

from config_forge.loader import SchemaError, load_schema, load_table, LoadResult
from config_forge.rules import Rule, load_rules
from config_forge.validator import validate_table

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RULES = ROOT / "config" / "rules.yaml"


def test_required_on_real_data():
    contract = load_schema(ROOT / "config" / "schema.yaml")
    spec = contract["tables"]["activities"]
    result = load_table("activities", spec, DATA)
    rules = [r for r in load_rules(RULES) if r.table == "activities" and r.kind == "required"]

    findings = validate_table(spec, result, rules)

    hit = [f for f in findings if f.field == "name" and f.row == 4]
    assert len(hit) == 1
    assert hit[0].id == "R01"
    assert hit[0].record_key == "ACT-0003"
    assert hit[0].level == "error"
    assert hit[0].value == ""

def test_required_multiple_empty_fields(tmp_path):
    (tmp_path / "t.csv").write_text("id,name,type\nA1,,\n", encoding="utf-8")

    spec = {
        "file": "t.csv",
        "primary_key": "id",
        "columns": {
            "id": {"type": "string"},
            "name": {"type": "string"},
            "type": {"type": "string"},
        },
    }
    result = load_table("t", spec, tmp_path)

    rule = Rule(id="R01", kind="required", table="t", level="error",
                params={"fields": ["name", "type"]}, message="{record}：{field} 不能为空")

    findings = validate_table(spec, result, [rule])
    assert {f.field for f in findings} == {"name", "type"}
    assert all(f.row == 2 for f in findings)

def test_unknown_kind_raises():
    spec = {"file": "x.csv", "primary_key": "id", "columns": {"id": {"type": "string"}}}
    result = LoadResult(table="t")
    bad = Rule(id="R99", kind="require", table="t", level="error",
               params={}, message="")

    with pytest.raises(SchemaError) as exc:
        validate_table(spec, result, [bad])

    assert "require" in str(exc.value)

def test_type_empty_is_skipped(tmp_path):
    (tmp_path / "t.csv").write_text("id,stack\nA1,\n", encoding="utf-8")

    spec = {
        "file": "t.csv",
        "primary_key": "id",
        "columns": {"id": {"type": "string"}, "stack": {"type": "int"}},
    }
    result = load_table("t", spec, tmp_path)

    type_rule = Rule(id="R02", kind="type", table="t", level="error",
                     params={}, message="{record}：{field} 不是合法整数")
    req_rule  = Rule(id="R01", kind="required", table="t", level="error",
                     params={"fields": ["stack"]}, message="{record}：{field} 不能为空")

    findings = validate_table(spec, result, [type_rule, req_rule])

    assert [f.id for f in findings] == ["R01"]

def test_type_ok_on_real_data():
    contract = load_schema(ROOT / "config" / "schema.yaml")
    spec = contract["tables"]["activities"]
    result = load_table("activities", spec, DATA)

    rule = Rule(id="R02", kind="type", table="activities", level="error",
                params={}, message="{record}：{field} 不是合法类型")

    assert validate_table(spec, result, [rule]) == []

def test_type_bad_float(tmp_path):
    (tmp_path / "t.csv").write_text("id,weight\nA1,1.5x\n", encoding="utf-8")

    spec = {
        "file": "t.csv",
        "primary_key": "id",
        "columns": {"id": {"type": "string"}, "weight": {"type": "float"}},
    }
    result = load_table("t", spec, tmp_path)

    rule = Rule(id="R02", kind="type", table="t", level="error",
                params={}, message="{record}：{field} 不是合法类型")

    findings = validate_table(spec, result, [rule])

    assert len(findings) == 1
    hit = findings[0]
    assert hit.id == "R02"
    assert hit.field == "weight"
    assert hit.value == "1.5x"
    assert hit.expected == "float"
    assert hit.record_key == "A1"
    assert hit.row == 2

def test_record_key_composite(tmp_path):
    (tmp_path / "t.csv").write_text("group_id,item_id,count\nRG-01,,3\n", encoding="utf-8")
    spec = {"file": "t.csv", "primary_key": ["group_id", "item_id"],
            "columns": {"group_id": {"type": "string"}, "item_id": {"type": "string"},
                        "count": {"type": "int"}}}
    result = load_table("t", spec, tmp_path)
    rule = Rule(id="R01", kind="required", table="t", level="error",
                params={"fields": ["item_id"]}, message="x")

    findings = validate_table(spec, result, [rule])
    assert findings[0].record_key == "RG-01+"


def test_line_nos_mismatch_raises():
    """records 与 line_nos 长度不一致 → 内部错误要立刻喊。"""
    result = LoadResult(table="t")
    result.records.append({"a": "1"})        # 1 条记录，line_nos 却是空的

    with pytest.raises(SchemaError):
        validate_table({"columns": {"a": {"type": "string"}}}, result, [])


def test_field_not_in_schema_raises():
    """规则里写的字段在 schema 里不存在（配置漂移的守门员）。"""
    result = LoadResult(table="t")
    result.records.append({"a": "1"})
    result.line_nos.append(2)
    rule = Rule(id="R02", kind="type", table="t", level="error",
                params={"fields": ["nope"]}, message="x")

    with pytest.raises(SchemaError):
        validate_table({"primary_key": "a", "columns": {"a": {"type": "string"}}}, result, [rule])


def test_unknown_type_raises():
    """schema 里的 type 拼错（params 不写 fields → 默认查所有列）。"""
    result = LoadResult(table="t")
    result.records.append({"a": "1"})
    result.line_nos.append(2)
    rule = Rule(id="R02", kind="type", table="t", level="error",
                params={}, message="x")

    with pytest.raises(SchemaError):
        validate_table({"primary_key": "a", "columns": {"a": {"type": "bool"}}}, result, [rule])
