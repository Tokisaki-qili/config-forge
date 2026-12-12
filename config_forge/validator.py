import time
from dataclasses import dataclass, field
from collections.abc import Callable
from dataclasses import dataclass, field
import re
import time

from config_forge.loader import LoadResult, SchemaError
from config_forge.model import to_datetime, to_float, to_int
from config_forge.rules import Rule, Finding


@dataclass
class RuleStat:
    """一条规则的运行记录：调用几次、抓到几条、花了多少毫秒。"""
    rule_id: str
    kind: str
    runs: int = 0
    hits: int = 0
    ms: float = 0.0


@dataclass
class Context:
    """校验上下文：让规则能看到"别人"。

    contract: load_schema 的结果（含所有表的 spec）
    tables:   表名 -> 已加载的 LoadResult（R10 外键要查别的表）
    stats:    规则 id -> 运行记录；validate_table 每调一次规则就记一笔
    """
    contract: dict
    tables: dict[str, LoadResult]
    stats: dict[str, RuleStat] = field(default_factory=dict)

@dataclass
class RuleStat:
    """一条规则的运行记录：调用几次、抓到几条、花了多少毫秒。"""
    rule_id: str
    kind: str
    runs: int = 0
    hits: int = 0
    ms: float = 0.0


HandlerState = dict
Handler = Callable[[dict, int, Rule, dict, HandlerState, Context], list[Finding]]
TableHandler = Callable[[dict, LoadResult, Rule, Context], list[Finding]]


def make_record_key(spec: dict, record: dict) -> str:
    """
    取一条记录的主键值，用于报错时指明"是哪一行"。

    单列主键："ACT-0003"；复合主键（如 reward_groups）："RG-01+IT-001"。
    """
    pk = spec["primary_key"]
    if isinstance(pk, list):
        return "+".join(str(record.get(k, "")) for k in pk)
    return str(record.get(pk, ""))

def check_required(record: dict, line_no: int, rule: Rule, spec: dict, _state: dict, _ctx: Context) -> list[Finding]:
    """
    R01 空值检查（行级）。

    params: fields = ["name"]（也可以写 field 单个）
    规则：值缺失或 strip 后为空串 → error。每个字段最多报一条。
    """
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

def validate_table(spec: dict, result: LoadResult, rules: list[Rule],
                   ctx: Context | None = None) -> list[Finding]:
    """
    对一张表跑完所有规则，返回全部 Finding。

    流程：
        1. 行级规则：每行 × 每条规则，state 按规则 id 隔离（唯一性/外键缓存用）
        2. 表级规则：整张表跑一次（R11 重叠这类需要看全局的）

    用法：
        findings = validate_table(spec, result, rules, ctx)
    未注册的 kind 直接 raise SchemaError（防止规则静默失效）。
    """
    if ctx is None:
        ctx = Context(contract={}, tables={})
    if len(result.records) != len(result.line_nos):
        raise SchemaError(
            f"{result.table} 内部错误：records={len(result.records)} 条，"
            f"line_nos={len(result.line_nos)} 条"
        )
    for rule in rules:
        if rule.kind not in HANDLERS and rule.kind not in TABLE_HANDLERS:
            raise SchemaError(f"规则 {rule.id} 的 kind={rule.kind!r} 没有实现")

    state: dict[str, dict] = {}
    findings: list[Finding] = []
    for record, line_no in zip(result.records, result.line_nos):
        for rule in rules:
            handler = HANDLERS.get(rule.kind)
            if handler is None:
                continue
            stat = ctx.stats.setdefault(rule.id, RuleStat(rule.id, rule.kind))
            t0 = time.perf_counter()
            got = handler(record, line_no, rule, spec,
                          state.setdefault(rule.id, {}), ctx)
            stat.ms += (time.perf_counter() - t0) * 1000
            stat.runs += 1
            stat.hits += len(got)
            findings.extend(got)

    for rule in rules:
        table_handler = TABLE_HANDLERS.get(rule.kind)
        if table_handler is not None:
            stat = ctx.stats.setdefault(rule.id, RuleStat(rule.id, rule.kind))
            t0 = time.perf_counter()
            got = table_handler(spec, result, rule, ctx)
            stat.ms += (time.perf_counter() - t0) * 1000
            stat.runs += 1
            stat.hits += len(got)
            findings.extend(got)

    return findings


CONVERTERS = {
    "int": to_int,
    "float": to_float,
    "datetime": to_datetime,
}


