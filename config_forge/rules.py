from pathlib import Path
from dataclasses import dataclass
import yaml
from typing import Any
from config_forge.loader import SchemaError

REQUIRED_KEYS = ("id", "kind", "table", "level", "message")

@dataclass
class Finding:
    """
    一条校验发现（不是异常，是"报告条目"）。

    九个字段：
        id / kind / table   来自规则本身
        row                 数据所在行号（表头是 1）
        record_key          记录标识，主键值；复合主键拼成 "RG-01+IT-001"
        field / value       出问题的字段与原始值
        expected            期望是什么（"非空" / "[0.0, 1.0]" / "在 reward_groups 中存在"）
        level               "error" 或 "warn"

    注意：loader 的 ParseError 用 "warning"，这里用 "warn"，
    汇总时两个词都要算成警告。
    """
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
    """
    一条规则配置（rules.yaml 里的一条）。

    固定五个字段：id / kind / table / level / message。
    其余所有键都原样装进 params —— 所以 R04 有 min/max、R01 有 fields、
    R10 有 target_table，都不用改这个类（加规则只改 YAML 的前提）。
    """
    id: str
    kind: str
    table: str
    level: str
    params: dict[str, Any]   # 各 kind 自己的参数全塞这里
    message: str             # 模板，含 {record}{field}{value}

def load_rules(path: str | Path):
    """
    读 rules.yaml → list[Rule]。

    用法：
        rules = load_rules("config/rules.yaml")
        usable = [r for r in rules if r.table == "activities"]

    缺 id/kind/table/level/message 或缺 rules 列表 → raise SchemaError。
    """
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



