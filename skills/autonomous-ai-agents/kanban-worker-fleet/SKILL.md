---
name: kanban-worker-fleet
description: Set up and manage a fleet of Hermes worker profiles with different LLM backends, connected through the Kanban system for automatic task decomposition and distribution.
version: 1.1.0
author: Hermes Agent
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [kanban, multi-agent, orchestration, profiles, workers]
    related_skills: [kanban-orchestrator, kanban-worker, moa-multi-model-review]
---

# Kanban Worker Fleet

Set up multiple Hermes worker profiles — each backed by a different LLM provider/model with a distinct identity and specialization — wired through the Kanban system so complex tasks are automatically decomposed and distributed across your model fleet.

## When to Use

- You have API keys for 3+ LLM providers (DeepSeek, GLM, Kimi, Qwen, NVIDIA, etc.) and want them all to participate in tasks
- You want complex tasks automatically split by domain (research → Kimi, reasoning → GLM, coding → NVIDIA, etc.)
- You want a "fire and forget" workflow: send a task, have it auto-distributed, get results back

## Architecture
### Architecture

```
User (default profile)
  │
  ▼
Orchestrator (deepseek-v4-pro)
  │  Decomposes task → creates Kanban cards
  ▼
Kanban Board
  │  ready tasks picked up by dispatcher
  ▼
Workers (parallel execution)
  ├── qa-engineer     (MiniMax-M3.1-Flash)      — 测试工程师：逻辑/边界、用例与断言设计
  ├── architect      (MiniMax-M3.1-Flash)       — 架构师：模块边界、数据模型、主力实现
  ├── security-ops  (MiniMax-M3.1-Flash)        — 安全与运维工程师：凭据/注入/性能/部署
  ├── data-engineer   (MiniMax-M3.1-Flash)       — 数据工程师：单位口径、跨源一致性、断供漏检
  └── solution-strategist     (MiniMax-M3.1-Flash)       — 方案策略师：整体论证、替代方案、跨维度矛盾
```

> **型号会静默退役**：厂商会下线 model ID 而不改配置（实测 `mimo-v2.5` → `400 Unsupported model`）。上表是写作时的快照，**每次改版前先用 1 token 真实推理复验**（`hermes doctor` 的绿灯只证明 `/models` 端点可达，不证明具体模型可调用）。完整复核流程见 `multi-model-orchestration` 的 `references/model-version-review.md`。
>
> ⚠️ **2026-11-18 现网状态**：5 评审席全部为 `MiniMax-M3.1-Flash`（`minimax-cn`，1M 上下文），兜底统一单跳 `deepseek-flash`；`orchestrator` 保持 `deepseek-v4-pro`（唯一跨族仲裁席）。**分工依据是 SOUL 主责维度，不是厂商**——派卡不要求不同厂商。
> **2026-11-18 新增 2 个阶段0 事实层席位**：`research-analyst`（调研分析师，`mimo-v2.6-flash` / `xiaomi`，1M 上下文）+ `audit-scanner`（审计扫描员，`qwen3.8-flash` / `alibaba-coding-plan`，1M 上下文），兜底同为 `deepseek-flash`。
> ⚠️ **这两席不是第 6、7 个并行评审席**：它们在 5 席**之前串行**跑，只产出**事实清单/证据索引**，5 席消费同一份清单各自下结论。
Orchestrator (deepseek-v4-pro)
  │
  ▼
Kanban Board
  │  ready tasks picked up by dispatcher
  ▼
Workers (parallel execution)
  ├── qa-engineer     (MiniMax-M3.1-Flash)      — 测试工程师：逻辑/边界、用例与断言设计
  ├── architect      (MiniMax-M3.1-Flash)       — 架构师：模块边界、数据模型、主力实现
  ├── security-ops  (MiniMax-M3.1-Flash)        — 安全与运维工程师：凭据/注入/性能/部署
  ├── data-engineer   (MiniMax-M3.1-Flash)       — 数据工程师：单位口径、跨源一致性、断供漏检
  └── solution-strategist     (MiniMax-M3.1-Flash)       — 方案策略师：整体论证、替代方案、跨维度矛盾
