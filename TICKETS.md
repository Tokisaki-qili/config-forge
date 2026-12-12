## 1. 规矩（在 game-systems-lab 基础上加三条）

1. 每个 ticket 一个 commit，信息格式：`C1-1 校验引擎：规则驱动 + 20 断言`
2. 交付附三样：跑的命令 / 测试输出 / **100 字自我 review**（哪里写丑、复杂度、下次改什么）
3. 每个 ticket ≥ 声明的断言数，必须覆盖空输入、坏输入、重复输入
4. **加规则不许改 Python**（Sprint 1 起是硬验收）——做不到就是设计错了，重写
5. **报错文案必须让策划看懂**：说清表、行、字段、值、期望。只写 "invalid" 算没写
6. **AI 用在哪要留痕**：`AI_USAGE.md` 记下每次用 AI 生成了什么、你改了什么、为什么（面试会问）
7. 不许 import 第三方校验库（pydantic / jsonschema / cerberus / pandas.apply 校验），核心逻辑手写

---

## 2. 岗位能力映射（每条 ticket 都在补一个真实要求）

| 技术策划 JD 要求 | 你在这里补 |
|---|---|
| 熟悉配置表结构、能设计字段 | `docs/schema.md` + `schema.yaml` |
| 会用脚本做工具（Python/C#/TS 至少一） | 整个项目 |
| 能做数据校验、保证配置质量 | 校验引擎 + 报告 |
| 能跟策划/程序沟通，把需求翻译成规格 | 报错文案 + Markdown 报告 + 100 字说明 |

---

## 3. Sprint 总览

| Sprint | 工时 | 主题 | 状态 | 交付物（能演示的东西） |
|---|---|---|---|---|
| 0 | 3–4 天 | 骨架与数据契约 | ✅ 完成 | `python -m config_forge.cli` 能读三张表并报行数 |
| 1 | 5 天 | 校验引擎 v1 | ✅ C1-1 / C1-2 完成 | 12 条规则驱动 + `report.json` |
| 2 | 5 天 | 关系与冲突 | ✅ 完成 | 外键 + 时间重叠（策划版 Markdown 并入 C1-2） |
| **C1.5** | 2 天 | 数据侧收尾 | ✅ 全部完成 | CI + 配置一致性比对 + 缺陷单 / 用例文档 |
| 4 | 0.5 天 | 度量 | ✅ | `--stats` 规则耗时统计 + `report/metrics.md` 指标表 |
| 6 | 0.5 天 | 打包与演示 | 🟡 打包完成 / demo 与简历待做 | `config-forge` 命令 + 5 分钟 demo 脚本 + README + 简历 bullet |
| C7 | 4 周·每周 3–4h | 运行时质量练习 | ⬜ 可选 | adb / 抓包 / PerfDog 笔记（不进代码库） |

**收敛原则（2026-12-10）**：新增任何东西，先问它在不在主链上 —— `数据 → 规则 → 规则结果 → 报告 → 界面`。不在链上的，只练不写代码。

**时间盒纪律**：超时优先砍功能，不许砍测试。Sprint 0-1 两周内必须结束。


---

## 4. Sprint 0 · 骨架与数据契约（本周）

### C0-0 人肉校验（30 分钟，不写代码）
拿 `data/` 下三张表，用眼睛和脑子把错找出来，写在纸上。目标：至少 6 条，每条写清「哪张表、哪一行、哪个字段、错在哪」。
**做完你手上就有了一份"标准答案"**——之后程序跑出来的结果跟这张纸对不上，就是程序错了。
交付：抄进 `docs/人手校验记录.md`（拍照也行）。

### C0-1 读得进来（2 天）
**目标**：能读 schema + 三张 CSV，打印每张表的行数和列数。

**要做**：
- `config_forge/loader.py`
  - `load_schema(path) -> dict`：读 `config/schema.yaml`，校验 `version` 存在、每张表有 `file` 和 `columns`
  - `load_table(name, spec, data_dir) -> LoadResult`，`LoadResult` 里有 `records: list[dict]` 和 `errors: list[ParseError]`
  - `ParseError` 至少含 `file / line_no / column / raw_value / message`
