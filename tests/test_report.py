import json

from config_forge.loader import LoadResult, ParseError
from config_forge.report import build_report, write_report
from config_forge.rules import Finding


def _finding(level="error"):
    return Finding(id="R01", kind="required", table="items", row=2,
                   record_key="X", field="a", value="", expected="非空",
                   level=level)


def test_build_report_counts():
    """数字要分得清：loader 的 warning 和规则层的 warn 都算警告。"""
    result = LoadResult(table="items")
    result.records = [{"a": "1"}, {"a": "2"}]
    result.line_nos = [2, 3]
    result.errors.append(ParseError(file="items.csv", line_no=1, column="a",
                                    raw_value="", message="表头多列",
                                    level="warning"))

    report = build_report({"items": result}, [_finding(), _finding(level="warn")])

    assert report["summary"] == {"tables": 1, "rows": 2, "errors": 1, "warnings": 2}
    assert report["tables"]["items"] == {"rows": 2, "errors": 1, "warnings": 2}


def test_parse_errors_are_dicts():
    """ParseError 必须变成 dict，否则 json.dumps 会炸。"""
    result = LoadResult(table="items")
    result.errors.append(ParseError(file="items.csv", line_no=1, column="a",
                                    raw_value="", message="x", level="error"))

    report = build_report({"items": result}, [])

    assert len(report["parse_errors"]) == 1
    assert isinstance(report["parse_errors"][0], dict)
    assert report["parse_errors"][0]["file"] == "items.csv"


def test_write_report_keeps_chinese(tmp_path):
    """存盘时中文要原样，不能变成 \\u4e2d\\u6587。"""
    path = tmp_path / "report.json"
    report = {"summary": {"errors": 1}, "note": "中文"}

    write_report(report, path)

    text = path.read_text(encoding="utf-8")
    assert json.loads(text) == report
    assert "中文" in text          # ensure_ascii=False 生效的铁证