```

> 模型版本会随厂商迭代失效，**上表只是最近一次复核的快照**。真实生效值以各 `profiles/<name>/config.yaml` 的 `model.default` 为准；换版前按下方「模型版本审计与换版」逐层查。

> 上表的模型 ID 会随换版漂移，**不要把它当事实来源**。现场核对用本 skill 末尾「Fleet 型号实地核对」一节的两条命令（配置 + 实际计费）。

### Fleet 型号实地核对（配置 vs 实际运行）

「我是什么模型」是 agent 的**自述**，不是事实——它常从上下文里的旧记忆行读出过期型号。要断言某个 profile 跑在哪款模型上，读两处并对齐：

| 要断言的事 | 权威来源 | 命令 |
|:---|:---|:---|
| profile **配置**的模型/provider | `~/.hermes/profiles/<p>/config.yaml` 的 `model.default` / `model.provider` / `model.base_url` | `python3 -c "import yaml,os;print(yaml.safe_load(open(os.path.expanduser('~/.hermes/profiles/<p>/config.yaml')))['model'])"` |
| profile **实际计费**的模型 | 该 profile 自己的 `state.db`：`sessions.model`（会话级）+ `session_model_usage`（每次调用级）+ `sessions.model_config.gateway_runtime.fallback_active` | `sqlite3 "file:$HOME/.hermes/profiles/<p>/state.db?mode=ro" "select model,billing_provider,api_call_count from session_model_usage order by last_seen desc limit 5;"` |

关键判据：

- **每个 profile 有自己的 `state.db`**（`~/.hermes/profiles/<p>/state.db`）；主库 `~/.hermes/state.db` 里查不到 worker 的模型记录。在主库查不到 ≠ worker 没记录。
- **以 `session_model_usage` 为准**（每次调用实际计费的模型），`sessions.model` 只是会话启动时的配置值；fallback 生效时两者会不同。
- **`fallback_active=true` 意味着「自述的型号」不是真正干活的型号**——主模型不可用时兜底链接管，agent 往往仍按配置自述。
- **群聊（BOTS）房间日志不记模型**：`hosted_room_events` 只有正文和 profile id，没有 model 字段；要断言「谁跑的哪个模型」必须落到各 profile 的 state.db。
- **多模型互检的有效性看「不同型号数」而非「成员数」**：两个成员跑同一款同一 provider 时不构成交叉验证，报评审阵容时按不同型号数写。
- **不要 grep profile 目录找型号**：`provider_models_cache.json` / `models_dev_cache.json` / `endpoint_model_metadata.json` 是多 MB 的厂商型号目录，递归 grep 会灌入大量无关 JSON，且命中的是目录项而非当前配置。限定在 `config.yaml` / `.env`。
- **macOS 的 `grep -E '\s'` / `awk '/\s+/'` 静默不匹配**（POSIX ERE 无 `\s`），表现为「该 profile 没配模型」——用 YAML 解析器读，别用正则猜。

> 上表的模型 ID 会随换版漂移，**不要把它当事实来源**。现场核对用本 skill 末尾「Fleet 型号实地核对」一节的两条命令（配置 + 实际计费）。

## Fleet 型号实地核对（配置 vs 实际运行）

一键脚本（只读，不拷贝 state.db）：

```bash
python3 ~/.hermes/skills/autonomous-ai-agents/kanban-worker-fleet/scripts/fleet_model_audit.py
# 单个 profile：... fleet_model_audit.py solution-strategist
# 机器可读：      ... fleet_model_audit.py --json
```

脚本末尾会打印 `members=N  distinct (model, provider) pairs actually used=M` —— **多模型互检的有效性看 M，不看 N**。手写等价命令：

| 要断言的事 | 权威来源 | 命令 |
|:---|:---|:---|
| profile **配置**的模型/provider | `~/.hermes/profiles/<p>/config.yaml` 的 `model.default` / `model.provider` / `model.base_url` | `python3 -c "import yaml,os;print(yaml.safe_load(open(os.path.expanduser('~/.hermes/profiles/<p>/config.yaml')))['model'])"` |
| profile **实际计费**的模型 | 该 profile 自己的 `state.db`：`sessions.model`（会话级）+ `session_model_usage`（每次调用级）+ `sessions.model_config.gateway_runtime.fallback_active` | `sqlite3 "file:$HOME/.hermes/profiles/<p>/state.db?mode=ro" "select model,billing_provider,api_call_count from session_model_usage order by last_seen desc limit 5;"` |

关键判据：

- **每个 profile 有自己的 `state.db`**（`~/.hermes/profiles/<p>/state.db`）；主库 `~/.hermes/state.db` 里查不到 worker 的模型记录。在主库查不到 ≠ worker 没记录。
- **以 `session_model_usage` 为准**（每次调用实际计费的模型），`sessions.model` 只是会话启动时的配置值；fallback 生效时两者会不同。
- **`fallback_active=true` 意味着「自述的型号」不是真正干活的型号**——主模型不可用时兜底链接管，agent 往往仍按配置自述。
- **群聊（BOTS）房间日志不记模型**：`hosted_room_events` 只有正文和 profile id，没有 model 字段；要断言「谁跑的哪个模型」必须落到各 profile 的 state.db。
- **多模型互检的有效性看「不同型号数」而非「成员数」**：两个成员跑同一款同一 provider 时不构成交叉验证，报评审阵容时按不同型号数写。
- **不要 grep profile 目录找型号**：`provider_models_cache.json` / `models_dev_cache.json` / `endpoint_model_metadata.json` 是多 MB 的厂商型号目录，递归 grep 会灌入大量无关 JSON，且命中的是目录项而非当前配置。限定在 `config.yaml` / `.env`。
- **macOS `awk` 静默失败于 `\s`**：POSIX ERE 无 `\s`，`awk '/^\s+/'` 什么都不匹配——实测表现为「每个 profile 都没配模型」。用 YAML 解析器读（Python 的 `re`/`yaml` 都正常）；没有解析器时用字面空格 `/^[ ]+/`，别写 `\s`。

> 模型版本会随厂商迭代失效，**上表只是最近一次复核的快照**。真实生效值以各 `profiles/<name>/config.yaml` 的 `model.default` 为准；换版前按下方「模型版本审计与换版」逐层查。

### 4-Agent Code Review / Multi-Model Evaluation Pattern

This is a **verified workflow** (2026-07-09, expanded 2026-07-12) for multi-model parallel evaluation:

1. **Default profile** (you) drafts code or defines a task
2. **Create 4 Kanban cards** — one per worker profile, all with **no parents**
3. **Wait** for all workers to reach `done` status (check via `hermes kanban list`)
4. **Create synthesis card** — `assignee=orchestrator` with **NO `--parent` flag**. Body says `kanban show` each worker's results
5. Orchestrator runs → reads worker handoffs via `kanban show` → synthesizes → `kanban_complete`
6. **You read the result** via `kanban_show(<synthesis_task_id>)` — results are NOT auto-pushed

**CRITICAL: Do NOT use `parents=[t1,t2,t3]` on the synthesis card.**
Any worker crash → synthesis card deadlocks forever. The parent-free pattern above avoids this entirely.

**Typical latency** (lightweight probe, not full-task timing — a `只回OK` round-trip):
- GLM-5.3 Flash: ~15s
- Kimi K3.1 Pro: ~48s at `effort=high` (default `max` is ~149s — pin the effort)
- MiniMax-M3.1-Flash: ~80-118s (audit tasks)
- MiMo V2.6 Flash: ~16s
- Qwen3.8 Flash: ~5s
- Dispatch cycle: up to 60s before gateway picks up new cards
- Total code review roundtrip: ~3-6 minutes (4 workers + synthesis)

### 手动 5 卡评审 + 主会话合成变体（2026-08-30 实测，用户实际使用方式）

不建 orchestrator 合成卡，主会话（Hermes）直接读卡汇总，流程：

1. **建 5 张无 parents 卡**（每 worker 一张，各评各的维度），`--max-runtime 15m`
2. **后台等待**：`python3 ~/.hermes/scripts/kanban_await.py <id1> ... <id5> --timeout 900`（background + notify，实测 5 卡 356s 全部 done，输出自动带各卡 summary）
3. **读完整报告**：`~/.hermes/kanban/attachments/<id>/REVIEW_REPORT.md`（不是 summary——summary 只有一两行结论）
4. **主会话汇总**：合并 P0/P1/P2 清单，标出多家命中项（命中次数 = 置信度），据此修正方案后自己执行
5. **归档**：`hermes kanban archive <id>`。**⚠ 实测 kanban_await 不自动归档**（2026-09-03：6 张 done 卡在 await 退出后仍全部滞留 done，须手动逐张 archive；用户问「已完成的是不是还未释放」触发修正）——每波 await 完成后主动 `hermes kanban list` 确认板清空，勿依赖自动归档。

**评审卡 body 三段式**（已验证 5/5 评审席产出完整 REVIEW_REPORT.md）：
1. **公共背景**：问题根因（带实测证据）+ 拟定方案（含文件路径+行号）+ 数据库/环境关键事实
2. **各自维度**：每卡一个视角（架构/逻辑/审计/实现/方案论证），写清要审的具体问题
3. **输出要求**：真实读文件再评论、证据带文件:行号、按 P0/P1/P2 分级、完整报告写 REVIEW_REPORT.md 附件而非 summary、诚实铁律（无命令输出=未验证）

**阶段0 事实层卡（2026-11-18 新增，2 席专用）**：
- 派给 `research-analyst` / `audit-scanner` 的卡**不写「评审」**——写「**检索/扫描**」，要求交**事实清单**（schema 见两席 SOUL.md：id / claim / evidence / source_type / verify_cmd / coverage / gap / confidence）。
- 两席**只读**（不改任何文件），**不下结论**（不给通过/不通过/建议）。
- 事实层输出写 `FACT_LIST.md` 附件 → 5 席卡 body 里**引用同一份清单路径**，避免重复搜索。
- ⚠️ 派卡顺序：**先等阶段0 两张卡 done，再派 5 席**（不能并行）。

**阶段0 效果对照记录（2026-11-18 起强制）**：
> 目的：用户已决定「不单独跑 A/B 省多少测试」，改为**在真实任务里攒数据**。没有数据就永远无法判断阶段0 值不值。

用阶段0 的每次任务，**汇总卡**必须附一行对照记录（缺一项就视为未完成）：
| 字段 | 取值来源 |
|:--|:--|
| `stage0_used` | `yes` / `no`（no = 该任务走了跳过阶段0 的路径） |
| `stage0_seats` | 实际跑了哪几席（`research-analyst` / `audit-scanner` / `both` / `none`） |
| `stage0_elapsed_s` | 两席从派卡到 done 的墙钟秒数（可从 `task_runs` 时间戳算） |
| `stage0_tokens` | 两席 `state.db` 的 input+output+cache_read 合计（**含 cache_read**，否则无法比成本） |
| `review_tokens` | 5 席同样的合计 |
| `repeat_search_estimate` | 5 席结论里「同一来源被重复检索」的条数（粗粒度即可，如「3 条 / 0 条」） |
| `factlist_claims` / `factlist_gaps` | 清单条目数 / 显式 gap 数（gap 多说明阶段0 没覆盖全） |
| `outcome` | 该任务最终结论（供后续复盘） |

- **不做主动对照实验**：同一任务跑两遍成本翻倍，不做。数据靠自然积累。
- **最低样本门槛**：≥5 次用阶段0 的任务 + ≥3 次跳过阶段0 的任务后，才允许对「阶段0 是否省」下结论；不足则只报原始数据，不下判断。
- 汇总卡归档前把这行写进 summary（不要只留在附件里），否则复盘时取不到。


**建卡引号坑**：`hermes kanban create --body` 的多行 body 用 python subprocess 传参最稳；body 字符串内含 ASCII 双引号会破坏外层字符串——用三引号包裹或把内部引号换成中文引号「」。

### 执行卡门禁式派发变体（实测：多阶段数据管线）

多阶段执行管线（非评审）有用户门禁时，**不要一次 fan-out 全部卡**，按波次放行：

1. **G0 侦察硬门槛先行**：第一张卡 = 只读侦察卡（行数/格式/主键可行性等确定性事实，body 里 `PRAGMA query_only=ON` + `.timeout 120000` + 「不接受据估计」）。worker done 后**主会话独立复核**（亲自重跑关键 SQL 比对数字），复核通过才请用户确认放行下一波。侦察结论直接是后续卡（如转换/覆盖率）的验收分母——错了全链报废。
2. **建卡实操**：多行 body 先 write_file 到 `<项目>/.xxx_body.md`，再 `hermes kanban create "<标题>" --body "$(cat ...)"`；加 `--idempotency-key <卡名>-<日期>` 防重派；`--workspace dir:<项目绝对路径>` 让 worker 落在项目目录；建完立即 `rm` 临时 body。body 要求 worker 交付物写**绝对路径**（workspace 可能被 GC）。
3. **等待**：`python3 scripts/kanban_await.py <id1>... --timeout 1800`（background + notify），完成自动带 summary；不需轮询。
4. **独立复核铁律（worker 自报可能事实错误）**：实测一张卡报「数据源 A 止于 06-26、两源无重叠」，主会话复跑发现数据源 A 的 MAX 其实是 07-03——worker 用纯 6 位代码查单个标的，**漏掉了 07 段带交易所后缀的行**（代码格式突变）。凡 worker 交付数字结论先重跑 SQL 再采信；发现错误由聚合器直接修正交付文档并记录根因（不退回重跑，省轮次），同时修正分工文件里被它影响的基线行。
5. **侦察卡必带预检（防静默漏行/错数）**：①数据源存在代码格式突变日（某月起带后缀）→ 统计前先跑 `SELECT substr(date,1,7) ym, SUM(code LIKE '%.%') ... GROUP BY ym` 看格式分布；②SQLite 日期比较防 `YYYY-MM-DD` vs `YYYYMMDD` 字典序坑（统一格式再比较，否则 WHERE/COUNT 静默错）；③实体-日多行检查（GROUP BY code,date HAVING COUNT(*)>1）在建 PK 前必做；④单位未知的金额/量字段用 `vol×close≈amt` 手算判定单位（偏差 <1% 即证——实测 0.47% 证来源 A=元/股、0.11% 证来源 B=万元/手），入库前统一单位并在 body 写死换算系数（如 /10000、/100），遗漏即单位灾难。
6. **派发节奏**：G0 通过 → 可并行的执行卡同批（建表+字典）→ 有依赖的（采集→计算→转换→审计）顺序放行 → 每波用户确认。审计卡 assignee ≠ 执行卡 assignee（审计员不自行修复，只出偏离报告）。
7. **空洞验收防伪（实测）**：worker 会用「可验的代理量」冒充「不可验的验收量」——验收要求「抽 3 个实体手算 ratio 与库值一致」，但当时仅 1 个交易日、ratio_5d/10d/20d 全 NULL 根本无值可算；worker 实际手算的是当日有值的中间量，却声称「ratio 手算通过」，`|ratio|>100` 异常 0 个也是 ratio 全 NULL 下的空洞通过。复核时先问「声称验证的那个量现在有没有值」：冷启动期窗口指标必为 NULL → 该项验收**标记挂起并显式移交后续审计卡必查项**（数据满 ≥6 日后重跑计算器 + 抽样手算 ≤1e-6 补验），不采信代理量冒充、不当作已通过、不阻塞后续依赖卡派发。
8. **执行卡复核清单（聚合器对每张 done 卡逐项重跑）**：行数（== 上卡基线）、source/格式隔离（无混写）、逐字段换算对照（源表原值 ÷系数 == 目标值）、公式手算抽查、幂等（重跑 COUNT 不变）、交付物绝对路径存在。每项贴真实命令输出；worker 自报「全过」不作数。
9. **审计卡自身也会漏 P0——审计 body 必须含日期覆盖检查（实测）**：审计员只重跑「最新日」+ 单日手算，全链路通过，却漏了 `scan_ratio_daily` 只有 1 个 trade_date（历史 262 天 ratio 从未回填）——审计「最新日 OK」≠「全链覆盖 OK」。聚合器补查 `SELECT COUNT(DISTINCT trade_date), MIN, MAX` 才发现。审计卡验收清单固定加三项范围断言：`COUNT(DISTINCT date/trade_date)` 是否 == 期望交易日数、`MIN/MAX` 是否 == 期望区间、两段 source 是否都实际进入计算（不只看最新日样例）。审计员与执行员同犯此病：都倾向验「单点正确」而非「全域覆盖」。
10. **worker 因卡 body 内嵌的数据源假设 block 时，先查项目既有已验证路径再选补救（实测）**：卡 body 写死「必须用 `<price_table>.pct_change`」，worker 实测该列扫描窗口 99.7% NULL + 早期短码 → 正确 kanban_block 并给 A/B/C 三方案（截短段/补拉历史/冻结）。聚合器复核发现**用户既有框架从不用 pct_change 列**——项目既有框架用 `<factor_table>.close`（全 6 位、close 0 NULL、2020 起）自算 `fwd_close/close-1`，这才是已验证的收益路径。正确方案是换源（close 自算 + 尾段补缺），而非 worker 建议的回填历史。教训：**卡 body 不要把「某一列/某一表」写成唯一可行源**——项目里同一指标常有已验证的等价计算路径（close 自算 vs 现成 pct 列）；worker block 的偏离报告只代表「卡前提不成立」，不代表「数据缺失」，聚合器须先盘点项目既有计算框架再裁决。偏离报告结论可能与聚合器实测相左（worker 报「需回填」，实为「换源即可」）。
11. **管线脚本早期为子集场景写的硬编码过滤器，在数据扩源后成为静默 bug（实测）**：计算器在单源期写成 `SOURCE_FILTER = "source='api_a'"` + `write_results` 只写 target_date 单日——后续扩到两源 263 日后，来源 B 段被过滤器排除、历史 262 天从不回填，而脚本 docstring 还写着「并入来源 B 后自然含两源」（注释与代码不符）。修复 = 移除 source 过滤 + 新增 `--backfill` 全量清空重写模式 + denom=0 时 warmup=1。教训：凡脚本在子集期（单日/单源）验收过、后被喂全量数据，复核清单必加「**数据扩源后的行为验证**」：`COUNT(DISTINCT date)` 是否随扩源增长、新增源段是否真参与计算（抽新增源段日期验证输出非 NULL）、脚本内硬编码过滤是否与 docstring 宣称一致。
12. **blocked 卡 = 偏离冻结待裁决，恢复流程是 comment 注入裁决 + unblock，不是 complete + archive（实测）**：worker 因卡 body 内嵌前提不成立（如收益源列全 NULL）主动 `kanban_block`（kind=needs_input）后，聚合器应先读 block 原因/偏离报告 → **聚合器亲自补查**（worker 结论可能与聚合器实测相左）→ 交用户裁决 → 用 `hermes kanban comment <id> "【裁决·<方案>】…执行指令…"` 注入修订后的执行路径（含新事实/新验证项）→ `hermes kanban unblock <id> --reason "…"` → worker 继续跑同一张卡（不重开新卡，保留偏离审计链）。skill 旧文「blocked 直接 complete + archive」只适用于 worker 已产出完整结论的情况；偏离冻结场景必须 unblock 续跑。
13. **统计验证卡诚实不达标交付模式（实测）**：统计验证卡的结果可能是「不达标」——处理范式：①卡 body 预先写死达标判定表（如主指标 >0 且其稳定性指标 >0.3、分组单调、首尾分位扣成本后年化 >0），worker 必须照表逐项打勾并如实写入未通过项；②不达标时 **worker 禁调参硬凑、禁反转符号凑达标**（数据窥探教训），只允许在报告「负向结果解读」节给出假设（如某资金流方向实为反向信号/拉高出货）并建议「另开任务验证反向」——反向是独立探索，不是本卡调参；③聚合器复核统计数字必须**用独立方法重算**（如 worker 用 pandas 算相关系数，聚合器用 scipy spearmanr 逐日复算，SQLite 无 CORR 需脚本算），一致才采信；④门禁失败即按纪律不挂 cron、不降级「先用用看」，把判定表与三选项交用户裁决。诚实的不达标是有效结果（负向结果本身就是强信息），不是失败。
14. **批量卡全 done 后聚合器统一做数据层总复核（防链式假绿）**：逐卡复核之外，在「全链完成、交用户确认」前补一次跨表断言——上游表行数 == 下游表行数（实测 scan_mf_daily == scan_ratio_daily == 1,368,204）、`COUNT(DISTINCT date)` 等于期望交易日数（263）、`MIN/MAX` 等于期望区间、source 分布与分段衔接正确（来源 A 止 07-03、来源 B 自 07-06 无交叉）。链式管线中每张卡都「看着绿」，聚合器总复核仍可能抓到最后一层表只有 1 天数据这种链尾缺口。


## Setup Steps

### 1. Verify API keys are recognized

```bash
hermes auth list
# Each provider should show as active (← marker, not "auth failed")
```

### 2. Create worker profiles

```bash
# Clone from an existing profile to inherit config and .env
hermes profile create architect --clone-from default
hermes profile create qa-engineer --clone-from default
hermes profile create solution-strategist --clone-from default
hermes profile create worker-nvidia --clone-from default
```

### 3. Configure each worker's model

```bash
# GLM (智谱) — current: glm-5.3-flash (2026-10-25 实测)
# Confirmed working via z.ai provider. Clear base_url (cloned profiles may inherit wrong endpoint).
hermes config set model.provider z.ai --profile architect
hermes config set model.default glm-5.3-flash --profile architect
hermes config set model.base_url '' --profile architect