- `config_forge/cli.py`：`--schema`、`--data`、`--out` 三个参数；**先只做到打印统计**
- `config_forge/__init__.py` 留空或放 `__version__`

**契约细节**：
- 缺列 → 抛 `SchemaError`（这是配置契约错误，属于程序员该修的 bug，不是数据错误）
- 多余列 → 收进 `errors`，级别 warn
- 空文件 / 只有表头 → 合法，0 行
- 值去首尾空格；`"a,b"` 这种带逗号的值必须正确解析（用 `csv` 模块，别 `split(",")`）

**验收（5 条断言）**：读三张表行数分别为 5 / 5 / 3；缺列抛 `SchemaError`；坏 CSV 行进 `errors` 不崩；空文件返回 0 行；中文表头不乱码。

**我会挑的地方**：`except Exception: pass` 直接判不合格；错误信息里没有行号也不合格。

### C0-2 数据模型与类型转换（1.5 天）
**目标**：把字符串行转成带类型的对象，坏值不崩。

**要做**：
- `config_forge/model.py`：`@dataclass Activity / RewardGroup / Item`，字段类型按 `docs/schema.md`
- 每个类有 `from_row(row) -> tuple[Optional[Self], list[str]]`：成功返回 (对象, [])，失败返回 (None, ["weight 不是合法小数：'1.5x'"])
- `datetime` 用 `strptime("%Y-%m-%dT%H:%M:%S")`，解析失败走上面那条路

**验收（8 条断言）**：正常行转换成功；`weight=abc` 返回错误不抛；`max_claims=0` 能转成 0（**范围是规则层的事，模型层不管**）；空字符串字段；中文名；时间格式差一位；int 带空格；负数能转（范围交给 R04）。

**我会挑的地方**：模型层偷偷做业务校验 = 职责混乱。**模型只管类型，规则只管业务。**

---

## 5. Sprint 1 · 校验引擎 v1（下周 5 天）

### C1-1 规则驱动（3 天）
**目标**：`rules.yaml` 里写什么就验什么，代码不认表名、不认字段名。

**要做**：
- `config_forge/rules.py`：规则加载 + `Finding` 数据类（`rule_id / level / table / record_id / field / message / value`）
- `config_forge/validator.py`：`Validator(rules).run(tables) -> list[Finding]`
- 实现至少这 8 个 kind：`required / type / range / length / enum / regex / unique / table_unique`
- **`config/rules.yaml` 由你按 `docs/rules.md` 补到 12 条**

**验收（20 条断言）**：12 条规则各至少 1 条正例 1 条反例；用 `data/` 里的错误样本跑出预期的 8 error + 1 warn；**新增一条规则只改 YAML → 断言证明**（在测试里动态写一个临时 rules.yaml）。

**我会挑的地方**：`if table == "activities":` 这种硬编码出现一次就返工。

### C1-2 报告与退出码（2 天）
**目标**：输出人能读、机器也能读。

**要做**：
- 控制台：按 `error` / `warn` 分组，结尾汇总行 `3 张表 / 13 条记录 / error 8 / warn 1`
- `--out report.json`：`{ "summary": {...}, "findings": [...] }`
- 退出码：无 error=0，有 error=1，自身崩溃=2（脚本能靠这个做 CI 门禁）

**验收**：错误文案完全按 `docs/rules.md` 的格式；JSON 能被 `json.load` 解析；退出码三种情况都对。

---

## 6. Sprint 2 · 关系与冲突（5 天）

- **C2-1 外键（2 天）**：`foreign_key` kind，支持 `table.field → other_table.column`；`data/` 里 `RG-03→IT-999`、`ACT-0003→RG-09` 必须被抓到。
- **C2-2 时间重叠（2 天）**：`overlap` kind，只比 `status ∈ {review, live}` 的同 `type` 活动；`ACT-0001` 与 `ACT-0004` 必须报；**复杂度写注释**（排序后 O(n log n) 扫描，不是 O(n²) 两两比——O(n²) 会被打回）。
- **C2-3 策划版报告（1 天）**：`--format md`，输出 `report/validation.md`：一张问题表 + 一句"这 9 个问题里有 8 个必须改，1 个建议确认"。

