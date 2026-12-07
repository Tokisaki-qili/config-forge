from pathlib import Path

import pytest

from config_forge.loader import SchemaError, load_schema, load_table, LoadResult
from config_forge.rules import Rule, load_rules
from config_forge.validator import (HANDLERS, check_datetime_order, check_unique,
                                    validate_table)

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
    assert f.value == "1.5"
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

def _unique_result(rows):
    """rows 是 [(id值, 行号), ...]"""
    result = LoadResult(table="t")
    for value, line in rows:
        result.records.append({"id": value})
        result.line_nos.append(line)
    return result


def _uniq_result(rows):
    """rows: [(记录字典, 行号), ...]"""
    result = LoadResult(table="t")
    for record, line in rows:
        result.records.append(record)
        result.line_nos.append(line)
    return result


def _uniq_rule(**params):
    base = {"fields": ["id"]}
    base.update(params)
    return Rule(id="R07", kind="unique", table="t", level="error",
                params=base, message="x")


def test_unique_all_distinct():
    """全都不重复：一条都不报。"""
    spec = {"primary_key": "id", "columns": {"id": {"type": "string"}}}
    result = _uniq_result([({"id": "A1"}, 2), ({"id": "A2"}, 3)])

    assert validate_table(spec, result, [_uniq_rule()]) == []


def test_unique_duplicate_reports_second():
    """重复时只报"不是第一次"的那一行，并说出首次出现的位置。"""
    spec = {"primary_key": "id", "columns": {"id": {"type": "string"}}}
    result = _uniq_result([({"id": "A1"}, 2), ({"id": "A2"}, 3), ({"id": "A1"}, 4)])

    findings = validate_table(spec, result, [_uniq_rule()])

    assert len(findings) == 1
    f = findings[0]
    assert f.row == 4
    assert f.value == "A1"
    assert "第 2 行" in f.expected


def test_unique_reports_every_extra_occurrence():
    """同一个值出现 3 次 → 报 2 条（第 3 行、第 4 行各一条），首次那条不报。"""
    spec = {"primary_key": "id", "columns": {"id": {"type": "string"}}}
    result = _uniq_result([({"id": "A1"}, 2), ({"id": "A1"}, 3), ({"id": "A1"}, 4)])

    findings = validate_table(spec, result, [_uniq_rule()])

    assert [f.row for f in findings] == [3, 4]


def test_unique_skips_empty_values():
    """空值不归 unique 管（那是 R01 的活），否则多个空值会互相判重。"""
    spec = {"primary_key": "id", "columns": {"id": {"type": "string"}}}
    result = _uniq_result([({"id": ""}, 2), ({"id": ""}, 3)])

    assert validate_table(spec, result, [_uniq_rule()]) == []


def test_unique_composite_key():
    """复合键：RG-01+IT-001 重复要报，RG-01+IT-002 是另一个东西不能误判。"""
    spec = {"primary_key": ["group_id", "item_id"],
            "columns": {"group_id": {"type": "string"},
                        "item_id": {"type": "string"}}}
    rows = [
        ({"group_id": "RG-01", "item_id": "IT-001"}, 2),
        ({"group_id": "RG-01", "item_id": "IT-002"}, 3),
        ({"group_id": "RG-01", "item_id": "IT-001"}, 4),
    ]
    rule = _uniq_rule(fields=["group_id", "item_id"])

    findings = validate_table(spec, _uniq_result(rows), [rule])

    assert len(findings) == 1
    assert findings[0].row == 4
    assert findings[0].field == "group_id+item_id"
    assert findings[0].value == "RG-01+IT-001"


# ---------- R05 length / R06 enum ----------

def _len_rule(min_len=1, max_len=40, field="name"):
    return Rule(
        id="R05-activity-name", kind="length", table="activities", level="error",
        params={"field": field, "min": min_len, "max": max_len},
        message="{record}：name 长度越界",
    )


def _enum_rule(values=None, field="status"):
    return Rule(
        id="R06-activity-status", kind="enum", table="activities", level="error",
        params={"field": field, "values": ["draft", "live"] if values is None else values},
        message="{record}：status 不在允许值内",
    )


def _one_col_spec(field):
    return {
        "primary_key": "activity_id",
        "columns": {"activity_id": {"type": "string"}, field: {"type": "string"}},
    }


def _one_col_result(field, rows):
    result = LoadResult(table="activities")
    for value, line_no in rows:
        result.records.append({"activity_id": "A1", field: value})
        result.line_nos.append(line_no)
    return result


def _run_one(rule, field, rows):
    return validate_table(_one_col_spec(field), _one_col_result(field, rows), [rule])


def test_length_accepts_value_inside_range():
    """长度在 [1, 40] 内 → 不报。"""
    assert _run_one(_len_rule(), "name", [("普通活动", 2)]) == []