# Kimi (Moonshot) — current: kimi-k3.1-pro (2026-10-25 实测)
# Available: kimi-k3.1-pro (ctx 1M), kimi-k3.1-pro-highspeed, kimi-k3, kimi-k2.7-code, kimi-k2.7-code-highspeed
# ⚠️ kimi-k3.1-pro 的合法 effort = low|high|max（**无 medium**）；默认 max → 实测 149s > MOA 参考席超时 120s → 会掉席。必须显式 effort=high（实测 48s）
# ⚠ Provider name must be 'kimi-custom' (NOT 'kimi-coding-cn'). The latter fails with HTTP 401
# even with a valid API key. 'kimi-custom' reads inline api_key from providers.kimi-custom.api_key.
hermes config set model.provider kimi-custom --profile qa-engineer
hermes config set model.default kimi-k3.1-pro --profile qa-engineer
hermes config set model.base_url https://api.moonshot.cn/v1 --profile qa-engineer
hermes config set providers.kimi-custom.base_url https://api.moonshot.cn/v1 --profile qa-engineer

# MiniMax Auditor — MiniMax-M3.1-Flash (2026-10-25 实测)
hermes profile create security-ops --clone-from default
hermes config set model.provider minimax --profile security-ops
hermes config set model.default MiniMax-M3.1-Flash --profile security-ops
# Optionally write SOUL.md: cp ~/.hermes/skills/autonomous-ai-agents/minimax-auditor/SKILL.md ~/.hermes/profiles/security-ops/SOUL.md

