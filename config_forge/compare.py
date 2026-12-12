"""比对"本地 CSV"与"服务端下发 JSON"的配置一致性。

这个模块只回答一个问题：玩家看到的配置，和服务端实际用的配置，是不是同一份？

服务端 JSON 约定（写死在这里，别散落在具体代码里）：
    {"tables": {"items": [{"item_id": "IT-001", ...}, ...]}}
    - 顶层必须有 tables
    - 行对象的字段名与 schema.yaml 一致
    - 服务端可以多出字段（如 _id / updated_at），只比 schema 声明过的列
"""
from __future__ import annotations

import json
from pathlib import Path

from config_forge.loader import LoadResult, SchemaError
from config_forge.rules import Finding
from config_forge.validator import make_record_key

RULE_ID = "C-01"          # 这条规则不属于业务规则，单独给个编号


def load_server(path: Path) -> dict[str, list[dict]]:
    """读服务端 JSON，返回 {表名: [行字典]}。格式不对一律抛 SchemaError。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SchemaError(f"服务端配置文件不存在：{path}")
    except UnicodeError as exc:
        raise SchemaError(f"服务端配置不是 UTF-8：{exc}")
    except json.JSONDecodeError as exc:
        raise SchemaError(f"服务端配置不是合法 JSON：第 {exc.lineno} 行 {exc.msg}")

    if not isinstance(data, dict) or not isinstance(data.get("tables"), dict):
        raise SchemaError('服务端配置格式错误：顶层需要 {"tables": {...}}')

    result: dict[str, list[dict]] = {}
    for name, rows in data["tables"].items():
        if not isinstance(rows, list):
            raise SchemaError(f"服务端配置里 {name} 必须是数组")
        for row in rows:
            if not isinstance(row, dict):
                raise SchemaError(f"服务端配置里 {name} 的某一行不是字典")
        result[name] = rows
    return result


def compare_table(table: str, spec: dict, local: LoadResult, server_rows: list[dict]) -> list[Finding]:
    """比对一张表，返回差异清单（没有差异就是空列表）。"""
    pk = spec["primary_key"]
    columns = spec["columns"]

    # 主键必须先校验：缺主键的行会变成 "" ，后面会误判成"全都对不上"
    for row in server_rows:
        if not all(k in row for k in (pk if isinstance(pk, list) else [pk])):
            raise SchemaError(f"服务端配置里 {table} 有一条记录缺少主键字段 {pk}")

    # ① 建索引：主键 → (本地行号, 记录) / (服务端记录)
    local_index = {
        make_record_key(spec, row): (line_no, row)
        for line_no, row in zip(local.line_nos, local.records)  # 用 make_record_key(spec, r) 做主键，值里要带行号
    }
    server_index = {make_record_key(spec, row): row for row in server_rows}     # 同上，只要记录

    findings: list[Finding] = []

    # ② 服务端少一条 → error
    for key in sorted(local_index):
        if key not in server_index:
            line_no, _ = local_index[key]          # ← 关键：从索引里取出本地行号
            findings.append(Finding(
                id=RULE_ID, kind="consistency", table=table, row=line_no,
                record_key=key, field=str(pk), value="(服务端缺失)",
                expected="服务端应有这条记录", level="error",
            ))

    # ③ 服务端多一条 → warn
    for key in sorted(server_index):
        if key not in local_index:
            findings.append(Finding(
                id=RULE_ID, kind="consistency", table=table, row=0,
                record_key=key, field=str(pk), value=key,
                expected="本地没有这条记录", level="warn",
            ))

    # ④ 字段值差异（只比 schema 声明过的列）
    for key, (line_no, row) in local_index.items():
        server_row = server_index.get(key)
        if server_row is None:
            continue
        for col in columns:
            mine = str(row.get(col, "")).strip()
            theirs = str(server_row.get(col, "")).strip()
            if mine != theirs:
                findings.append(Finding(
                    id=RULE_ID, kind="consistency", table=table, row=line_no,
                    record_key=key, field=col, value=theirs,
                    expected=f"本地为「{mine}」", level="error",
                ))

    return findings