**验收**：三条都覆盖测试；md 报告不含 Python 栈、不出现英文字段名以外的黑话。

---

## 7. Sprint 4 · 度量（这是你简历上的数字）

- **C4-1 统计（0.5 天）✅**：`--stats` 输出每条规则的调用数/命中数/耗时，并生成 `report/metrics.md`：

```
| 指标 | 值 |
|---|---|
| 配置规模 | 3 张表 / 13 行 |
| 人工校验命中 | 10 error + 1 warn（零漏报） |
| 单次运行耗时 | < 1 秒 |
| 错误分布 | range 5 / foreign_key 2 / required 1 / unique 1 / enum 1 |
```

**验收**：数字必须来自一次真实运行（贴命令与日期），不许手写；表下写一句结论。

---

## 8. Sprint 6 · 演示与包装（3 天）

- **C6-0 打包（0.5 天）✅**：`pyproject.toml`（setuptools），`pip install -e .` 后得到 `config-forge` 命令；
  `[project.scripts]` 指向 `config_forge.cli:main`，退出码语义不变。已在临时 venv 里装过并实跑三张表。
- **C6-1 demo 脚本（1 天）**：`docs/demo.md`，5 分钟、7 步，每步一句话说明"策划看到的是什么"。
- **C6-2 README 重写（1 天）**：给面试官看，不是给自己看。开头三行讲清：谁的问题、怎么解、效果数字。
- **C6-3 简历与问答（1 天）**：三条 bullet + 6 个面试问答（见下）。

---

## 9. 汇报格式（每完成一个 ticket 发一次）

```
ticket：C1-1
跑的命令：python -m pytest -q
结果：20 passed
自我 review：规则分发用 dict 表，加 kind 只需注册；Validator.run 是 O(记录数 × 规则数)，
            1000 行 × 12 规则 ~ 12ms，可接受；丑的地方是 message 格式化塞在 if 里，下次抽出来。
```

---

## 10. 明令禁止（偷懒清单）

1. ❌ `except Exception: pass` 或 `except: return None`
2. ❌ 把校验逻辑写进 `for row in rows:` 的大 if 链里
3. ❌ 用 pandas 读 CSV（这项目的数据量不值得，且掩盖了 CSV 细节）
4. ❌ 硬编码表名/字段名到 `validator.py`
5. ❌ 测试里 `assert True` 凑数，或只测 happy path
6. ❌ 报错文案写英文技术黑话（`KeyError: 'reward_group'`）给策划看
7. ❌ 让 AI 写 `validator.py` 和 `rules.py`（这两个文件必须是你的）
8. ❌ 为了简历往 `config_forge/` 里塞 adb / 抓包 / 引擎代码（运行时练习走 §13，不混进工具）

---

## 11. 面试问题库（边做边准备答案）

- 为什么不用现成的 JSON Schema / pydantic？手写引擎的价值在哪？
- 规则多了会不会互相冲突？怎么定优先级？
- 10000 行配置要多久？瓶颈在哪？
- 时间重叠为什么用排序不用两两比？
- 策划说"这个工具不好用"，你怎么判断是真问题还是他不想改流程？
- 你的工具跟 Excel + 数据透视表相比，多解决了什么？
- 配置表格式变了（加字段/改类型），你的工具要改几处？
- 弱网怎么测？丢包 20% 和延迟 300ms 分别会暴露什么问题？
- 一个卡顿，你怎么判断是客户端（渲染/GC）还是服务端（协议/广播）？
- 客户端配置和服务端配置不一致，会出什么事故？你怎么提前发现？

---

## 12. 追加 Sprint · C1.5 数据侧收尾（2 天）

> **组长追加（2026-12-10）**。理由：C1-1 已经能回答"这张配置表能不能信"，但还差三样才算**工具链**：能被 CI 调用、能发现前后端配置不一致、能证明你会写缺陷单。
> 位置：C1-2 完成后立刻做。

### C1.5-1 GitHub Actions 门禁（30 分钟）✅

- `.github/workflows/test.yml`：`ubuntu-latest` + `actions/setup-python@v5`（`python-version: "3.12"`）+ `pip install -r requirements.txt` + `python -m pytest -q`
- README 顶部挂状态徽章
- **验收**：push 后 Actions 全绿；**故意改坏一条断言 → 变红 → 改回变绿**（证明门禁真在拦）
- **禁止**：为了变绿去删测试或 `pytest.skip`