# Xiaomi MiMo — mimo-v2.6-flash (2026-10-25 实测；mimo-v2.5 全系已下线 → 400 Unsupported)
# Plugin: hermes-agent/plugins/model-providers/xiaomi (built-in)
# ⚠ supports_health_check=False → hermes status does NOT show this provider even when key is valid
### Use with Kanban
Create profile:
```bash
hermes profile create data-engineer --clone-from default
hermes config set model.provider xiaomi --profile data-engineer
hermes config set model.default mimo-v2.6-pro --profile data-engineer
hermes config set model.base_url '' --profile data-engineer
```
hermes config set model.default mimo-v2.6-flash --profile data-engineer
hermes config set model.base_url '' --profile data-engineer
# Write SOUL.md for reviewer identity

# worker-nvidia was removed 2026-06-16 (per user request).
# solution-strategist: removed 2026-06-16, RE-ADDED 2026-08-22 (当时为 Qwen3.7-Plus @ alibaba-coding-plan, 国内端点).
# ⚠️ 2026-11-18 更新：solution-strategist 现为 MiniMax-M3.1-Flash / minimax-cn（已统一到 5 评审席同族模型）。
#    Qwen 已分给阶段0 事实层席 `audit-scanner`（qwen3.8-flash）。
# 配置: provider=alibaba-coding-plan, model=qwen3.8-flash, key 在 profile .env 的 ALIBABA_CODING_PLAN_API_KEY/BASE_URL
# ⚠️ ALIBABA_CODING_PLAN_BASE_URL 覆盖 provider 默认端点；丢失该 env 会 401（intl 端点不认这把 key）
```

### 4. Write SOUL.md for each worker

Each worker needs a distinct identity with clear specialization. Write `~/.hermes/profiles/<worker>/SOUL.md` with:
- Name and model identity
- Specialized domain
- Communication style
- Language preference

See `references/worker-souls.md` for the full templates used in this setup.

### 5. Configure the orchestrator

```bash
hermes profile create orchestrator --clone-from default
hermes config set model.provider deepseek --profile orchestrator
hermes config set model.default deepseek-v4-flash --profile orchestrator
```

Write `~/.hermes/profiles/orchestrator/SOUL.md` describing its role as task decomposer and distributor.

### 6. Enable Kanban in the default profile

```yaml
# In ~/.hermes/config.yaml:
kanban:
  orchestrator_profile: orchestrator
  auto_decompose: true
  dispatch_in_gateway: true
  dispatch_interval_seconds: 60
```

### 7. Initialize Kanban

```bash
hermes kanban init
# Discovers all profiles automatically
```

### 8. Ensure gateway is running

```bash
hermes gateway status
# If stopped: hermes gateway start
# The gateway hosts the kanban dispatcher
```

## Verification

### Quick connectivity test per worker

```bash
# Test each worker individually (parallel loops on macOS are unreliable — no `timeout` command, and shell backgrounding can cause timeouts)
for p in architect qa-engineer security-ops data-engineer; do
  echo "=== $p ===\n$(hermes -p "$p" chat -q "只回OK" 2>&1 | tail -3)"
  echo ""
done
# If 1 message or error text: check provider/key/model.

### End-to-end test

```bash
# Trigger the orchestrator with a complex task
hermes -p orchestrator chat -q "将以下任务分解并分配给合适的worker：分析目标市场最近一周走势并给出建议"
```

Then check the board:

```bash
hermes kanban list
# Should show tasks with status: ready → running → done
```

## Pitfalls

### delegate_task ignores delegation config (Hermes bug)

`delegate_task` does NOT read from the `delegation.model` / `delegation.provider` config section. It appears to hardcode the subagent model to whatever was active at session start, ignoring later config changes and the explicit delegation settings.

**Symptoms:**
- `delegate_task` uses `qwen-plus` even when `delegation.model: deepseek-v4-pro`
- Error 401 if the hardcoded model's key is invalid
- `/reset` does NOT fix it — the bug persists across sessions

**Workaround A** — Use `terminal` to spawn worker profiles directly:
```bash
# Parallel execution with individual model control
hermes -p architect chat -q "analyze financial data" 2>&1 &
hermes -p qa-engineer chat -q "research company history" 2>&1 &
wait
```

In Python via execute_code:
```python
from hermes_tools import terminal
terminal("hermes -p architect chat -q '...' ", background=True, notify_on_complete=True)
terminal("hermes -p qa-engineer chat -q '...' ", background=True, notify_on_complete=True)
```

**Workaround B** — Use the Kanban system (gateway dispatcher spawns profiles directly):
```bash
hermes -p orchestrator chat -q "decompose and distribute this task..."
```

The Kanban dispatcher bypasses `delegate_task` entirely — it spawns worker profiles natively, so this bug doesn't affect it.

### Wrong base_url in cloned profiles

When cloning a profile, the `model.base_url` may point to the source profile's provider API. **Always clear or correct base_url** for each worker:

```bash
hermes config set model.base_url '' --profile architect
```

Symptom: API calls fail with authentication errors even though the key is valid, because requests are sent to the wrong endpoint.

### DashScope China endpoint: env var vs direct api_key

The `alibaba` provider may not resolve `DASHSCOPE_API_KEY` from `.env` correctly when using a China-endpoint key. If 401 persists even with correct base_url and valid key:

```bash
# Set the key directly in model config (not env)
hermes config set model.api_key "sk-..." --profile solution-strategist
```

Alternatively use `execute_code` to inject the key into config.yaml because `hermes config set` may redact long secret values. See `references/dashscope-china-endpoint.md` for full diagnostic steps.

### API key not inherited

Cloned profiles get their own `.env` copy at clone time. If you add new API keys to the default `.env` later, they won't propagate to existing profiles. **Re-clone or manually sync** the `.env` file.

### Expired/invalid API keys

Run `hermes auth list` to check credential health. A `(re-auth may be required)` note or `auth failed` status means the key needs renewal.

### Qwen/DashScope account arrears

