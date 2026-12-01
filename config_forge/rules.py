from pathlib import Path
from dataclasses import dataclass
import yaml
from typing import Any
from config_forge.loader import SchemaError

REQUIRED_KEYS = ("id", "kind", "table", "level", "message")

@dataclass
class Finding:
    id: str          # 规则编号，如 "R01"
    kind: str        # 规则种类，如 "required"
    table: str       # 表名，如 "activities"
    row: int         # 文件第几行（就是 loader 的 line_no）
    record_key: str  # 这条记录的主键值，如 "ACT-0003"（方便策划定位）
    field: str       # 哪个字段，如 "name"
    value: str       # 实际值
    expected: str    # 期望什么
    level: str       # "error" / "warn"


@dataclass
class Rule:
    id: str
    kind: str
    table: str
    level: str
    params: dict[str, Any]   # 各 kind 自己的参数全塞这里
    message: str             # 模板，含 {record}{field}{value}

def load_rules(path: str | Path):
    path = Path(path)

    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    if not isinstance(data, dict):
        raise SchemaError(f"{path.name}不是字典，实际是{type(data).__name__}")

    items = data.get("rules")
    if not isinstance(items, list) or not items:
        raise SchemaError(f"{path.name}缺少rules列表或者列表为空")

    rules: list[Rule] = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            raise SchemaError(f"{path.name}第{idx+1}条规则不是字典，实际是{type(item).__name__}")

        missing_keys = [k for k in REQUIRED_KEYS if k not in item]
        if missing_keys:
            raise SchemaError(f"{path.name}第{idx+1}条规则缺少必要字段：{missing_keys}")

        rules.append(Rule(
            id=item["id"],
            kind=item["kind"],
            table=item["table"],
            level=item["level"],
            params={k: v for k, v in item.items() if k not in REQUIRED_KEYS},
            message=item["message"]
        ))

    return rules