### C1.5-2 配置一致性比对（半天，`config_forge/compare.py`）✅

**背景**：策划改表 → 客户端热更 → 服务端没同步 → 玩家看到 A、服务端按 B 结算 = 资损。这是游测真实高频问题。

- 输入：本地校验通过的 `records` + 服务端下发 JSON（`fixtures/server_items.json`，主键字段与 `schema.yaml` 一致）
- 比对三个维度：**主键集差**（服务端多/少哪条）、**字段值差**（同主键不同值）、**行数差**
- 复用 `Finding` / `record_key` / 退出码；CLI 加 `--server <json>`
- **验收（≥6 条断言）**：完全一致 → 0 finding；服务端少一条 → error；多一条 → warn；同主键字段不同 → error 且带实际值/期望值；JSON 缺主键字段 → `SchemaError`；坏 JSON 不崩
- **我会挑的地方**：把 JSON 结构写死在代码里；不校验就直接比对

### C1.5-3 缺陷单与用例文档（2 小时）

- `docs/bug-report-sample.md`：版本 / 环境 / 复现步骤 / 预期 / 实际 / 日志片段 / 严重级
- `docs/test-cases.md`：把 128 条断言背后的**用例设计**写出来（等价类怎么切、边界值取哪几个、为什么这些边界会错）
- **验收**：缺陷单用真实数据当例子（`ACT-0003` 空名字，或 `ACT-0001`/`ACT-0004` 时间重叠），每一栏都对得上

**顺序**：C1.5-1 → C1.5-2 → C1.5-3（先有门禁，后面加模块才不会把现有测试弄红）。

---

## 13. C7 运行时质量练习（不进代码库，只登记产出物）

> **组长追加（2026-12-10）**。**边界先说清**：config-forge 是静态数据工具；adb / 抓包 / PerfDog / 引擎属于"运行时质量"，硬塞进来会把项目讲糊（见 §10 第 8 条）。
> 这一节不产生代码 ticket，只登记"练什么、产出什么、面试怎么讲"。每周 3–4 小时，四周完成。

### 优先级（游测岗真实排序）

| 顺序 | 技能 | 学习成本 | 为什么排这里 |
|---|---|---|---|
| 1 | adb + logcat | 半天 | 上手最快、面试最常问，立刻能产出缺陷单 |
| 2 | 抓包 | 1–2 天 | 改包 / 弱网 / 协议校验，游测天天用 |
| 3 | 网络基础 | 中 | 面试必问，撑得起"弱网测试"话术 |
| 4 | PerfDog | 1 天 | 加分项，能出性能截图 |
| 5 | 游戏引擎 | 几个月 | **了解即可**，游测不写引擎代码 |

### 产出物清单（做完打勾，随简历附）

- [ ] **adb**：抓一次崩溃栈 → `docs/runtime/adb-crash.md`（命令 + 栈 + 你判断的原因）
- [ ] **抓包**：改一个商城价格字段 → `docs/runtime/packet-notes.md`（请求长什么样、客户端校验了什么、改完发生什么）
- [ ] **弱网**：Charles 限速 50kbps + 丢包 → 续写在同一个文件
- [ ] **PerfDog**：跑一次团战，记 FPS / 内存 / CPU → `docs/runtime/perf.md` + 截图
- [ ] **引擎**：能解释 AssetBundle / 热更 / 资源加载 / 帧率与 GC → `docs/runtime/engine-basics.md`（200 字）

### 面试话术（每个工具配一句"我用它证明了什么"）

- adb：我在 `logcat` 里定位到空指针，出现在打开背包时
- 抓包：我改了商城价格字段，客户端没做校验，服务端返回 4001
- 弱网：丢包 20% 时重连 3 次才成功
- PerfDog：团战 FPS 60→42，内存 +300MB，怀疑特效资源未释放

### 禁止

- ❌ 为了简历在 `config_forge/` 里加 adb / 抓包 / 引擎代码
- ❌ 简历写"熟练使用 XX 工具"却讲不出一次具体排查