def check_type(record: dict, line_no: int, rule: Rule, spec: dict, _state: dict, _ctx: Context) -> list[Finding]:
    """
    R02 类型检查（行级）。

    类型从 schema 读（columns[f]["type"]），不从 rules.yaml 读 —— 单一事实源。
    params: fields（不写就检查全部列）
    空值归 R01，这里直接跳过；转换失败才报 error。
    """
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
    """
    从 rule.params 取一个数字参数（min / max / threshold）。

    非数字、或写成 true/false（bool 是 int 的子类，会骗过 isinstance）→ SchemaError。
    报错带规则 id，方便定位 YAML。
    """
    value = rule.params.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SchemaError(f"规则{rule.id}的{key}参数必须是数字，而不是{value!r}")
    return float(value)

def check_range(record: dict, line_no: int, rule: Rule, spec: dict, _state: dict, _ctx: Context) -> list[Finding]:
    """
    R04 区间检查（行级，闭区间）。

    params: field 或 fields + min / max（至少给一个）
    三个提前返回：空值归 R01、不是数字归 R02、只有越界才是自己的活。
    """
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
                expected=_range_text(min_value, max_value, declared),
                level=rule.level,
            ))

    return findings

def check_unique(record, line_no, rule, spec, state, _ctx: Context) -> list[Finding]:
    """
    R07 / R08 唯一性检查（行级，需要 state 跨行记忆）。

    params: field 或 fields
    state 里存 {值: 首次出现的行号}，重复时报"首次出现在第 N 行"。
    复合键（多个字段）用 tuple 拼成键，所以 RG-01+IT-001 和 RG-01+IT-002 不算重复。
    """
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

def check_length(record, line_no, rule, spec, _state, _ctx: Context) -> list[Finding]:
    """
    R05 长度检查（行级，按闭区间）。

    params: field 或 fields + min / max
    长度用原始值 len(raw) 算（不 strip），空值归 R01 直接跳过。
    """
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

def check_enum(record, line_no, rule, spec, _state, _ctx: Context) -> list[Finding]:
    """
    R06 枚举检查（行级）。

    params: field 或 fields + values（必须是非空列表）
    比较前两边都 strip，避免首尾空格误报。
    """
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

def check_regex(record, line_no, rule, spec, _state, _ctx: Context) -> list[Finding]:
    """
    R03 正则检查（行级）。

    params: field 或 fields + pattern（写 YAML 时用单引号，免得 \\d 被转义）
    用 fullmatch 不是 match：ACT-12345 这类"前缀对、长度错"的必须抓到。
    pattern 写坏了 → SchemaError，不让 re.error 冒到策划面前。
    """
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

def check_datetime_order(record, line_no, rule, spec, _state, _ctx: Context) -> list[Finding]:
    """
    R09 时间先后检查（行级）。

    params: start / end（字段名）
    规则：end <= start 就报（相等也算错）。空值和格式错都归别人管，直接跳过。
    """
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

def check_foreign_key(record, line_no, rule, spec, state, _ctx) -> list[Finding]:
    """
    R10 外键检查（行级，要查别的表）。

    params: field + target_table + target_field
    第一次调用时把目标表的键做成 set 存进 state，之后 O(1) 查。
    空值归 R01；目标表没加载 / 参数缺失 → SchemaError。
    """
    field = rule.params.get("field")
    target_table = rule.params.get("target_table")
    target_field = rule.params.get("target_field")
    if not field or not target_table or not target_field:
        raise SchemaError(
            f"规则 {rule.id} 需要 field / target_table / target_field 三个参数"
        )

    if field not in spec["columns"]:
        raise SchemaError(f"规则 {rule.id} 里的字段 {field!r} 不在 {rule.table} 的 schema 里")

    target = _ctx.tables.get(target_table)
    if target is None:
        raise SchemaError(f"规则 {rule.id} 要查的表 {target_table!r} 没有加载")

    target_columns = ((_ctx.contract.get("tables") or {}).get(target_table) or {}).get("columns")
    if target_columns is not None and target_field not in target_columns:
        raise SchemaError(
            f"规则 {rule.id} 的目标字段 {target_field!r} 不在 {target_table} 的 schema 里"
        )

    keys = state.get("keys")
    if keys is None:
        keys = {str(r.get(target_field, "")).strip() for r in target.records}
        state["keys"] = keys

    raw = record.get(field, "")
    if raw.strip() == "":
        return []

    if raw.strip() in keys:
        return []

    return [Finding(
        id=rule.id, kind=rule.kind, table=rule.table,
        row=line_no, record_key=make_record_key(spec, record),
        field=field, value=raw,
        expected=f"在 {target_table} 中存在",
        level=rule.level,
    )]


