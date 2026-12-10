from pathlib import Path

import pytest

from config_forge.loader import SchemaError, load_schema, load_table, LoadResult
from config_forge.rules import Rule, load_rules
from config_forge.validator import (HANDLERS, TABLE_HANDLERS, Context, check_datetime_order,
                                    check_foreign_key, check_overlap, check_unique,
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


# ---------- R10 foreign_key / R11 overlap ----------

def _fk_contract():
    return {"tables": {
        "activities": {
            "primary_key": "activity_id",
            "columns": {"activity_id": {"type": "string"},
                        "reward_group": {"type": "string"}},
        },
        "reward_groups": {
            "primary_key": ["group_id", "item_id"],
            "columns": {"group_id": {"type": "string"},
                        "item_id": {"type": "string"},
                        "count": {"type": "int"}},
        },
    }}


def _fk_spec():
    return _fk_contract()["tables"]["activities"]


def _fk_rule(**over):
    params = {"field": "reward_group", "target_table": "reward_groups",
              "target_field": "group_id"}
    params.update(over)
    return Rule(id="R10-activity-reward", kind="foreign_key", table="activities",
                level="error", params=params,
                message="{record}：reward_group 不存在")


def _rg_result(keys):
    result = LoadResult(table="reward_groups")
    for i, key in enumerate(keys, start=2):
        result.records.append({"group_id": key, "item_id": "IT-001", "count": "1"})
        result.line_nos.append(i)
    return result


def _act_result(pairs):
    """pairs: [(reward_group, line_no), ...]"""
    result = LoadResult(table="activities")
    for i, (rg, line_no) in enumerate(pairs, start=1):
        result.records.append({"activity_id": f"ACT-{i:04d}", "reward_group": rg})
        result.line_nos.append(line_no)
    return result


def _run_fk(rule, rows, target_keys=("RG-01", "RG-02")):
    ctx = Context(contract=_fk_contract(),
                  tables={"reward_groups": _rg_result(target_keys)})
    return validate_table(_fk_spec(), _act_result(rows), [rule], ctx)


def test_foreign_key_passes_when_key_exists():
    findings = _run_fk(_fk_rule(), [("RG-01", 2), ("RG-02", 3)])

    assert findings == []


def test_foreign_key_reports_missing_key():
    findings = _run_fk(_fk_rule(), [("RG-09", 4)])

    assert len(findings) == 1
    assert findings[0].field == "reward_group"
    assert findings[0].value == "RG-09"
    assert "reward_groups" in findings[0].expected
    assert findings[0].row == 4


def test_foreign_key_skips_empty_value():
    """空值归 R01，外键不开口。"""
    findings = _run_fk(_fk_rule(), [("", 2), ("   ", 3)])

    assert findings == []


def test_foreign_key_set_is_reused_across_rows():
    """一好一坏两行：好行不算，坏行算一条（键集合只建一次也没算错）。"""
    findings = _run_fk(_fk_rule(), [("RG-01", 2), ("RG-99", 3)])

    assert len(findings) == 1
    assert findings[0].value == "RG-99"


def test_foreign_key_requires_all_params():
    rule = _fk_rule()
    rule.params.pop("target_field")

    with pytest.raises(SchemaError) as exc:
        _run_fk(rule, [("RG-01", 2)])

    assert "target_field" in str(exc.value)


def test_foreign_key_target_table_not_loaded_raises():
    rule = _fk_rule(target_table="nope")
    ctx = Context(contract=_fk_contract(), tables={})

    with pytest.raises(SchemaError) as exc:
        validate_table(_fk_spec(), _act_result([("RG-01", 2)]), [rule], ctx)

    assert "nope" in str(exc.value)


def test_foreign_key_target_field_not_in_schema_raises():
    rule = _fk_rule(target_field="nope")

    with pytest.raises(SchemaError) as exc:
        _run_fk(rule, [("RG-01", 2)])

    assert "nope" in str(exc.value)


def _ov_spec():
    return {
        "primary_key": "activity_id",
        "columns": {
            "activity_id": {"type": "string"},
            "type": {"type": "string"},
            "status": {"type": "string"},
            "start_time": {"type": "datetime"},
            "end_time": {"type": "datetime"},
        },
    }


def _ov_rule(**over):
    params = {"start": "start_time", "end": "end_time",
              "group_by": "type", "statuses": ["review", "live"]}
    params.update(over)
    return Rule(id="R11-activity-overlap", kind="overlap", table="activities",
                level="error", params=params, message="{record}：时间重叠")


def _ov_result(rows):
    """rows: [(id, type, status, start, end), ...]"""
    result = LoadResult(table="activities")
    for i, (aid, typ, status, start, end) in enumerate(rows, start=2):
        result.records.append({"activity_id": aid, "type": typ, "status": status,
                               "start_time": start, "end_time": end})
        result.line_nos.append(i)
    return result


def _run_ov(rule, rows):
    return validate_table(_ov_spec(), _ov_result(rows), [rule])


def test_overlap_passes_when_disjoint():
    rows = [("ACT-0001", "festival", "live", "2026-10-01T00:00:00", "2026-10-02T00:00:00"),
            ("ACT-0002", "festival", "live", "2026-10-03T00:00:00", "2026-10-04T00:00:00")]

    assert _run_ov(_ov_rule(), rows) == []


def test_overlap_prev_trap_reports_each_against_the_longest():
    """A[01-07] 里套着 B[02-03] 和 C[04-05]：必须报 2 条，且都对着 ACT-0001。
    prev 若在前一步被换成 B，C 就会漏报。"""
    rows = [("ACT-0001", "festival", "live", "2026-10-01T00:00:00", "2026-10-07T00:00:00"),
            ("ACT-0002", "festival", "live", "2026-10-02T00:00:00", "2026-10-03T00:00:00"),
            ("ACT-0003", "festival", "live", "2026-10-04T00:00:00", "2026-10-05T00:00:00")]

    findings = _run_ov(_ov_rule(), rows)

    assert len(findings) == 2
    assert all("ACT-0001" in f.expected for f in findings)


def test_overlap_ignores_non_review_live_rows():
    """draft/offline 不参与：草稿本来就会改时间。"""
    rows = [("ACT-0001", "festival", "live", "2026-10-01T00:00:00", "2026-10-07T00:00:00"),
            ("ACT-0002", "festival", "draft", "2026-10-02T00:00:00", "2026-10-03T00:00:00")]

    assert _run_ov(_ov_rule(), rows) == []


def test_overlap_ignores_unparsable_time():
    """时间格式坏 → 归 R02，这里不开口。"""
    rows = [("ACT-0001", "festival", "live", "2026-10-01T00:00:00", "2026-10-07T00:00:00"),
            ("ACT-0002", "festival", "live", "2026/10/02 00:00:00", "2026-10-03T00:00:00")]

    assert _run_ov(_ov_rule(), rows) == []


def test_overlap_different_group_does_not_clash():
    """同为 live 但 type 不同 → 不算重叠。"""
    rows = [("ACT-0001", "festival", "live", "2026-10-01T00:00:00", "2026-10-07T00:00:00"),
            ("ACT-0002", "daily_week", "live", "2026-10-02T00:00:00", "2026-10-03T00:00:00")]

    assert _run_ov(_ov_rule(), rows) == []


def test_overlap_unknown_field_raises():
    rule = _ov_rule(start="nope")

    with pytest.raises(SchemaError) as exc:
        _run_ov(rule, [])

    assert "nope" in str(exc.value)


def test_new_handlers_are_registered():
    """R10 进 HANDLERS、R11 进 TABLE_HANDLERS，注册错表会按错签名调用。"""
    assert HANDLERS["foreign_key"] is check_foreign_key
    assert TABLE_HANDLERS["overlap"] is check_overlap


def test_foreign_key_own_field_not_in_schema_raises():
    """本表的字段写错（不是目标字段）→ SchemaError，别静默查空。"""
    rule = _fk_rule(field="nope")

    with pytest.raises(SchemaError) as exc:
        _run_fk(rule, [("RG-01", 2)])

    assert "nope" in str(exc.value)


def test_overlap_unknown_group_field_raises():
    rule = _ov_rule(group_by="nope")

    with pytest.raises(SchemaError) as exc:
        _run_ov(rule, [])

    assert "nope" in str(exc.value)


def test_overlap_skips_rows_with_empty_time():
    """一端为空 → 归 R01，别拿空串去 strptime。"""
    rows = [("ACT-0001", "festival", "live", "2026-10-01T00:00:00", "2026-10-07T00:00:00"),
            ("ACT-0002", "festival", "live", "", "2026-10-03T00:00:00")]

    assert _run_ov(_ov_rule(), rows) == []

def _st_rule(
    threshold: float = 0.95,
    exclude: tuple[str, ...] = ("festival",),
    upper: float | None = 1.0,
) -> Rule:
    params = {"field": "weight", "threshold": threshold,
              "exclude_types": list(exclude)}
    if upper is not None:
        params["upper"] = upper
    return Rule(
        id="R12-activity-weight", kind="soft_threshold", table="activities", level="warn",
        params=params,
        message="{record}：非节日活动 weight={value}",
    )


def _st_spec():
    return {
        "primary_key": "activity_id",
        "columns": {
            "activity_id": {"type": "string"},
            "type": {"type": "string"},
            "weight": {"type": "float"},
        },
    }


def _st_result(rows):
    """rows: [(activity_id, type, weight), ...]"""
    result = LoadResult(table="activities")
    for i, (aid, typ, weight) in enumerate(rows, start=2):
        result.records.append({"activity_id": aid, "type": typ, "weight": str(weight)})
        result.line_nos.append(i)
    return result


def _run_st(rule, rows):
    return validate_table(_st_spec(), _st_result(rows), [rule])

def test_soft_threshold_warns_when_above():
    """weight=0.98 + type=event → 1 条，level 是 warn"""
    rows = [("ACT-0001", "event", 0.98)]

    findings = _run_st(_st_rule(), rows)
    assert len(findings) == 1
    assert findings[0].level == "warn"

def test_soft_threshold_exactly_at_threshold_warns():
    """weight=0.95 → 也要报（>= 不是 >）"""
    rows = [("ACT-0001", "event", 0.95)]

    findings = _run_st(_st_rule(), rows)
    assert len(findings) == 1
    assert findings[0].level == "warn"

def test_soft_threshold_below_threshold_passes():
    """weight=0.94 → 0 条"""
    rows = [("ACT-0001", "event", 0.94)]

    findings = _run_st(_st_rule(), rows)
    assert len(findings) == 0

def test_soft_threshold_excludes_festival():
    """festival + weight=0.99 → 0 条"""
    rows = [("ACT-0001", "festival", 0.99)]

    findings = _run_st(_st_rule(), rows)
    assert len(findings) == 0

def test_soft_threshold_skips_empty_weight():
    """weight="" → 0 条，而且不许崩"""
    rows = [("ACT-0001", "event", "")]

    findings = _run_st(_st_rule(), rows)
    assert len(findings) == 0


def test_soft_threshold_skips_value_above_upper():
    """weight=1.5 已越界，归 R04；R12 不能再报一遍（rules.md 第 3 条：别刷屏）。"""
    rows = [("ACT-0001", "event", 1.5)]

    assert _run_st(_st_rule(), rows) == []


def test_soft_threshold_upper_boundary_still_warns():
    """正好等于 upper=1.0 → 仍要报（边界判断用 >，不是 >=）。"""
    rows = [("ACT-0001", "event", 1.0)]

    assert len(_run_st(_st_rule(), rows)) == 1


def test_soft_threshold_without_upper_always_warns():
    """YAML 没写 upper 时保持旧行为：超多少都报，不静默丢。"""
    rows = [("ACT-0001", "event", 1.5)]

    assert len(_run_st(_st_rule(upper=None), rows)) == 1


def test_soft_threshold_requires_field_params():
    """field 和 fields 都没写 → SchemaError，别静默返回空列表。"""
    rule = _st_rule()
    rule.params.pop("field")

    with pytest.raises(SchemaError) as exc:
        _run_st(rule, [("ACT-0001", "event", 0.98)])

    assert "R12-activity-weight" in str(exc.value)


def test_soft_threshold_skips_non_numeric_weight():
    """weight='abc' → 归 R02，这里闭嘴（不然同一个格子报两遍）。"""
    rows = [("ACT-0001", "event", "abc")]

    assert _run_st(_st_rule(), rows) == []
