from pathlib import Path

import pytest

from config_forge.loader import SchemaError
from config_forge.rules import load_rules

ROOT = Path(__file__).resolve().parent.parent
RULES = ROOT / "config" / "rules.yaml"


def test_load_real_rules():
    rules = load_rules(RULES)

    assert len(rules) >= 3
    assert rules[0].id == "R01"
    assert rules[0].kind == "required"
    assert rules[0].level == "error"



def test_missing_kind_raises(tmp_path):
    bad = tmp_path / "bad.yaml"           # tmp_path 是 pytest 自动给的临时目录
    bad.write_text(
        "version: 1\n"
        "rules:\n"
        "  - id: R99\n"
        "    table: items\n"
        "    level: error\n"
        "    message: '占位'\n",          # ← 故意不写 kind
        encoding="utf-8",
    )

    with pytest.raises(SchemaError) as exc:
        load_rules(bad)

    assert "kind" in str(exc.value)       # 报错信息里必须提到 kind

def test_not_a_dict_raises(tmp_path):
    bad = tmp_path / "list.yaml"
    bad.write_text("- 我不是字典\n", encoding="utf-8")

    with pytest.raises(SchemaError) as exc:
        load_rules(bad)

    assert "list" in str(exc.value)

def test_empty_file_raises(tmp_path):
    bad = tmp_path / "empty.yaml"
    bad.write_text("", encoding="utf-8")

    with pytest.raises(SchemaError):
        load_rules(bad)

def test_params_keep_original_values():
    rules = load_rules(RULES)
    by_id = {r.id: r for r in rules}

    r04 = by_id["R04-weight"]
    assert r04.params["field"] == "weight"
    assert r04.params["max"] == 1.0
    assert r04.params["min"] == 0.0

    r01 = by_id["R01"]
    assert isinstance(r01.params["fields"], list)
    assert "min" not in r01.params


def test_missing_rules_key_raises(tmp_path):
    """只有 version、没有 rules 列表 → 结构错。"""
    bad = tmp_path / "no_rules.yaml"
    bad.write_text("version: 1\n", encoding="utf-8")

    with pytest.raises(SchemaError):
        load_rules(bad)


def test_rule_item_not_dict_raises(tmp_path):
    """rules 列表里塞了字符串而不是字典。"""
    bad = tmp_path / "item_str.yaml"
    bad.write_text('version: 1\nrules:\n  - "R01"\n', encoding="utf-8")

    with pytest.raises(SchemaError):
        load_rules(bad)