def check_overlap(spec, result, rule, _ctx) -> list[Finding]:
    """
    R11 时间重叠检查（表级，注册在 TABLE_HANDLERS）。

    params: start / end / group_by / statuses
    做法：按 group_by 分组 → 每组按开始时间排序 → 单遍扫描比较
    （O(n log n)，rules.md 明文禁止 O(n²) 的两两比较）。
    prev 永远保留"结束得更晚"的活动，否则 A 里套 B、C 时会漏掉 C。
    """
    start_field = rule.params.get("start", "start_time")
    end_field = rule.params.get("end", "end_time")
    group_by = rule.params.get("group_by", "type")
    statuses = set(rule.params.get("statuses", ["review", "live"]))

    for name in (start_field, end_field):
        if name not in spec["columns"]:
            raise SchemaError(f"规则 {rule.id} 里的字段 {name!r} 不在 {rule.table} 的 schema 里")
    if group_by not in spec["columns"]:
        raise SchemaError(f"规则 {rule.id} 里的分组字段 {group_by!r} 不在 {rule.table} 的 schema 里")

    groups: dict[str, list[tuple]] = {}
    for record, line_no in zip(result.records, result.line_nos):
        if record.get("status", "") not in statuses:
            continue

        start_raw = record.get(start_field, "")
        end_raw = record.get(end_field, "")
        if start_raw.strip() == "" or end_raw.strip() == "":
            continue

        start, start_err = to_datetime(start_raw)
        end, end_err = to_datetime(end_raw)
        if start_err is not None or end_err is not None:
            continue
        assert start is not None and end is not None

        groups.setdefault(record.get(group_by, ""), []).append(
            (start, end, line_no, start_raw, make_record_key(spec, record))
        )

    findings: list[Finding] = []
    for group_key, items in groups.items():
        items.sort(key=lambda item: item[0])
        prev = items[0]
        for cur in items[1:]:
            if cur[0] < prev[1]:
                findings.append(Finding(
                    id=rule.id, kind=rule.kind, table=rule.table,
                    row=cur[2], record_key=cur[4],
                    field=start_field, value=cur[3],
                    expected=f"与 {prev[4]} 时间不重叠（同为 {group_key}）",
                    level=rule.level,
                ))
            if cur[1] > prev[1]:
                prev = cur

    return findings


def check_soft_threshold(record, line_no, rule, spec, _state, _ctx) -> list[Finding]:
    """R12 软阈值（行级）：值 >= threshold 且 type 不在排除名单里 → warn。

    和 R04 的区别：R04 是"越界必须改"，R12 是"合法但可疑，建议确认"。
    """
    single = rule.params.get("field")
    if single is not None:
        fields = [single]
    else:
        fields = rule.params.get("fields")
        if not fields:
            raise SchemaError(f"规则 {rule.id} 必须给 field 或 fields 参数")

    threshold = _num(rule, "threshold")
    upper = rule.params.get("upper")
    exclude = rule.params.get("exclude_types") or []

    findings: list[Finding] = []
    for field in fields:
        raw = record.get(field, "").strip()
        if raw == "":
            continue
        value, err = to_float(raw)
        if err is not None:
            continue
        assert value is not None

        record_type = record.get("type", "").strip()
        if record_type in exclude:
            continue

        if upper is not None and value > upper:
            continue

        if value >= threshold:
            findings.append(Finding(
                id=rule.id, kind=rule.kind, table=rule.table,
                row=line_no, record_key=make_record_key(spec, record),
                field=field, value=raw,
                expected=f"低于 {threshold}，或在 {'/'.join(exclude) or '节日'} 中",
                level=rule.level,
            ))
    return findings



def _range_text(low: float, high: float, declared: str) -> str:
    """按列声明类型渲染区间：int 列不显示 .0，float 列保留。

    声明类型是 int 却印成 [1.0, 999.0]，会让人误以为字段是浮点。
    """
    if declared == "int":
        return f"[{int(low)}, {int(high)}]"
    return f"[{low}, {high}]"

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
    "foreign_key": check_foreign_key,
    "soft_threshold": check_soft_threshold,
}

TABLE_HANDLERS: dict[str, TableHandler] = {
    "overlap": check_overlap,
}