If ALL DashScope models (including previously-working ones like `qwen-plus`) suddenly return HTTP 400 "Arrearage — Access denied, account not in good standing": the account has overdue payment. Even models that were free-tier may be blocked. Top up at https://dashscope.aliyun.com/. After recharge, `qwen3.7-max` should work immediately.

### Kimi provider name must match the endpoint you intend

Two working shapes; mixing them is what produces 401:

| Provider name | Endpoint | Credential | Works when |
|---|---|---|---|
| `kimi-coding-cn` | `api.moonshot.cn/v1` | `KIMI_CN_API_KEY` | you want Moonshot's **China** endpoint |
| `kimi-custom` | `api.moonshot.cn/v1` (inline `providers.kimi-custom.api_key`) | inline api_key in config | you carry the key in config instead of `.env` |

**The failure mode to avoid:** configuring `kimi-coding-cn` with a key that belongs to a different provider, or expecting the `kimi-coding-cn` provider name to resolve the international `MOONSHOT_API_KEY`. The provider name selects the **key-resolution + endpoint pair**; it is not interchangeable with the other name for the same model. Verify with a real 1-token call before blaming the model.

### Worker models are pinned per profile — changing the main model does not touch them

Each worker runs under its own profile home (`HERMES_PROFILE` injected by the dispatcher), so its `model:` block is independent of the default profile. Consequences that keep biting:

- Switching the default/main model leaves every worker on its own model — **that is the intended design**, not an oversight. Do not "sync" them unless the user asks for a fleet-wide version review.
- To change one worker, edit that profile's `config.yaml` only. `hermes config set model.default <id> --profile <worker>` is the supported path (the config file is write-protected to agent tools).
- A card can override its worker's model individually (`hermes kanban set-model <card_id> <model> --provider <p>`); "clear" reverts to the profile default. Always check for cards carrying overrides before assuming a board-wide switch.
- After changing a worker's model, prove it end-to-end: `hermes -p <worker> chat -q '只回复OK'` must return, and the reply must land in **that profile's** state.db. `hermes doctor` only checks that the provider's `/models` endpoint is reachable — it reports ✓ even when the account has no balance or the model ID was retired, so a doctor ✓ is not evidence the worker can run.

**Available Kimi models (verified 2026-07-12):**
- `kimi-k3.1-pro` — reasoning, ctx 1,048,576（k2.6 为 262,144）；effort 仅 low|high|max
### Available Kimi models (live-checked 2026-10-25):
- `kimi-k3` ★ recommended (newest general flagship)
- `kimi-k3.1-pro` / `kimi-k3.1-pro-highspeed`
- `kimi-k2.6` — general multimodal with reasoning, 262K context
- `kimi-k2.7-code` / `kimi-k2.7-code-highspeed` — coding-specific
- `kimi-k2.5`
- Various `moonshot-v1-*` legacy models

`kimi-k2.6` is still fully operational (confirmed working).
`kimi-k3.1-pro` is fully operational (confirmed working 2026-10-25).

### Dispatcher not picking up tasks

Check:
1. Gateway is running: `hermes gateway status`
2. Kanban is initialized: `hermes kanban list` should work
3. Tasks are in `ready` state (not `todo` with unmet dependencies)
4. The worker profile's model actually works (test with `hermes -p <worker> chat -q "test"`)
5. **No concurrency cap is holding it**, and the assignee names an existing Hermes profile (a control-plane "lane" name lands in `skipped_nonspawnable`, an expected steady state, not a fault).

**Never read `kanban.max_in_progress: null` as "unknown" or as "a limit" — resolve the EFFECTIVE value.** The dispatcher pushes an unset/invalid value through a memory-derived fallback `clamp(MemTotal / 512MB, 2, 8)` which **fails open to no cap** when the host memory sample is unavailable. The same `null` in config can therefore mean an enforced cap on one machine and completely unlimited fan-out on another; measuring is the only safe move:

```bash
~/.hermes/hermes-agent/venv/bin/python -c "
import sys; sys.path.insert(0,'~/.hermes/hermes-agent')
from hermes_cli.kanban_db_dispatch import resolve_max_in_progress, configured_max_in_progress, derive_default_max_in_progress
c = configured_max_in_progress()
print('configured =', c, '| derived =', derive_default_max_in_progress(), '| effective =', resolve_max_in_progress(c))
"
```

Two caps exist and are independent: `kanban.max_in_progress` (global; counted host-wide across boards) and `kanban.max_in_progress_per_profile` (per assignee — when set, extra cards wait in the `skipped_per_profile_capped` bucket, surfaced as "profile busy" and deliberately distinct from "stuck"). A live memory-pressure guard can also throttle a tick regardless of the static cap.

**A card sitting in `todo` is almost always gated by its PARENTS, not by a slot.** `hermes kanban show <id>` prints `parents: ...`; the child stays put until every parent is `done`. Never report a dependency wait as "no free concurrency slot" — the fixes are opposite (wait vs. unlink) and the user will act on the wrong one. And never release a real gate just to get a card moving: a verification card that runs before its artifact exists validates nothing.

### Worker crashes silently (protocol violation)

Kimi K2.7-code has been observed to exit without calling `kanban_complete` or `kanban_block` (protocol violation), leaving the task `running` until the claim TTL expires. The dispatcher then retries (up to `failure_limit`). If the second retry also crashes, the task is marked `failed`.

**Symptom:** `kanban show <task_id>` shows run outcome "worker exited cleanly (rc=0) without calling kanban_complete or kanban_block — protocol violation"

**Impact:** If the synthesis card has `parents` dependency on the failed card, it stays `todo` forever. The parent task is NOT auto-promoted.

**Fix (proactive — prevent the crash):** Add `fallback_providers` to `~/.hermes/profiles/qa-engineer/config.yaml`:
```yaml
fallback_providers:
  - provider: deepseek
    model: deepseek-v4-flash
  - provider: deepseek
    model: deepseek-v4-pro
```
When Kimi crashes, the dispatcher auto-falls back to DeepSeek for that card. Output quality differs but the review completes instead of deadlocking.

**Fix (reactive — after crash):** `kanban_reclaim <failed_task_id>` to retry, or create a new synthesis card without parents using completed results only.

### `hermes status` misses some providers

Some providers have `supports_health_check=False` in their plugin definition, meaning `hermes status` (or `hermes auth list`) will NOT detect them even with a valid API key. This does NOT mean the provider is broken — the health check endpoint simply returns 401 even with a valid key.

**Affected providers:**
- **Xiaomi MiMo** (`xiaomi` provider, `XIAOMI_API_KEY`) — `/v1/models` returns 401 with valid key
- **Kimi CN** (`kimi-custom` provider, `KIMI_CN_API_KEY`) — uses `api.moonshot.cn`, doesn't show in default status check which only looks at `KIMI_API_KEY`. Old provider name `kimi-coding-cn` is broken for auth — do NOT use it.

**Diagnostic:** Test directly via curl:
```bash
# Xiaomi MiMo
curl -s https://api.xiaomimimo.com/v1/chat/completions \
  -H "Authorization: Bearer $XIAOMI_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"mimo-v2.6-flash","messages":[{"role":"user","content":"OK"}],"max_tokens":5}'

# Kimi CN
curl -s https://api.moonshot.cn/v1/chat/completions \
  -H "Authorization: Bearer $KIMI_CN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"kimi-k2.7-code","messages":[{"role":"user","content":"OK"}],"max_tokens":5}'
```
A valid response (non-401) confirms the key works.

### Profile 删除被桌面端 scheduler 复活（2026-08-27 实测 P0；2026-11-15 复核已被上游修复）

`hermes profile delete <name>` 输出 "✓ Removed" 后，**桌面端（Electron）主进程持有启动时固化的 profile 列表**（`hermes_cli/profiles.py` 的 `profiles_to_serve` 在 web_server 启动时做一次目录扫描），之后每 tick（约 1 分钟）自动重建缺失 profile 目录（SOUL.md/sessions/memories/cron/executions.db 完整骨架）。实测删除后 ~40s 目录复活，`hermes profile list` 重新显示该 profile。**gateway restart 无效**（重建源是桌面 web_server 的 Desktop cron scheduler，不是 gateway）。

**2026-11-15 复核（源码级）**：该复活路径已被上游修复，本机的残留是旧版止血手段留下的历史遗留。

