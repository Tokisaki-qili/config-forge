from collections.abc import Callable
from config_forge.loader import LoadResult, SchemaError
from config_forge.rules import Rule, Finding
from config_forge.model import to_datetime, to_float, to_int

def make_record_key(spec: dict, record: dict) -> str:
    pk = spec["primary_key"]
    if isinstance(pk, list):
        return "+".join(str(record.get(k, "")) for k in pk)
    return str(record.get(pk, ""))

def check_required(record: dict, line_no: int, rule: Rule, spec: dict) -> list[Finding]:
    findings: list[Finding] = []
    key = make_record_key(spec, record)
    for field in rule.params.get("fields", []):
        value = record.get(field, "")
        if value.strip() == "":
            findings.append(Finding(
                id=rule.id,
                kind=rule.kind,
                table=rule.table,
                row=line_no,
                record_key=key,
                field=field,
                value=value,
                expected="非空",
                level=rule.level
            ))

    return findings

def validate_table(spec: dict, result: LoadResult, rules: list[Rule]) -> list[Finding]:
    if len(result.records) != len(result.line_nos):
        raise SchemaError(
            f"{result.table} 内部错误：records={len(result.records)} 条，"
            f"line_nos={len(result.line_nos)} 条"
        )
    for rule in rules:
        if rule.kind not in HANDLERS:
            raise SchemaError(f"规则 {rule.id} 的 kind={rule.kind!r} 没有实现")

    findings: list[Finding] = []
    for record, line_no in zip(result.records, result.line_nos):
        for rule in rules:
            findings.extend(HANDLERS[rule.kind](record, line_no, rule, spec))

    return findings


CONVERTERS = {
    "int": to_int,
    "float": to_float,
    "datetime": to_datetime,
}


def check_type(record: dict, line_no: int, rule: Rule, spec: dict) -> list[Finding]:
    columns = spec["columns"]
    fields = rule.params.get("fields") or list(columns.keys())
    findings: list[Finding] = []
    key = make_record_key(spec, record)

    for field in fields:
        decl = columns.get(field)
        if decl is None:
            raise SchemaError(f"规则 {rule.id} 里的字段 {field!r} 不在 {rule.table} 的 schema 里")

        declared = decl.get("type")
        if declared == "string":
            continue

        convert = CONVERTERS.get(declared)
        if convert is None:
            raise SchemaError(f"schema 里 {field} 的 type={declared!r} 不认识")

        raw = record.get(field, "")
        if raw.strip() == "":
            continue

        value, err = convert(raw)
        if err is not None:
            findings.append(Finding(
                id=rule.id, kind=rule.kind, table=rule.table, row=line_no,
                record_key=key, field=field, value=raw,
                expected=f"{declared}", level=rule.level,
            ))

    return findings

def _num(rule, key) -> float:
    value = rule.params.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SchemaError(f"规则{rule.id}的{key}参数必须是数字，而不是{value!r}")
    return float(value)

def check_range(record: dict, line_no: int, rule: Rule, spec: dict) -> list[Finding]:
    columns = spec["columns"]
    single = rule.params.get("field")
    if single is not None:
        fields = [single]
    else:
        fields = rule.params.get("fields") or list(columns.keys())
    findings: list[Finding] = []
    key = make_record_key(spec, record)

    min_value = _num(rule, "min")
    max_value = _num(rule, "max")

    for field in fields:
        decl = columns.get(field)
        if decl is None:
            raise SchemaError(f"规则 {rule.id} 里的字段 {field!r} 不在 {rule.table} 的 schema 里")

        declared = decl.get("type")
        if declared not in ("int", "float"):
            raise SchemaError(f"规则 {rule.id} 里的字段 {field!r} 的 type={declared!r} 不是数字类型")

        raw = record.get(field, "")
        if raw.strip() == "":
            continue

        convert = CONVERTERS[declared]
        value, err = convert(raw)
        if err is not None:
            continue          # 不是数字：归 R02 报，range 不抢这个活

        if value < min_value or value > max_value:
            findings.append(Finding(
                id=rule.id, kind=rule.kind, table=rule.table, row=line_no,
                record_key=key, field=field, value=raw,
                expected=f"[{min_value}, {max_value}]", level=rule.level,
            ))

    return findings

HANDLERS: dict[str, Callable[[dict, int, Rule, dict], list[Finding]]] = {
    "required": check_required,
    "type": check_type,
    "range": check_range
}

