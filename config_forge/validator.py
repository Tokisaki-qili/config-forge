from collections.abc import Callable
import re
from config_forge.loader import LoadResult, SchemaError
from config_forge.rules import Rule, Finding
from config_forge.model import to_datetime, to_float, to_int


HandlerState = dict
Handler = Callable[[dict, int, Rule, dict, HandlerState], list[Finding]]


def make_record_key(spec: dict, record: dict) -> str:
    pk = spec["primary_key"]
    if isinstance(pk, list):
        return "+".join(str(record.get(k, "")) for k in pk)
    return str(record.get(pk, ""))

def check_required(record: dict, line_no: int, rule: Rule, spec: dict, _state: dict) -> list[Finding]:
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

    state: dict[str, dict] = {}
    findings: list[Finding] = []
    for record, line_no in zip(result.records, result.line_nos):
        for rule in rules:
            findings.extend(HANDLERS[rule.kind](record, line_no, rule, spec, state.setdefault(rule.id, {})))

    return findings


CONVERTERS = {
    "int": to_int,
    "float": to_float,
    "datetime": to_datetime,
}


def check_type(record: dict, line_no: int, rule: Rule, spec: dict, _state: dict) -> list[Finding]:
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

def check_range(record: dict, line_no: int, rule: Rule, spec: dict, _state: dict) -> list[Finding]:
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
            continue

        if value < min_value or value > max_value:
            findings.append(Finding(
                id=rule.id, kind=rule.kind, table=rule.table, row=line_no,
                record_key=key, field=field, value=raw,
                expected=f"[{min_value}, {max_value}]", level=rule.level,
            ))

    return findings

def check_unique(record, line_no, rule, spec, state) -> list[Finding]:
    single = rule.params.get("field")
    fields = [single] if single is not None else rule.params["fields"]
    parts = tuple(record.get(f, "") for f in fields)
    if all(p.strip() == "" for p in parts):
        return []
    if parts in state:
        first_line_no = state[parts]
        return [Finding(id=rule.id, kind=rule.kind, table=rule.table,
            row=line_no, record_key=make_record_key(spec, record),
            field="+".join(fields),
            value="+".join(parts),
            expected=f"唯一（首次出现在第 {first_line_no} 行）",
            level=rule.level,
        )]
    state[parts] = line_no
    return []

def check_length(record, line_no, rule, spec, _state) -> list[Finding]:
    columns = spec["columns"]
    single = rule.params.get("field")
    fields = [single] if single is not None else rule.params["fields"]

    min_len = int(_num(rule, "min"))
    max_len = int(_num(rule, "max"))

    findings = []
    key = make_record_key(spec, record)

    for field in fields:
        if field not in columns:
            raise SchemaError(f"规则 {rule.id} 里的字段 {field!r} 不在 {rule.table} 的 schema 里")

        raw = record.get(field, "")
        if raw.strip() == "":
            continue

        n = len(raw)
        if min_len <= n <= max_len:
            continue

        findings.append(Finding(
            id=rule.id, kind=rule.kind, table=rule.table,
            row=line_no, record_key=key, field=field, value=raw,
            expected=f"长度在 [{min_len}, {max_len}]",
            level=rule.level,
        ))

    return findings

def check_enum(record, line_no, rule, spec, _state) -> list[Finding]:
    columns = spec["columns"]
    single = rule.params.get("field")
    fields = [single] if single is not None else rule.params["fields"]

    allowed = rule.params.get("values")
    if not isinstance(allowed, list) or not allowed:
        raise SchemaError(f"规则 {rule.id} 的 values 必须是非空列表")

    findings = []
    key = make_record_key(spec, record)

    for field in fields:
        if field not in columns:
            raise SchemaError(f"规则 {rule.id} 里的字段 {field!r} 不在 {rule.table} 的 schema 里")

        raw = record.get(field, "")
        if raw.strip() == "":
            continue

        if raw.strip() in allowed:
            continue

        findings.append(Finding(
            id=rule.id, kind=rule.kind, table=rule.table,
            row=line_no, record_key=key, field=field, value=raw,
            expected=f"取值为 {'/'.join(allowed)} 之一",
            level=rule.level,
        ))

    return findings

def check_regex(record, line_no, rule, spec, _state) -> list[Finding]:
    columns = spec["columns"]
    single = rule.params.get("field")
    fields = [single] if single is not None else rule.params["fields"]

    pattern = rule.params.get("pattern")
    if not isinstance(pattern, str) or not pattern:
        raise SchemaError(f"规则 {rule.id} 的 pattern 必须是非空字符串")
    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        raise SchemaError(f"规则 {rule.id} 的 pattern 不合法：{pattern}（{exc}）") from exc

    findings = []
    key = make_record_key(spec, record)

    for field in fields:
        if field not in columns:
            raise SchemaError(f"规则 {rule.id} 里的字段 {field!r} 不在 {rule.table} 的 schema 里")

        raw = record.get(field, "")
        if raw.strip() == "":
            continue

        if compiled.fullmatch(raw.strip()):
            continue

        findings.append(Finding(
            id=rule.id, kind=rule.kind, table=rule.table,
            row=line_no, record_key=key, field=field, value=raw,
            expected=f"匹配格式 {pattern}",
            level=rule.level,
        ))

    return findings

def check_datetime_order(record, line_no, rule, spec, _state) -> list[Finding]:
    columns = spec["columns"]

    start_field = rule.params.get("start")
    end_field = rule.params.get("end")
    if not start_field or not end_field:
        raise SchemaError(f"规则 {rule.id} 必须同时给 start 和 end 两个字段名")

    for f in (start_field, end_field):
        if f not in columns:
            raise SchemaError(f"规则 {rule.id} 里的字段 {f!r} 不在 {rule.table} 的 schema 里")

    start_raw = record.get(start_field, "")
    end_raw = record.get(end_field, "")
    if start_raw.strip() == "" or end_raw.strip() == "":
        return []

    start, start_err = to_datetime(start_raw)
    end, end_err = to_datetime(end_raw)
    if start_err is not None or end_err is not None:
        return []
    assert start is not None and end is not None

    if end > start:
        return []

    return [Finding(
        id=rule.id, kind=rule.kind, table=rule.table,
        row=line_no, record_key=make_record_key(spec, record),
        field=end_field, value=end_raw,
        expected=f"晚于 {start_field}（{start_raw}）",
        level=rule.level,
    )]

HANDLERS: dict[str, Handler] = {
    "required": check_required,
    "type": check_type,
    "range": check_range,
    "length": check_length,
    "unique": check_unique,
    "table_unique": check_unique,
    "enum": check_enum,
    "regex": check_regex,
    "datetime_order": check_datetime_order,
}
