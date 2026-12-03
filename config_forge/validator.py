from collections.abc import Callable
from config_forge.loader import LoadResult, SchemaError
from config_forge.rules import Rule, Finding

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
                record_key=make_record_key(spec, record),
                field=field,
                value=value,
                expected="非空",
                level=rule.level
            ))

    return findings

HANDLERS: dict[str, Callable[[dict, int, Rule, dict], list[Finding]]] = {
    "required": check_required,
}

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