def test_length_boundaries_are_inclusive():
    """闭区间：长度正好 1 和正好 40 都合法（验金石），41 才报。"""
    rule = _len_rule()
    assert _run_one(rule, "name", [("a", 2)]) == []
    assert _run_one(rule, "name", [("啊" * 40, 3)]) == []
    assert len(_run_one(rule, "name", [("啊" * 41, 4)])) == 1


def test_length_reports_overflow():
    """超长 → 1 条，value 保留原始字符串，expected 写明区间。"""
    findings = _run_one(_len_rule(), "name", [("啊" * 41, 5)])

    assert len(findings) == 1
    f = findings[0]
    assert f.field == "name"
    assert f.value == "啊" * 41
    assert "[1, 40]" in f.expected
    assert f.row == 5


def test_length_skips_empty_values():
    """空值和纯空格不归 length 管（那是 R01 的活），否则同一个格子报两遍。"""
    assert _run_one(_len_rule(), "name", [("", 2), ("   ", 3)]) == []


def test_enum_accepts_allowed_value():
    """在允许列表里 → 不报。"""
    assert _run_one(_enum_rule(), "status", [("draft", 2)]) == []


def test_enum_reports_unknown_value():
    """不在列表里 → 1 条，expected 里要能看见合法值。"""
    findings = _run_one(_enum_rule(), "status", [("paused", 3)])

    assert len(findings) == 1
    assert findings[0].field == "status"
    assert findings[0].value == "paused"
    assert "draft" in findings[0].expected


def test_enum_trims_before_comparing():
    """`draft ` 带尾空格要算合法，否则策划从 Excel 拷出来的值全被误报。"""
    assert _run_one(_enum_rule(), "status", [("draft ", 2)]) == []
    assert _run_one(_enum_rule(), "status", [("  live", 3)]) == []


def test_enum_requires_non_empty_list():
    """values 写成字符串而不是列表 → SchemaError，错误里要点出规则 id。"""
    with pytest.raises(SchemaError) as exc:
        _run_one(_enum_rule(values="draft"), "status", [("draft", 2)])

    assert "R06-activity-status" in str(exc.value)
    assert "values" in str(exc.value)


def test_enum_skips_empty_values():
    """空值不归 enum 管（那是 R01 的活），否则空 status 会被误报成非法枚举。"""
    assert _run_one(_enum_rule(), "status", [("", 2)]) == []


def test_length_unknown_field_raises():
    """规则里写了 schema 中不存在的字段 → SchemaError，别静默跳过。"""
    with pytest.raises(SchemaError) as exc:
        _run_one(_len_rule(field="nope"), "name", [("普通活动", 2)])

    assert "nope" in str(exc.value)


def test_enum_unknown_field_raises():
    """同上，enum 分支也要拦（两条 raise 是各自独立的）。"""
    with pytest.raises(SchemaError) as exc:
        _run_one(_enum_rule(field="nope"), "status", [("draft", 2)])

    assert "nope" in str(exc.value)

def test_table_unique_is_registered():
    """R08 复用 check_unique 的实现，注册错了就会 KeyError/静默跳过。"""
    assert HANDLERS["table_unique"] is check_unique


# ---------- R03 regex / R09 datetime_order ----------

def _regex_rule(pattern=r"^ACT-\d{4}$", field="activity_id"):
    return Rule(
        id="R03-activity-id", kind="regex", table="activities", level="error",
        params={"field": field, "pattern": pattern},
        message="{record}：activity_id 不符合格式",
    )


def _dt_rule(start="start_time", end="end_time", params=None):
    return Rule(
        id="R09-activity-time", kind="datetime_order", table="activities", level="error",
        params=params if params is not None else {"start": start, "end": end},
        message="{record}：时间顺序错误",
    )


def _id_spec():
    return {
        "primary_key": "activity_id",
        "columns": {
            "activity_id": {"type": "string"},
            "start_time": {"type": "datetime"},
            "end_time": {"type": "datetime"},
        },
    }


def _id_result(rows):
    """rows: [(字段字典, 行号), ...]"""
    result = LoadResult(table="activities")
    for record, line_no in rows:
        full = {"activity_id": "ACT-0001"}
        full.update(record)
        result.records.append(full)
        result.line_nos.append(line_no)
    return result


def test_regex_accepts_matching_value():
    """ACT-0001 完全匹配 → 不报。"""
    rows = [({"activity_id": "ACT-0001"}, 2)]
    assert validate_table(_id_spec(), _id_result(rows), [_regex_rule()]) == []


def test_regex_rejects_short_value():
    """ACT5 不匹配 → 1 条，expected 里能看到格式要求。"""
    rows = [({"activity_id": "ACT5"}, 3)]
    findings = validate_table(_id_spec(), _id_result(rows), [_regex_rule()])

    assert len(findings) == 1
    assert findings[0].field == "activity_id"
    assert findings[0].value == "ACT5"
    assert "ACT-" in findings[0].expected