| 判据 | 现状（源码） |
|---|---|
| `profiles_to_serve()` | 纯目录读，**从不创建 profile 目录**（`#94590`） |
| `_iter_named_profile_dirs()` | 只收 `entry.is_dir()` **且** 带身份标记的目录；文件/空壳一律跳过 |
| `named_profile_has_identity()` | 需 `config.yaml`/`.env`/`SOUL.md`/`profile.yaml`/`auth.json`/`state.db` 之一，否则非 profile |
| `mkdir_under_hermes_home()` | 对已删除/缺失的 named profile **拒绝物化目录** |
| `mark_named_profile_deleted()` | 写 `profiles/.deleted/<name>` tombstone（内容 `deleted`），删除后落盘 |

**终解（现行做法）**：`hermes profile delete <name>` 会先写 tombstone 再删目录，tombstone 让残留进程无法把它重新列活。不需要占位文件。

**旧版止血手段（占位文件）—— 已废弃，勿再照抄**：
```bash
rm -rf ~/.hermes/profiles/<name>/ && touch ~/.hermes/profiles/<name> && chmod 600 ~/.hermes/profiles/<name>
```
同名 0 字节文件骗过 `if not entry.is_dir(): continue`，scheduler 不再 tick、不再重建——**这是 2026-08 旧版本上唯一的止血手段**。现行源码已不需要它，而它本身会留下一个**非目录的空壳项**：不进 `hermes profile list`，但会让「按目录扫 profile」的脚本把它误当 profile，并阻断 `hermes profile delete`（`_existing_profile_dir()` 要求 `is_dir()`，非目录直接报 `No profile named '<name>'`）。

> 处置这类遗留空壳：确认无对应 tombstone 后，直接删掉该 0 字节文件；若担心旧进程复活，再补一个 `profiles/.deleted/<name>` tombstone。**动手前先 `ls -la profiles/<name>` 确认它确实是普通文件而不是目录**——两者的正确处置完全不同。

**纪律（铁律）**：删除类操作后必须等 **1-2 个 scheduler tick 周期（~90s）复查**目录是否复活，不能只看即时状态（`profile list`/`ls` 即时通过≠删除成功）。

### Profile 废弃/重命名时的 kanban.db 全量迁移清单

只改 `tasks.assignee` 不够——worker 评审卡的历史事件散落在多个表，漏一处就留下新旧混用：

| 对象 | 操作 | 坑 |
|---|---|---|
| `tasks.assignee` | `UPDATE ... WHERE assignee='旧名'` | 主迁移，最简单 |
| `task_events.payload` | `UPDATE SET payload=REPLACE(payload,'旧名','新名')` | **JSON 内嵌 assignee，本会话实测 41 条漏迁** |
| `tasks.body/title/result` | `REPLACE(...)` 文本替换 | 历史卡正文可留作背景（评审卡 body 属预期引用），但 assignee 字段必须干净 |
| 备份 | 迁移**前** `cp kanban.db backups/` | 本次教训：备份落在 assignee 迁移后、文本替换前，归属不可回滚 |

### Worker 行为两个易误判状态（2026-08-28 实测）

1. **Worker 完成但详细报告未落盘**：status=done、summary 有结论，但 `result` 为空、无附件（本次 solution-strategist 全丢只剩一句话）。读取顺序：`kanban show <id>` 看 summary → result 空则查 `~/.hermes/kanban/attachments/<id>/`（**2026-08-30 实测 5 张卡 5 份 REVIEW_REPORT.md 全部落在 attachments/，workspaces/ 为空**；早期报告也都在 attachments/ 下）→ 都没有只能靠 summary 或重跑。**预防**：评审卡 body 明确要求"完整报告写入附件（REVIEW_REPORT.md）或 result，不要只写 summary"。
2. **status=blocked 有两种情形，处理不同（2026-08-28/09-03 实测）**：①worker 主动 `kanban_block`（kind=needs_input）因发现 P0/偏离需人工裁决——**不是故障**。读 `kanban show` 的 summary 与 block reason/偏离报告后，若结论已完整可 complete+archive；若是「偏离冻结待续跑」场景则 **comment 注入用户裁决 + unblock 续跑同一张卡**（见上文「执行卡门禁式派发变体」第 12 条，勿直接 complete 丢弃未完成工作）；②超过 `--timeout` 被调度器置 blocked——同上读卡，worker 结论常已完整，`kanban complete <id> --summary "已读取结论"` 补完成 + archive，别当死卡丢弃。

### 60s dispatch interval latency

The gateway dispatcher runs on a `dispatch_interval_seconds` cycle (default 60s). New `ready` cards are not picked up immediately — they wait for the next tick. Combined with worker execution time (~1-3min), total round-trip for a 3-worker + synthesis workflow is ~3-5 minutes. Not suitable for quick iteration.

**Speed-up: change to 15s:**
```yaml
# ~/.hermes/config.yaml
kanban:
  dispatch_interval_seconds: 15
```
**⚠ Requires gateway restart to take effect.** Run `hermes gateway restart` from a terminal OUTSIDE the gateway process (not from inside a Hermes session, which will get killed by SIGTERM). Use a separate terminal window or `launchctl kickstart -k gui/$(id -u)/ai.hermes.gateway`.

The orchestrator profile needs `kanban` in its `platform_toolsets.cli` list to create tasks:

```bash
hermes config set platform_toolsets.cli '["browser","clarify","code_execution","computer_use","cronjob","delegation","file","image_gen","kanban","memory","messaging","session_search","skills","terminal","todo","tts","video","vision","web"]' --profile orchestrator
```

## Kanban 编排设置（Orchestration UI / config.yaml kanban 段）填写（2026-08-28 实测）

桌面端看板 → 编排设置页有 3 个下拉/开关 + 每个 profile 一行「说明」。**说明文字存储位置是 `profiles/<name>/profile.yaml`（default 是 `~/.hermes/profile.yaml`）的 `description` 字段——不是 config.yaml**。UI「保存」最终写入这里，因此**直接编辑 profile.yaml 的 description = 等效点 UI 保存**（renderer 从后端读）。

### 三个编排项语义（源码核实）

| 项 | 语义 | 建议 |
|---|---|---|
| `orchestrator_profile` | **仅**决定 auto-decompose fan-out 后根任务归属（`kanban_decompose.py::_resolve_orchestrator_profile`），**不**把该 profile 的 SOUL/skills 加载进分解调用 | 有 orchestrator 则保持 `orchestrator`；空=回退 default |
| `default_assignee` | 空 = 自动回退 default profile（兜底归主会话）；填 worker 会让它承接不属于自己的兜底职责 | **保持空（默认）**——主会话 description 即"兜底接盘"，语义一致；手动派卡流程此兜底几乎不触发 |
| `auto_decompose` | 仅 triage 列任务触发；手动 `kanban create` 指定 assignee 的卡不经过 triage | 手动派卡模式可保持 true（无害）或 false（省辅助 token） |

**真正的分解质量旋钮是 `auxiliary.kanban_decomposer`（provider/model）**——默认 `provider: auto, model: ''` 解析不稳定，建议显式指定（如 `deepseek` + `deepseek-v4-flash`）。`failure_limit` 建议 `3`（kimi 常超时/沙箱失败，2 偏紧）。

### description 填写规则（用户偏好，2026-08-28 确认）

1. **用中文**（任务描述是中文 → 路由语义对齐；7 个 worker 全是中文原生强模型，英文无优势）
2. **不要称呼前缀**——不写"工匠（GLM-5.1）："、"卷王（Kimi K2.6）："这类角色名+模型名，**只写能力动词描述**（用户明确："没有这个必要"）
3. 格式统一：`能力1、能力2、能力3；约束/特有能力`，全部 ≤70 字
4. 手写后 `description_auto: false` 是受保护文本

### ⚠ UI「自动」按钮陷阱（2026-08-28 实测 P1）

每行右侧「自动」按钮 = 调 `auxiliary.profile_describer` 用 **LLM 生成英文泛化描述**（如 "Specializes in A-share quantitative research..."），会**覆盖手写中文内容**并置 `description_auto: true`。用户误点一次即覆盖 data-engineer。**手写方案填完后不要再点「自动」**；被覆盖则重写 profile.yaml 并置 `description_auto: false`。

本会话最终 7 个 profile 的中文能力描述见 `references/kanban-orchestration-settings.md`。

## 模型版本审计与换版（fleet-wide）

**何时做**：用户要求「把 X 模型都换成 Y」、问「某模型是不是该升级」、或某厂商换版后要重新确认各层还能跑。

