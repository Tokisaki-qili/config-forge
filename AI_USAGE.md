# AI 使用记录

任务板要求：**每个 ticket 交付时写清楚"哪部分是 AI 写的、哪部分是我写的"**。
这不是自证清白，是给面试官看的一件事——**我知道 AI 产出的东西哪些能信、哪些必须自己重写**。

格式很土：三栏。日期 / 模块 / 谁写的。

---

## 一、硬规矩

| 规矩 | 原因 |
|---|---|
| `validator.py` 与 `rules.py` **必须手写** | 它们是这个工具的心脏。写不出来就等于不会 |
| AI 可以写：样板 dataclass、重复性测试、文档骨架、脚手架 | 这些是"打字量"，不是"判断力" |
| AI 的每一段代码都要**跑过**才收 | 它给过我 `min: true`、少一个右括号、把 `_state` 参数漏掉的版本 |
| 每个 ticket 一次 commit，带断言数量 | `C1-1 规则引擎：规则驱动 + 118 断言` |

---

## 二、谁写了什么

### C0-0 人肉校验（2026-10-26）

- **我写的**：`docs/人手校验记录.md` 全部 11 条。不写代码，只用眼睛和 Excel 找茬。
- AI 做的：帮我核对规则编号是否与 `docs/rules.md` 一致（我第一版把 R09 写成了 R07，六处错位）。
- **收获**：先知道"错长什么样"，才知道校验器该报什么。这周没写一行代码是对的。

### C0-1 装载层

| 部分 | 谁写的 |
|---|---|
| `ParseError` / `LoadResult` 两个类的设计 | 我（AI 给了 `field(default_factory=list)` 的解释） |
| `load_schema` 的六项检查 | 我写的三版。第一版忘读文件 `NameError`，第二版 `return` 写在 `with` 里，第三版缩进错位导致只检查最后一张表 |
| `load_table` 四段流程（路径 / csv 五件套 / 列数对账 / 空行） | 我 |
| `cli.py` 的 argparse 与退出码 | 我（AI 讲了 `sys.exit(main())` 为什么只能放最外层） |
| `tests/test_loader.py` 15 条 | 11 条 AI 给骨架、我自己改断言；4 条我写的边界 |
| `model.py` 三个 dataclass 的字段搬运 | AI（纯机械，40 行重复代码） |
| `model.py` 三个类型转换函数 | 我 |

### C1-1 规则引擎

| 部分 | 谁写的 |
|---|---|
| `rules.py` 的 `Rule` / `Finding` 数据结构设计 | 我（和 AI 讨论后定的九字段） |
| `load_rules` 的必填校验 | 我（第一版忘了 `return rules`，`NoneType has no len`） |
| `HANDLERS` / `TABLE_HANDLERS` 分发表 | 我 |
| `check_required` / `check_type` / `check_range` | 我 |
| `check_unique` / `check_length` / `check_enum` / `check_regex` | 我 |
| `check_datetime_order` | 我（写完忘了注册，CLI 一直打 `[skip]`——死代码藏了两天） |
| `check_soft_threshold` | 我（四个 bug：`raise` 和 `fields` 塞在同一个 `if` 块、排除判断写反、`expected` 复述规则、`record_type` 没 strip） |
| `check_foreign_key` / `check_overlap` | 设计是 AI 讲透的，代码最后是我按它的六步写完的（这里我承认，思路是它的） |
| `validate_table` 的循环骨架与 `Context` 改造 | AI（纯机械改动） |
| 78 条 validator 测试 | 我写了约 60%，AI 补边界（闭区间端点、复合主键、空值跳过） |

---

## 三、AI 提过、被我否掉的方案

| 方案 | 否掉的理由 |
|---|---|
| 用 `pydantic` 做类型校验 | 任务板禁止；而且会变成"配置框架"而不是"规则引擎" |
| R12 和 R04 各报一条 | 同一格报两遍，策划会失去对报告的信任。改成 R12 只管 `weight <= upper` |
| `overlap` 用两两比较 | O(n²)。10 万行表要跑几分钟，排序单遍是 O(n log n) |
| 用 `type(x) == dict` 判类型 | `bool` 是 `int` 的子类，`isinstance` 才对 |
| 规则参数统一 `params: {…}` 嵌套 | 组长的 `rules.example.yaml` 是扁平格式，以它为准 |
| `to_float` 失败时让 R12 自己报一条 | 越权。转不动是 R02 的事 |

---

## 四、我踩过的坑（给未来的自己）

1. **改了没保存**：VS Code 编辑器内存副本 ≠ 磁盘。判断"改没改"看字节数与修改时间，不看屏幕。
   磁盘被外部改过后必须 Reload Window，**不要 Ctrl+S**。
2. **写完忘注册**：`check_datetime_order` 写完没进 `HANDLERS`，跑了几天 CLI 都只打 `[skip]`。
   以后加 handler 就 `grep -n "^def check_" validator.py` 一次看全。
3. **改接口漏改签名**：给 handler 加第五个参数 `_state` 时只改了 `check_required`，
   另外三个没改，14 个测试一起红。
4. **断言写在 `with` 外面**：`pytest.raises` 写成 `assert SchemaError` 永远为真，测试等于没写。
5. **测试抄错数据**：复合主键测试里 CSV 表头写成 `g,i,count`，而 spec 要求 `group_id,item_id`。
   讽刺的是，报错正是我自己写的那句"可能是拼写错误"。

---

## 五、诚实结论

- 这个项目的**架构、验收标准、绝大多数判断**是我做的；**打字量**有相当部分是 AI 的。
- 我能说清每一行为什么这么写——这是"用 AI"和"只会 vibecoding"的分界线。
- 我目前最弱的不是写代码，是**闭卷**：给一个空文件、不许查设计，复现一个 handler。
  这项正在按每周一个 handler 的节奏补（见任务板 §0 的三档制度）。

_最后更新：C1-1 完成时_
