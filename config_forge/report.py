"""把校验结果整理成 JSON 报告（report.json）。

这个模块只做两件事：
    build_report()  把"内存里的结果"翻译成"能被 json 序列化的 dict"
    write_report()  把 dict 写成文件
它不读文件、不校验、不打印 —— 只做"翻译"和"落盘"。
"""
from __future__ import annotations

import json
from dataclasses import asdict          #把 dataclass 转成 dict
from pathlib import Path

from config_forge.loader import LoadResult
from config_forge.rules import Finding


def build_report(results: dict[str, LoadResult], findings: list[Finding],
                 stats: dict | None = None) -> dict:
    """参数：每张表的结果 + 全部规则发现（+ 可选的规则运行统计）。

    返回：可以直接 json.dumps 的字典。
    """

    # ① 每张表一行统计
    tables: dict[str, dict[str, int]] = {}
    for name, result in results.items():                      # 遍历"表名 → LoadResult"
        table_findings = [f for f in findings if f.table == name]  # 只看属于这张表的 Finding
        errors = (
            sum(1 for e in result.errors if e.level == "error")     # loader 的解析错
            + sum(1 for f in table_findings if f.level == "error")  # 规则层的错
        )
        warnings = (
            sum(1 for e in result.errors if e.level != "error")     # ParseError 用 warning
            + sum(1 for f in table_findings if f.level != "error")  # Finding 用 warn
        )
        tables[name] = {"rows": result.row_count, "errors": errors, "warnings": warnings}  # 三个数字：rows / errors / warnings

    # ② loader 层的解析错单独存一份（ParseError 和 Finding 是两个类，字段不同）
    parse_errors = [asdict(e) for r in results.values() for e in r.errors]

    # ③ 汇总（整张报告最上面那行）
    summary = {
        "tables": len(results),
        "rows": sum(r.row_count for r in results.values()),
        "errors": sum(1 for e in parse_errors if e["level"] == "error")
        + sum(1 for f in findings if f.level == "error"),
        "warnings": sum(1 for e in parse_errors if e["level"] != "error")
        + sum(1 for f in findings if f.level != "error"),
    }

    # ④ 四个键，交给 write_report
    report: dict = {
        "summary": summary,
        "tables": tables,
        "parse_errors": parse_errors,
        "findings": [asdict(f) for f in findings],
    }

    # ⑤ 度量：给了 stats 才写，保持旧报告格式兼容
    if stats:
        report["stats"] = {
            rid: {"kind": st.kind, "runs": st.runs, "hits": st.hits,
                  "ms": round(st.ms, 3)}
            for rid, st in sorted(stats.items())
        }

    return report


def write_report(report: dict, path: Path) -> None:
    """把 report 字典写成 UTF-8 的 JSON 文件。"""
    text = json.dumps(report, ensure_ascii=False, indent=2)            # 两个参数：中文不转义 + 缩进
    path.write_text(text, encoding="utf-8")                            # 编码 utf-8