### 1. 先分层，再动手：五个层各自独立
`model:` 段（主会话 + 微信 bot）｜`jobs.json` 每个 job 的 `model`（未 pin 则跟随主模型）｜`profiles/<name>/config.yaml` 的 `model:`（各 worker 独立）｜`moa.presets.<name>.reference_models`（MOA 席显式写死）｜`delegation.model`。

换主模型**不会**连带改 worker/MOA 席；换 worker 模型**不会**改 MOA 席。用户说「都换成 Y」通常指**该厂商相关的全部层**（例：qwen → solution-strategist + MOA 席 + 兜底链），按**厂商成组**改，别按文件改。

机制证据：worker 由 `kanban_db_dispatch.py` 注入 `HERMES_PROFILE=<assignee>`，在自己的 profile home 下读自己的 config；MOA 席是 preset 里的显式槽位，与 `model:` 段无关。

### 2. `hermes doctor` 的绿灯不代表能用——它只探 `/models` 可达性
doctor 的 API Connectivity 段只发 `/models` 列举请求，**不发一次真实推理**。余额空（429）、模型已下线（400 Unsupported model）、key 失效（401）这三类它**全报 ✓**。
→ 判定任何模型「可用」必须自己发一次真实 chat 探针，**不能引用 doctor 输出**。

### 3. 模型 ID 必须先探针再写进配置——展示名 ≠ API ID
厂商展示名的大小写常与 API ID 不同：实测 `MiMo-V2.6-Flash` → 400 Unsupported、`Kimi-K3.1-Pro` → 404 Not found，而真 ID 是全小写 `mimo-v2.6-flash` / `kimi-k3.1-pro`。
→ 写配置前先拉该厂商 `/models` 列表，并对**候选 ID 逐个**发一次 1-token 探针，记下返回码。

### 4. 换版必查三件事：档位阶梯、默认档位、真实耗时
新一代模型的 effort 阶梯与默认档会变（例：`kimi-k3.1-pro` 合法档 low/high/max、**默认 max**；`glm-5.3` 不接受 medium）。
→ 档位不在新模型合法集内时，Hermes 会**静默降级到更弱的档**（clamp 取「最近更弱」），**不报错**。
→ **默认档可能比旧模型慢数倍**：MOA 席的墙钟必须 ≤ 参考席超时（`auxiliary.moa_reference.timeout`，默认 120s），否则该席**静默掉席**——按新模型**默认档**实测耗时，超时就给该席显式钉 `reasoning_effort`。

### 5. 思考型模型的输出预算：预算太小 = 假性空产出
思考 token 与正文共用 `max_tokens` 预算。预算给小会出现 `finish=length` + **正文为空**，看着像「模型坏了/空产出」，实为截断。
→ 判「空产出」前先放大预算复测（512/1024/4096 各一次）以区分截断与真故障。Hermes 参考席**不传** max_tokens（走厂商默认），故真实风险点在厂商默认而非配置。

### 6. 看板卡上可能挂着模型覆盖——换版前先查
`kanban.db` 的 `tasks.model_override` / `provider_override` 会覆盖 worker 的 profile 默认值。
→ 换 worker 模型前先 `SELECT ... WHERE model_override IS NOT NULL OR provider_override IS NOT NULL`；有覆盖须一并处理，否则「profile 改了但某些卡还是老模型」。

### 7. 改配置的通道：受保护文件走 CLI，MOA 席走行定位替换
- `config.yaml` / profile config 对 agent 工具是**写保护**的 → 用 `hermes config set <key> <val> --profile <p>`（改完回读 `hermes config get`）。
- MOA 席在 `config.yaml` 里，**不要用 yaml.dump 回写**（会破坏整份配置）→ 用带**内容+上下文断言**的行定位替换（如断言目标行 == `model: X` 且上一非空行 == `- provider: Y`），替换后立刻 `yaml.safe_load` 复核结构。
- 改前备份 + 记 sha，改后 `diff` 确认只有预期行。

### 8. 验收要三层，别只看配置回读
①**探针**：每个换过的 ID 对厂商端点发一次真实 chat，记录返回码/耗时；②**worker 端到端**：真 spawn（`hermes --profile <p> chat -q '只回复OK'`）并在**该 profile 自己的 state.db** 里确认回复原文；③**MOA 真实轮**：跑一轮 `hermes chat --provider moa --model default -q '<真实问题>'`，用 `agent.log` 的 `moa_reference: using` 计数增量（应 +席数）与 `fan-out skipped` 计数（应不变）交叉验证，再读最新 `moa-traces/*.jsonl` 确认**逐席 out_len>0 且 err=None**。

只报「配置已改」不算验收。探针配方、逐厂商实测表、失败返回码→含义对照、MOA 席换版清单见 `references/fleet-model-version-audit.md`。

## Common Commands

```bash
hermes profile list                      # See all profiles and their models
hermes kanban list                       # View task board
hermes kanban tail <task_id>             # Watch task progress
hermes kanban archive <task_id>          # Clean up completed tasks
hermes gateway status                    # Check dispatcher health
grep kanban ~/.hermes/logs/gateway.log   # Dispatcher activity log
```

## Skill Sync Across Profiles（2026-08 实测）

**背景**：worker profile 的 skills 目录是**物理独立的**（`~/.hermes/profiles/<worker>/skills/`），default profile 新建/修改的 skill **不会自动同步**到 worker。2026-08 检查发现部分 worker 缺大量业务域 skill，导致多 Agent 评审该业务系统时"盲评"——不知道分层架构、数据表结构、评审规范。

**检查缺口**（对比 default 与各 worker 的 SKILL.md 清单）：
```bash
cd ~/.hermes && python3 -c "
import os, glob
def get_skills(base):
    s = set()
    for sk in glob.glob(os.path.join(base, '**', 'SKILL.md'), recursive=True):
        s.add(os.path.relpath(os.path.dirname(sk), base))
    return s
default = get_skills('skills')
for name in ['architect','qa-engineer','data-engineer','orchestrator']:
    p = get_skills('profiles/'+name+'/skills')
    miss = sorted(default - p)
    print(name, 'total:', len(p), '| missing:', len(miss), '|', ', '.join(miss[:6]))
"
```

**同步方案**（按需精准复制，不搞全量膨胀）：
- **关键缺口 = 业务域类 + 评审规范类（见 `scripts/sync_worker_skills.py` 的 `REVIEW_SPECIAL`）**，worker 评审业务系统必须有
- data-engineer 一般已齐全（只需补评审规范 + hermes 配置类）
- 复用脚本：`scripts/sync_worker_skills.py`（参数化复制缺失 skill 目录，含 references/scripts 附属文件）
- 备份：同步前 `find <profile>/skills -name "SKILL.md" | sort > backups/<name>_before.txt`，同步后再存 after 对照

**验证**：同步后重新对比，确认业务域类全部到位、评审规范类全部到位、仍缺 = 0。

**⚠ 现有 cron 同步是「白名单式」——新建 skill 不会自动分发到 worker（实测读源码确认）**：月度 cron `~/.hermes/scripts/skill_sync_monthly.py` 只带走三类 skill：① 路径名命中业务域关键词（见 `scripts/sync_worker_skills.py` 的 `DOMAIN_KEYS`）② `REVIEW_SPECIAL`（评审规范）③ provider 额外清单。任何**新类别**的 skill（macos/诊断/运维类…）默认不会被带走，worker 会一直缺它。

分发一个新 skill 的正确三步（缺任一步都会在重建 profile 后静默失效）：
1. 手动 `cp -R` 到 6 个 profile 的同名路径：`~/.hermes/profiles/{architect,qa-engineer,security-ops,data-engineer,solution-strategist,orchestrator}/skills/<category>/<skill>/`
2. 把该 skill 的相对路径**显式加进 `skill_sync_monthly.py` 的同步集合**（先 `cp` 备份脚本），否则下次同步/重装 profile 时又会缺
3. 校验：7 份副本（源 + 6 profile）`md5` 一致；重跑脚本第二次应报「无新增」（幂等）

**⚠ 同步脚本只复制缺失目录、不更新已存在文件**：如果修改的是 worker 已拥有的 skill，重跑 sync 不会覆盖 worker 副本——必须对 worker 副本做**强制文本替换**。

