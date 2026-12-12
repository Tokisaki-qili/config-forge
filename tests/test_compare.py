import json

import pytest

from config_forge.compare import compare_table, load_server
from config_forge.loader import LoadResult, SchemaError

SPEC = {
    "file": "items.csv",
    "primary_key": "item_id",
    "columns": {"item_id": {"type": "string"}, "name": {"type": "string"}},
}


def _local(rows, line_nos=None):
    result = LoadResult(table="items")
    result.records = rows
    result.line_nos = line_nos or list(range(2, 2 + len(rows)))
    return result


def test_identical_returns_nothing():
    rows = [{"item_id": "IT-001", "name": "金币"}]
    assert compare_table("items", SPEC, _local(rows), rows) == []


def test_server_missing_row_is_error():
    local = _local([{"item_id": "IT-001", "name": "金币"}, {"item_id": "IT-002", "name": "钻石"}])
    findings = compare_table("items", SPEC, local, [{"item_id": "IT-001", "name": "金币"}])
    assert len(findings) == 1
    assert findings[0].level == "error"
    assert findings[0].record_key == "IT-002"
    assert findings[0].row == 3          # 第二条数据的行号


def test_server_extra_row_is_warn():
    findings = compare_table("items", SPEC, _local([{"item_id": "IT-001", "name": "金币"}]),
                             [{"item_id": "IT-001", "name": "金币"}, {"item_id": "IT-002", "name": "钻石"}])
    assert len(findings) == 1
    assert findings[0].level == "warn"
    assert findings[0].record_key == "IT-002"


def test_field_value_differs():
    findings = compare_table("items", SPEC, _local([{"item_id": "IT-001", "name": "金币"}]),
                             [{"item_id": "IT-001", "name": "金币 "}])   # 末尾空格，strip 后相同
    assert findings == []

    findings = compare_table("items", SPEC, _local([{"item_id": "IT-001", "name": "金币"}]),
                             [{"item_id": "IT-001", "name": "钻石"}])
    assert len(findings) == 1
    assert findings[0].field == "name"
    assert findings[0].value == "钻石"            # 服务端实际值
    assert "金币" in findings[0].expected         # 本地值


def test_server_row_without_primary_key_raises():
    with pytest.raises(SchemaError):
        compare_table("items", SPEC, _local([{"item_id": "IT-001", "name": "金币"}]),
                      [{"name": "没有主键"}])


def test_bad_json_raises_not_crashes(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{不是 json", encoding="utf-8")
    with pytest.raises(SchemaError):
        load_server(bad)

    wrong_shape = tmp_path / "wrong.json"
    wrong_shape.write_text('{"rows": []}', encoding="utf-8")
    with pytest.raises(SchemaError):
        load_server(wrong_shape)
