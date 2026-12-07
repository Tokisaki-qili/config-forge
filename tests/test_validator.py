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


def _range_spec():
    return {
        "primary_key": "id",
        "columns": {"id": {"type": "string"}, "weight": {"type": "float"}},
    }


def _range_result(weight):
    result = LoadResult(table="t")
    result.records.append({"id": "A1", "weight": weight})
    result.line_nos.append(2)
    return result


def _range_rule(**params):
    base = {"field": "weight", "min": 0.0, "max": 1.0}
    base.update(params)
    return Rule(id="R04", kind="range", table="t", level="error",
                params=base, message="x")


def test_range_ok():
    """区间中间的值：不报。"""
    findings = validate_table(_range_spec(), _range_result("0.5"), [_range_rule()])
    assert findings == []


def test_range_boundaries_are_valid():
    """闭区间：0.0 和 1.0 都算合法。"""
    for raw in ("0.0", "1.0"):
        findings = validate_table(_range_spec(), _range_result(raw), [_range_rule()])
        assert findings == [], f"{raw} 不该报错"


def test_range_over_max():
    """1.5 越界：一条 error，value 保留原始字符串，expected 给区间。"""
    findings = validate_table(_range_spec(), _range_result("1.5"), [_range_rule()])
    assert len(findings) == 1
    f = findings[0]
    assert f.id == "R04"
    assert f.field == "weight"
    assert f.value == "1.5"          # 是字符串，不是 float
    assert f.expected == "[0.0, 1.0]"
    assert f.row == 2
    assert f.record_key == "A1"


def test_range_skips_empty_value():
    """空值不归 range 管（那是 R01 的活）。"""
    findings = validate_table(_range_spec(), _range_result(""), [_range_rule()])
    assert findings == []


def test_range_skips_bad_number():
    """转不成数字不归 range 管（那是 R02 的活）。"""
    findings = validate_table(_range_spec(), _range_result("abc"), [_range_rule()])
    assert findings == []


def test_range_rejects_bool_min():
    """min: true 是配置错，必须响亮地失败（bool 不能当数字用）。"""
    with pytest.raises(SchemaError):
        validate_table(_range_spec(), _range_result("0.5"), [_range_rule(min=True)])


def test_range_rejects_non_numeric_field():
    """规则配到字符串列 = 配置错，要报出来。"""
    with pytest.raises(SchemaError):
        validate_table(_range_spec(), _range_result("0.5"), [_range_rule(field="id")])


def test_range_without_field_checks_declared_columns():
    """规则既不写 field 也不写 fields → 回退到 schema 里的全部列。"""
    spec = {"primary_key": "weight", "columns": {"weight": {"type": "float"}}}
    result = LoadResult(table="t")
    result.records.append({"weight": "0.5"})
    result.line_nos.append(2)
    rule = Rule(id="R04", kind="range", table="t", level="error",
                params={"min": 0.0, "max": 1.0}, message="x")

    assert validate_table(spec, result, [rule]) == []


def test_range_field_not_in_schema_raises():
    """规则里写的字段 schema 里没有 → 配置漂移，立刻报。"""
    rule = Rule(id="R04", kind="range", table="t", level="error",
                params={"field": "nope", "min": 0.0, "max": 1.0}, message="x")

    with pytest.raises(SchemaError):
        validate_table(_range_spec(), _range_result("0.5"), [rule])