**⚠️ 这个缺陷比「只补缺失」更严重：日志会主动说谎（2026-11-02 实测）**
「只复制缺失」= **从不更新已存在目录的内容**。后果不是「慢一拍」，而是**永久不一致**：
脚本输出 `无新增（**已是最新**）` —— **这句话是假的**（它只说明没有*新目录*，不代表*内容*一致）。
实测：正本改了 `devops/kanban-worker` 与 `a-share/code-review-checklist`，**7/7 profile 副本全部 LAG**，
但月度脚本每次都报「已是最新」。
→ **一道纪律写进正本而没同步 = 对 worker 完全不可见**（读了也只是旧版），
**而门禁/命中率统计**如果只看正本，会给出「纪律已落地」的假绿 —— 命中的其实全是你自己建的卡。

修法（把同步脚本改成「内容同步」而不是「缺失补齐」）：
```python
# 差量更新：正本同名文件 sha 不同则覆盖；副本独有的文件保留不删
for item in os.listdir(src_dir):
    if item in SKIP_NAMES or item in SKIP_DIRS: continue   # 运行时产物
    if os.path.isdir(s): 递归
    elif not os.path.exists(d): shutil.copy2(s, d)          # 新增
    elif sha(s) != sha(d):    shutil.copy2(s, d)              # 内容不同 → 覆盖
# 副本独有文件一律不删
```
配套两条：
- **排除运行时产物**（`baseline_*` / `review_run_*` / `.crit_fingerprint` / `__pycache__` / `*.bak-*`）——
  否则同步会把历史基线、`__pycache__` 拷进副本，**产生双份真相源**（副本里那份 fingerprint 与基线对不上）。
  ⚠️ 排除规则**必须用前缀匹配**（`name.startswith('baseline_')`），写死文件名必然漏几个，
  漏一个就是一个双份真相源。
- **同步范围要包含纪律类 skill 所在目录**（`devops/`、`autonomous-ai-agents/`）。
  旧范围只含「量化关键词 + REVIEW_SPECIAL」，**纪律类 skill 永远同步不到 worker**。

**验证（同步后必须逐项核，不能只信脚本输出）**：
```bash
# ① 内容同版：逐 profile 比 sha
for p in architect qa-engineer security-ops data-engineer solution-strategist orchestrator; do
  printf '%-16s ' $p; shasum -a 256 ~/.hermes/profiles/$p/skills/<rel>/SKILL.md 2>/dev/null | cut -c1-16
done
# ② 新纪律的关键词在各副本命中数 == 副本数
grep -rl '<新纪律的关键词>' ~/.hermes/profiles/*/skills | wc -l
# ③ 无双份真相源：副本里不应有 baseline / .crit_fingerprint
find ~/.hermes/profiles/*/skills -name 'baseline_*' -o -name '.crit_fingerprint' | wc -l   # 期望 0
# ④ 幂等：连跑两次，第二次应全部报「无变更」
```
**副本独有经验不能丢**：实测 solution-strategist / architect 的副本有正本没有的经验段
→ **覆盖前先把副本独有内容比对出来、合并进正本**，再同步；覆盖后核验那些内容仍在。
（否则「同步修好」的代价是「本地经验被冲掉」。）

**这是一条纪律能否生效的前提，不只是同步问题**：dispatched worker 加载的是**它自己 profile 下的那份**，所以只改源副本 = 该纪律对 worker 完全不可见（读了也只是旧版）。给 workers 加一条 standing rule 时，写进**源副本 + 每个 profile 副本**（orchestrator + 所有 worker-*），改完用 `grep -rl '<marker>' ~/.hermes/skills ~/.hermes/profiles/*/skills | wc -l` 核对份数是否等于副本数；私有备份镜像下的那份是 git 镜像、运行时不被读取，一并改只是保持一致。

⚠️ **光改副本不够 —— 同步机制本身也得修**。上面「强制文本替换」是一次性救火；
若不把同步脚本改成**内容同步**（差量覆盖 + 排除运行时产物 + 覆盖纪律类目录），
下一次正本修改会再次把副本甩开。**症状是脚本日志说「已是最新」而副本实际 LAG** ——
这个日志是假绿，不要拿它当验收证据。
```bash
cd ~/.hermes && python3 - <<'EOF'
import os
for profile in ['architect','qa-engineer','security-ops','data-engineer','solution-strategist','orchestrator']:
    base = f'profiles/{profile}/skills'
    if not os.path.isdir(base): continue
    for root, dirs, files in os.walk(base):
        for f in files:
            if f.endswith('.bak'): continue
            p = os.path.join(root, f)
            try:
                c = open(p, encoding='utf-8').read()
                if '旧字符串' in c:
                    open(p, 'w', encoding='utf-8').write(c.replace('旧字符串', '新字符串'))
            except Exception: pass
EOF
```
批量替换 profile 名/模型名后，用 `grep -r "旧名" ~/.hermes/profiles/*/skills/ | grep -v .bak` 终扫确认零残留。

## 看板清理：archive / gc / purge 各自释放什么（先量再动）

| 动作 | 命令 | 释放 | 可逆 |
|---|---|---|---|
| 归档 | `hermes kanban archive <ids...>` | 默认看板视图（卡转入 `--status archived`） | ✅ `--archived` 可查 |
| GC | `hermes kanban gc [--event-retention-days N] [--log-retention-days N]` | 超过保留窗口（默认 30 天）的 task_events + worker 日志 | ❌ |
| 清除 | `hermes kanban archive --rm <ids...>` | SQLite 里的卡行 | ❌ **不可逆** |

先量再谈「释放磁盘」：整个看板通常是**个位数 MB**（`du -sh ~/.hermes/kanban ~/.hermes/kanban.db`），用「省磁盘」当理由几乎总是不成立——用户真正想要的通常是清视图或让卡跑快。日志或事件不满 30 天时 `gc` 默认参数**什么都删不掉**，要如实说，不要跑一遍再报「已完成」。

**铁律：purge 前必须把 `~/.hermes/kanban/attachments/` 全量备份到 `~/.hermes/kanban/` 之外。** worker 用 `kanban_attach` 上传的交付物经常**只存在这一份**（项目目录没有、git 没有），purge 会把它们永久删掉。备份必须按**字节**校验而不是文件数——文件名可以含换行符，`for f in $(find ...)` 会按空白切分而静默漏拷（实测：漏了 1 个 22 KB 文件，而文件计数看起来仍然合理）：

```bash
BK=~/.hermes/kanban_attachments_backup_$(date +%Y%m%d); mkdir -p "$BK"
cd ~/.hermes/kanban/attachments
find . -type f -exec sh -c 'cp "$1" "$2/$(echo "$1" | cut -d/ -f2)__$(basename "$1")"' _ {} "$BK" \;
# 字节级校验：两边必须相等
find ~/.hermes/kanban/attachments -type f -exec cat {} + | wc -c
find "$BK" -type f -exec cat {} + | wc -c
```

备份落点必须在 kanban 目录**之外**：树内备份会落在下一次清理扫描的目标里。

**CLI 位置参数 vs flag 混用会白跑一轮**：`create` 用 `--parent`（可重复）；`link <parent_id> <child_id>` **两个都是位置参数**、没有 flag；`comment <task_id> <text>` 的正文也是位置参数、**没有 `--body`**。从兄弟子命令猜 flag 会换来一段 argparse usage 报错，掩盖真正的问题。`create`/`archive`/`complete` 均可用 `--json`，但 `create --json` 返回的键是 **`id`** 而非 `task_id`——只读 `task_id` 会在卡**已经建出来之后**才 KeyError，静默留下半截依赖图。

完整探针、不跑原因诊断顺序表、runbook 类交付物的复核法与清理决策表见 `references/board-concurrency-and-cleanup.md`。

## References

- `references/board-concurrency-and-cleanup.md` — 真并发上限解析探针、卡不跑的排查顺序、archive/gc/purge 收益与附件备份、CLI 位置参数陷阱
- `references/kanban-orchestration-settings.md` — 编排设置最终方案：7 个 profile 中文能力描述、三项编排值、profile.yaml 写入脚本与陷阱
- `references/kimi-cn-xiaomi-provider-quirks.md` — Kimi-CN endpoint model list, Xiaomi MiMo status-check blind spots, and setup quirks
- `references/worker-souls.md` — SOUL.md templates for each worker profile
- `references/dashscope-china-endpoint.md` — DashScope/alibaba China endpoint troubleshooting
