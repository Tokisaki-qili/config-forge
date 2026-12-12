from config_forge.rules import Finding, load_rules
from config_forge.compare import compare_table, load_server
from config_forge.validator import HANDLERS, TABLE_HANDLERS, Context, validate_table
import argparse
import sys
from pathlib import Path

import yaml

from config_forge.loader import SchemaError, load_schema, load_table
from config_forge.report import build_report, write_report


def build_parser() -> argparse.ArgumentParser:
    """
    登记命令行参数：--schema / --data / --rules（都可带默认值）。
    """
    parser = argparse.ArgumentParser(
        prog="config_forge",
        description="读取配置表，输出统计数据"
    )
    parser.add_argument("--schema", required=True, type=Path, help="schema.yaml的路径 例如：config/schema.yaml")
    parser.add_argument("--data", default=Path("data"), type=Path, help="数据表所在目录，默认 data")
    parser.add_argument("--server", type=Path, default=None, help="服务端下发的配置 JSON，给了就比对一致性")
    parser.add_argument("--out", type=Path, default=None, help="把报告写成 JSON 文件（默认不写）")
    parser.add_argument("--rules", type=Path, default=Path("config/rules.yaml"),help="规则文件路径（默认 config/rules.yaml）")
    parser.add_argument("--stats", action="store_true", help="打印每条规则的调用次数、命中数与耗时")
    return parser


def _configure_utf8(stream) -> None:
    """
    把输出流切成 UTF-8，防 Windows 控制台 GBK 把中文打成乱码。

    用 getattr 取 reconfigure，是为了让 Pylance 不报"TextIO 没有该属性"。
    """
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is None:
        return
    try:
        reconfigure(encoding="utf-8")
    except (AttributeError, TypeError, ValueError):
        pass


def main(argv: list[str] | None = None) -> int:
    """
    手写入口，返回退出码（0 = 干净，1 = 有 error，2 = 文件/配置问题）。

    流程：读 schema → 读全部表 → 读规则 → 建 Context → 逐表校验 → 打报告。
    所有异常在这里被翻译成人话，接住后 return 2，不再往上抛。
    """
    _configure_utf8(sys.stdout)
    _configure_utf8(sys.stderr)

    args = build_parser().parse_args(argv)

    try:
        contract = load_schema(args.schema)
    except FileNotFoundError:
        print(f"schema 文件不存在：{args.schema}", file=sys.stderr)
        return 2
    except yaml.YAMLError as exc:
        print(f"schema 不是合法的 YAML：{exc}", file=sys.stderr)
        return 2
    except (SchemaError, OSError, UnicodeError) as exc:
        print(f"读取 schema 失败：{exc}", file=sys.stderr)
        return 2

    print(f"schema: {args.schema} (version {contract.get('version')}, tables: {len(contract['tables'])} 张表)")

    total_rows = total_errors = total_warnings = 0
    all_findings: list[Finding] = []

    try:
        all_rules = load_rules(args.rules)
    except FileNotFoundError:
        print(f"规则文件不存在：{args.rules}", file=sys.stderr)
        return 2
    except yaml.YAMLError as exc:
        print(f"规则文件不是合法的 YAML：{exc}", file=sys.stderr)
        return 2
    except (SchemaError, OSError, UnicodeError) as exc:
        print(f"读取规则失败：{exc}", file=sys.stderr)
        return 2


    tables: dict = {}
    for name, spec in contract["tables"].items():
        try:
            tables[name] = load_table(name, spec, args.data)
        except FileNotFoundError as exc:
            print(f"表 {name} 的数据文件找不到：{exc.filename}", file=sys.stderr)
            return 2
        except SchemaError as exc:
            print(f"表 {name} 的表头与 schema 不一致：{exc}", file=sys.stderr)
            return 2
        except (OSError, UnicodeError) as exc:
            print(f"读取表 {name} 的数据文件失败：{exc}", file=sys.stderr)
            return 2

    ctx = Context(contract=contract, tables=tables)

    for name, spec in contract["tables"].items():
        result  = tables[name]
        mine    = [r for r in all_rules if r.table == name]
        usable  = [r for r in mine if r.kind in HANDLERS or r.kind in TABLE_HANDLERS]
        skipped = [r for r in mine
                   if r.kind not in HANDLERS and r.kind not in TABLE_HANDLERS]

        try:
            findings = validate_table(spec, result, usable, ctx)
            all_findings.extend(findings)
        except SchemaError as exc:
            print(f"规则校验出错：{exc}", file=sys.stderr)
            return 2

        for r in skipped:
            print(f"  [skip] {r.id} (kind={r.kind}) 尚未实现", file=sys.stderr)

        parse_errs  = [e for e in result.errors if e.level == "error"]
        parse_warns = [e for e in result.errors if e.level != "error"]
        rule_errs   = [f for f in findings     if f.level == "error"]
        rule_warns  = [f for f in findings     if f.level != "error"]

        total_rows     += result.row_count
        total_errors   += len(parse_errs) + len(rule_errs)
        total_warnings += len(parse_warns) + len(rule_warns)

        print(f"{name:<15} {result.row_count} 行")
        for e in parse_errs + parse_warns:
            print(f"  [{e.level}] {e}")
        for f in rule_errs + rule_warns:
            print(f"  [{f.level}] {f.table} 第 {f.row} 行："
                  f"{f.field}=「{f.value}」（{f.record_key}）应{f.expected}")
    if args.server:
        try:
            server_tables = load_server(args.server)
        except SchemaError as exc:
            print(f"读取服务端配置失败：{exc}", file=sys.stderr)
            return 2
        for name, rows in server_tables.items():
            if name not in contract["tables"]:
                print(f"服务端配置里有未定义的表：{name}", file=sys.stderr)
                return 2
            diffs = compare_table(name, contract["tables"][name], tables[name], rows)
            all_findings.extend(diffs)
            for d in diffs:
                print(f"  [{d.level}] {d.table} {d.record_key}：{d.field}={d.value}（{d.expected}）")
            total_errors += sum(1 for d in diffs if d.level == "error")
            total_warnings += sum(1 for d in diffs if d.level == "warn")


    print(f"合计：{len(tables)}张表 {total_rows}条记录 {total_errors}错误 {total_warnings}警告")

    if args.stats:
        print()
        print(f"{'规则':<22}{'kind':<16}{'调用':>4}{'命中':>4}{'耗时':>10}")
        for rid, st in sorted(ctx.stats.items()):
            print(f"{rid:<22}{st.kind:<16}{st.runs:>4}{st.hits:>4}{st.ms:>8.2f}ms")


    if args.out:
        report = build_report(tables, all_findings, ctx.stats)
        try:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            write_report(report, args.out)
        except OSError as exc:
            print(f"写报告失败：{exc}", file=sys.stderr)
            return 2
        print(f"报告已写入：{args.out}")

    if total_errors:
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())