def test_regex_is_full_match_not_prefix_match():
    """验金石：ACT-12345（5 位数字）必须报错。
    如果用 re.match 只要求"开头匹配"，这里会漏。"""
    rows = [({"activity_id": "ACT-12345"}, 4)]
    findings = validate_table(_id_spec(), _id_result(rows), [_regex_rule()])

    assert len(findings) == 1


def test_regex_skips_empty_values():
    """空值和纯空格不归 regex 管（那是 R01 的活）。"""
    rows = [({"activity_id": ""}, 2), ({"activity_id": "   "}, 3)]
    assert validate_table(_id_spec(), _id_result(rows), [_regex_rule()]) == []


def test_regex_invalid_pattern_raises():
    """pattern 写成非法正则 → SchemaError，别让 re.error 冒到策划面前。"""
    rows = [({"activity_id": "ACT-0001"}, 2)]
    with pytest.raises(SchemaError) as exc:
        validate_table(_id_spec(), _id_result(rows), [_regex_rule(pattern="[unclosed")])

    assert "R03-activity-id" in str(exc.value)


def test_datetime_order_accepts_correct_order():
    rows = [({"start_time": "2026-10-01T09:00:00", "end_time": "2026-10-01T10:00:00"}, 2)]
    assert validate_table(_id_spec(), _id_result(rows), [_dt_rule()]) == []


def test_datetime_order_rejects_equal_times():
    """相等也算错：rules.md 写的是 end <= start 就报。"""
    rows = [({"start_time": "2026-10-01T10:00:00", "end_time": "2026-10-01T10:00:00"}, 3)]
    findings = validate_table(_id_spec(), _id_result(rows), [_dt_rule()])

    assert len(findings) == 1


def test_datetime_order_rejects_reversed_times():
    """end 早于 start → 1 条，field 指向 end_time。"""
    rows = [({"start_time": "2026-10-04T10:00:00", "end_time": "2026-10-04T00:00:00"}, 4)]
    findings = validate_table(_id_spec(), _id_result(rows), [_dt_rule()])

    assert len(findings) == 1
    assert findings[0].field == "end_time"
    assert findings[0].value == "2026-10-04T00:00:00"


def test_datetime_order_skips_unparsable_time():
    """时间格式错 → 闭嘴（那是 R02 的活，否则同一个格子报两遍）。"""
    rows = [({"start_time": "2026/10/01 10:00:00", "end_time": "2026-10-01T10:00:00"}, 5)]
    assert validate_table(_id_spec(), _id_result(rows), [_dt_rule()]) == []


def test_datetime_order_requires_both_params():
    """只给 start 不给 end → SchemaError，报错里点出规则 id。"""
    rows = [({"start_time": "2026-10-01T09:00:00", "end_time": "2026-10-01T10:00:00"}, 2)]
    with pytest.raises(SchemaError) as exc:
        validate_table(_id_spec(), _id_result(rows), [_dt_rule(params={"start": "start_time"})])

    assert "R09-activity-time" in str(exc.value)


def test_datetime_order_is_registered():
    """R09 注册遗漏 → CLI 只会打一行 [skip]，测试没人管。"""
    assert HANDLERS["datetime_order"] is check_datetime_order


def test_regex_requires_pattern_param():
    """规则里没写 pattern（或写成空串）→ SchemaError，错误里带规则 id。"""
    rows = [({"activity_id": "ACT-0001"}, 2)]
    rule = _regex_rule()
    rule.params.pop("pattern")

    with pytest.raises(SchemaError) as exc:
        validate_table(_id_spec(), _id_result(rows), [rule])

    assert "R03-activity-id" in str(exc.value)
    assert "pattern" in str(exc.value)


def test_regex_unknown_field_raises():
    rows = [({"activity_id": "ACT-0001"}, 2)]
    with pytest.raises(SchemaError) as exc:
        validate_table(_id_spec(), _id_result(rows), [_regex_rule(field="nope")])

    assert "nope" in str(exc.value)


def test_datetime_order_unknown_field_raises():
    rows = [({"start_time": "2026-10-01T09:00:00", "end_time": "2026-10-01T10:00:00"}, 2)]
    with pytest.raises(SchemaError) as exc:
        validate_table(_id_spec(), _id_result(rows), [_dt_rule(start="nope")])

    assert "nope" in str(exc.value)


def test_datetime_order_skips_empty_fields():
    """一端为空 → 不归 R09 管（空值归 R01），别拿空串去 strptime。"""
    rows = [({"start_time": "", "end_time": "2026-10-01T10:00:00"}, 2)]
    assert validate_table(_id_spec(), _id_result(rows), [_dt_rule()]) == []
