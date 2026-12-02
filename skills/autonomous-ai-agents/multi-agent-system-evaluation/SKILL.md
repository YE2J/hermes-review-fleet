---
name: multi-agent-system-evaluation
description: "Parallel multi-agent evaluation of system/strategy proposals using 4 specialized roles (Architect, Analyst, PM, Risk/Ops). Covers task decomposition, parallel dispatch via Kanban or delegate_task, role-specific evaluation checklists, disagreement resolution, and synthesis into structured roadmaps with verified execution."
version: 1.3.0
license: MIT
tags: [multi-agent, evaluation, architecture, system-design]
---

# Multi-Agent System Evaluation

## When To Use

Use this skill for any **non-trivial system/strategy design proposal** where:
- You need to evaluate feasibility from multiple perspectives
- The proposal has technical + domain + product + operational dimensions
- A single agent's view would miss important risks
- The user wants a thorough analysis before committing to implementation

Do NOT use for:
- Simple yes/no questions (just answer directly)
- Single-dimension technical questions (use the relevant domain skill)
- Tasks where the user explicitly wants a quick answer

## Core Methodology: 4-Role Parallel Evaluation

Dispatch **4 sub-agents in parallel** (max 3 per batch due to concurrent_children limit, send 4th separately):

| Role | Perspective | Evaluates |
|------|-------------|-----------|
| 🔧 **System Architect** | Technical feasibility, data pipelines, performance, DB, scalability | DB limits, cron reliability, factor pipelines, Mac Mini resource constraints, SQLite bottlenecks, incremental computation design, power consumption |
| 📊 **Domain Analyst / Strategy Researcher** | Whether the proposed approach actually holds in the target domain, signal validity, competitive/market state dependency | Domain-specific validity of the user's thesis, diagnostics of the core signal, crowding or regime dependency, academic references, risk warnings |
| 🎯 **Product Manager** | User needs, MVP definition, iteration roadmap, priority | What the user actually needs vs what they asked for, Phase 1/2/3 roadmap, success metrics, priority matrix (Impact × Urgency × Effort), things NOT to build |
| ⚠️ **Risk / Ops Specialist** | Data safety, cron reliability, backup, error propagation | Backup status, cron failure modes, DB corruption risk, checksum coverage, silent failures, recovery procedures, Mac Mini uptime and cooling |

## Task Decomposition Pattern

### Context each agent needs (ALL must be provided):
```
- The user's core philosophy / goal
- Complete system inventory (tables, factors, cron, skills, DB size)
- The proposed architecture / change
- Hardware constraints (Mac Mini M4 16GB is the baseline)
- Their specific role's evaluation lens
```

### Dispatch Pattern — Kanban (recommended for multi-model)

For true **multi-model dispatch** where each role runs on a different LLM (e.g. Kimi for research, GLM for code, MiniMax for audit), use Kanban cards instead of delegate_task. `delegate_task` has a known bug where all children inherit the parent model regardless of delegation config.

**⚠ Synthesis cards: do NOT use `--parent` / `parents=[]`.**
Any worker crash → the synthesis card deadlocks forever (see Pitfalls → "Kanban parents 死锁风险").
Use the parent-free pattern below: wait for all workers to reach `done`, THEN create the synthesis card with `kanban show` instructions.

**But DO use `parents=[...]` for verification / review cards.** The two cases differ in what the child does with a missing input:
- a **synthesizer** can still produce something useful from partial inputs → gate it by polling, no parents;
- a **verifier** must not run at all until the implementation exists, or its verdict is meaningless → parent-gate it and let the dependency engine hold it in `todo` until every parent is `done`.

Decision rule: **gate on parents when a partial input would produce a meaningless verdict; skip parents when a partial input only produces a partial answer.** Parent-gating is safe when a failed parent is visible and recoverable (`reclaim` / `reassign --reclaim`); it is unsafe when nobody will notice the child sitting in `todo` forever.

**CLI syntax (preferred — works from any Hermes terminal):**
```bash
# 1. Create 3 worker cards (parallel execution) — no --parent
T1=$(hermes kanban create "【评估:架构师】标题" --assignee qa-engineer --body "任务描述")
T2=$(hermes kanban create "【评估:分析师】标题" --assignee architect --body "任务描述")
T3=$(hermes kanban create "【评估:审计师】标题" --assignee security-ops --body "任务描述")

# 2. Wait for all workers to complete (check every 60s)
hermes kanban list   # wait until all 3 show status=done

# 3. Create synthesis card — NO --parent flag
hermes kanban create "【合成】多Agent评估汇总" --assignee orchestrator \
  --body "请汇总以下评审结果：
1) $T1 (qa-engineer: 研究员)
2) $T2 (architect: 工匠)
3) $T3 (security-ops: 审计师)

用 kanban show 读取各卡。对 done 卡汇总，对 failed/crashed 标记【不可用】。
输出分类(🔴/🟡/🟢)和矛盾仲裁。"

# 4. Read completed synthesis
hermes kanban show <synthesis_task_id>

# 5. If architect is "blocked" (needs_input), force-complete it:
hermes kanban complete <T2> --summary "Accepted"
```

**Python SDK syntax (alternative — requires Hermes Python venv):**

```python
# 1. Create independent work cards (parallel execution) — no parents
t1 = kanban_create(
    title="【评估:架构师】...",
    assignee="qa-engineer",
    body="role and task description"
)["task_id"]

t2 = kanban_create(
    title="【评估:分析师】...",
    assignee="architect",
    body="role and task description"
)["task_id"]

t3 = kanban_create(
    title="【评估:审计师】...",
    assignee="security-ops",
    body="role and task description"
)["task_id"]

# 2. Periodically check kanban list until all 3 are done
# 3. Create synthesis card WITHOUT parents
kanban_create(
    title="【合成】多Agent评估汇总",
    assignee="orchestrator",
    body=f"""请汇总以下3张卡的评审结果：
- {t1} (qa-engineer: 研究员)
- {t2} (architect: 工匠)
- {t3} (security-ops: 审计师)
用 kanban show 分别读取。对 done 卡汇总，对 failed/crashed 标记【不可用】。
输出分类(🔴/🟡/🟢)和矛盾仲裁。"""
)

# 4. Read the synthesis card result via kanban_show()
```

**Important — results are NOT auto-pushed.** `kanban_complete` summary does not auto-return to the calling agent. You must periodically `kanban_show(<task_id>)` to check card status and read completed summaries.

**⚠ Worker failure handling (parent-free mode):**
Since the synthesis card has NO parents, it runs immediately regardless of worker status. The orchestrator uses `kanban show` to read each worker. Workers that crashed show as `failed` — the orchestrator skips them and synthesizes with available results. **No deadlock possible.**

For the rare case of orchestrator self-crash (its model fails mid-run): use `kanban show t1/t2/t3` manually and synthesize yourself. This is faster than creating a fallback card.

**Prerequisites**: Gateway running (`hermes gateway status`), Kanban initialized, each worker profile configured with its target model.

### Dispatch Pattern — delegate_task (single-model fallback)

Use when all sub-agents can share the same model (no multi-model requirement), or when Kanban is unavailable:
```python
# Batch 1: send 3 together
delegate_task(tasks=[
    {"goal": "...architect...", "context": "...", "role": "leaf"},
    {"goal": "...analyst...", "context": "...", "role": "leaf"},
    {"goal": "...PM...", "context": "...", "role": "leaf"},
])
# Then separately send the 4th
delegate_task(tasks=[{"goal": "...ops...", "context": "...", "role": "leaf"}])
```

> **Design Mode（从理念反推系统架构）**：本节涉及特定业务域的系统设计方法，**未随本仓公开**（属私有系统资产）。

### Kanban card creation with long Chinese bodies

Shell inline `--body "长中文…"` breaks with `'utf-8' codec can't encode characters…surrogates not allowed` when the string passes through shell variable expansion (5 consecutive failures observed). The CLI has no `--body-file`. Create cards via Python subprocess list-args instead: `subprocess.run(["hermes","kanban","create",title,"--assignee",worker,"--body",body], capture_output=True, text=True, cwd=...)`. Extract task ids from the returned JSON or from a later `hermes kanban list`.

### Read worker output BEFORE synthesis; verify worker claims against disk

- `kanban show <id>`'s `result` field is usually empty — the full review lives in run summary (possibly truncated) and in `attachments/<task_id>/*.md`. Check `kanban show --json` → `latest_summary`, then the Events `attached {filename,size}` line, then `cp ~/.hermes/kanban/attachments/<task_id>/<file> <project dir>/` to archive.
- Worker P0/P1 claims can rest on wrong premises (observed: a data worker reported 4×P0, ALL rejected — searched the wrong directory and declared a script "missing", mistook a function-local variable for a "missing column", and treated planned-but-not-yet-executed work as a "design flaw"). Before creating the orchestrator card, run real commands to verify each P0/P1 (file existence / is the field an internal variable / is the work already planned in the design), and write your corrections into the orchestrator body as "主 Agent 实测校正，勿盲信 worker 自报" so wrong P0s do not block a freeze.
- **执行成果评审的“视角错位”判定**：worker 用“当前代码/数据状态”去审“设计文档”时，设计稿里写明“待执行”的项（尚未回填、尚未扩列、尚未实现的列/窗口）会被当成 P0 缺陷。判定方法：查该事项是否已在设计稿的执行分工章节列为待办 → 是则降为执行项，不入 P0。
- **汇总时顺手抓 worker 的量纲/单位笔误**（实测：3.7 分钟写成 3.7 小时，差 60×）——这类错在交叉汇总时一眼可见，写进结论避免下游按错数量级做计划。

### 自评场景：评审自己刚执行完的任务

用户说“评审本次任务执行情况 / 排查 bug”时，评审对象是自己刚的产出——卡片的构造方式决定这轮评审是查错还是拍马屁：

1. **发卡前自验全部考据并写进卡里**：产物路径、尺寸、行数、关键行号、rc，逐条实测后原样写入背景，并写明“欢迎证伪”。背景里放未验证的断言，worker 会把整轮时间花在校正前提上。
2. **主动列出“发起方声明的未验证项”**：自己知道没验的（未到验证时点、近似值、外部依赖）在卡里点名并禁止 worker 当已通过，否则它们会被当成既成事实继续推理。
3. **点名已知薄弱面让对应 worker 打**：自己心里发虚的几处（依赖 LLM 转录、静默跳过、命令执行面）直接写进相应卡片的提问里；含糊的“请全面评审”只会换回泛泛而谈。
4. **汇总卡必须带发起方的独立复核结果**，特别当某个 worker 的**修复建议本身有缺陷**时：显式写出“该建议实测取到未来日期 → 会造成永久假报警，仲裁需修正”，否则 orchestrator 会把错误建议原样收进终版。
5. **分歧点显式编号交仲裁**（谁判 P0、谁未判；同一现象两家判成两条），并要求逐条给证据。
6. **读 worker 产出的兵分两路**：先 `ls ~/.hermes/kanban/attachments/<task_id>/` 读 md 全文（归档保留）；无附件时从库里取 run summary：`sqlite3 ~/.hermes/kanban.db "SELECT summary FROM task_runs WHERE task_id='<id>' ORDER BY rowid DESC LIMIT 2;"`——归档后 `hermes kanban show <id>` 不再回显 summary，别指望它。

### 远程协作方要独立复核时，导“复核三件套”而非只给结论

当协作方（如云端 Agent）访问不到你的本地 DB（`/Users/...` 不可达、无法 sqlite3 复跑）时，光给结论文字无法验收。导出到双方共享目录（`sync/` 或 `docs/`）：
1. **结果表全表 CSV**（如 `sqlite3 -header -csv <db> "SELECT * FROM <结果表>;" > 复核_<表名>.csv`）
2. **关键分布计数**（分组计数、屏蔽前/后异常计数、最早/最晚有效日、日覆盖率）
3. **面板行数/交易日数 + 原始 SQL 全文**（把实际执行的 SQL 一并写进文本，对方才能逐字复算而不是猜你的分母）

先把材料同步过去再声称“已交付”，否则对方只能回“看不到、无法复核”。

### 验证卡（verification lane）：让「通过」真的可能失败

形态：N 张实现卡并行（无 parents）→ 一或两张**验证卡带 `parents=[全部实现卡]`**。实测有效的规则：

- **验证人不可是实现人**：验证卡必须派给没参与实现的 profile——错误的作者是最差的探测器。
- **两张验证卡只在「视角不同」时才值**：一张查完整性/一致性，一张查可证伪性/安全。同一份清单发两遍＝把同一个意见付了两次钱。
- **已经漏检过的验证卡，下一轮要给「对抗性协议」直指那个盲区**：换视角加清单救不了结构性看不见的缺陷。探针必须**正反两面**——必须**不被计入**的东西 + 必须**被计入**的东西。单面探针在坏掉的探测器上一样会「通过」。
- **两卡结论冲突时，自己实测裁断，不要投票**：两方各执相反结论是常态，而且**两方都可能是错的**——真因常是第三方。实测例：一方断言「计数永远为 0」，另一方断言「命令可用」；真相是该统计模式把**定义该字段的说明文字**也一并算进去了，两方面都没说到。
- **让验证卡报「基线」，而不只是报「结果」**：凡期望值是「0 / 从不发生」的判据，必须在机制上线**前**跑一次，让这个 0 是被**测出来**而不是被假设的。缺这一步，一个永远不会触发的门禁会以「已验证」的身份交付。
- **计数型判据先证明它能判坏**：模式要**行首锚定 + 排除占位符**，否则会命中自己的定义文本；阈值与实测值之间要留余量——**声明值 = 实测值**一律视为未验证。实测例：声明 ≤800、实测 799，余量 1 token，而该产物按协议每次投递都要加行，**首次维护即破**。

### Synthesis & Reporting Pattern

After all 4 agents return, synthesize in this order:

### 1. Consensus Table
| Topic | Architect | Analyst | PM | Ops |
|-------|:---------:|:-------:|:--:|:---:|

### 2. Disagreement Resolution
For each disagreement:
- State each agent's position and their reasoning
- **Dig into the root cause** — often disagreements come from different assumptions about the same thing (e.g., "valuation is urgent" assumes `fina_indicator` data source, but a lighter `daily_basic` alternative resolves it)
- Propose a resolution that reconciles both positions
- Sometimes the disagreement reveals a **third path** neither considered

#### 先判「口径分歧」还是「事实分歧」——两派总评相反时

两派对同一对象给出相反总评（如「放行」vs「不可信」）时，先核对各自评的是不是**同一条子链**。若各自评的是正交子链（如「因子构建正确性」vs「配套数据/Universe 就绪度」），结论并不矛盾 → 正解是**按依赖拆段放行**（哪一段依赖哪条子链就归哪段，如「检验主线立即启动 / 经济性与事件研究待修复后启动」），而不是二选一。措辞过重（"整体不可信"）与过宽（"放行"）都会误导决策，仲裁必须把两派各自的**真实边界**写出来。

同理，**同一数字两方不一致先查口径**：如触发率「86.34%」与「8.51%」分别是日覆盖口径与行占比口径，两者皆真。仲裁时逐项标注口径来源（分母是什么、按行还是按日），不要把口径差当矛盾上报。

#### 汇总产物的交付位置

orchestrator 的完整裁决附件生成在 `~/.hermes/kanban/attachments/<task_id>/`，**协作方看不见**。必须 cp 到你与对方共享的目录（如 `~/Coze/Drive/<项目>/`），否则对方会 find 不到并判定为「声称已存档但实际没落盘」，要求你补写重交。先 cp 再 archive（归档会清理 workspace）。

### 3. Structured Roadmap
Organize into phases:
- **Zero-Day Actions** (~30 min): Quick fixes that clear blockers (DB PRAGMAs, cron bugs, backup restoration, chain confirmation)
- **Phase 1** (1-2 weeks): Core signal/strategy fix — the fundamental problem
- **Phase 2** (3-6 weeks): Output layer — make the system useful daily
- **Phase 3** (6-10 weeks): Decision loop — automation + learning from results

Each phase needs: goal, specific deliverables with acceptance criteria, and a "don't do" list.

### 4. Output Format Requirements
✅ **Must be detailed** — structured sections, tables with specific numbers, concrete file paths
✅ **Must resolve disagreements explicitly** — don't gloss over conflict, show the reasoning
❌ **No vague summaries** — the user called this out ("总结太笼统，缺失太多信息")
❌ **No glossing over risks** — be honest about what you don't know

**决策呈现形状（本用户硬偏好）：**
- **多对象决策逐个推进**：涉及多个对象（多个 agent/模型/项目/缺陷）需定案时，一次只推进一个——给出**带编号选项、推荐排第一**，等确认后再进下一个。把全部对象压成一张表一次定完会被判不合格并要求重做。
- **每个待决项都写「默认动作」**（如「默认按①执行，回编号或按推荐即授权」），沉默也能推进；但**未确认前不得改生产文件**。
- **收尾必须分三栏列清**：已达标 / 部分达标 / 未闭环（含为什么不达标）。不要把“部分修复”报成“完成”；自己实测发现的不达标项即使 worker 声称通过也要写出来。

## Domain-Specific Evaluation Checklist

> 面向特定业务域的分层检查清单（数据层 / 定时层 / 计算流水线 / 策略层）**未随本仓公开**（属私有系统资产）。

## Pitfalls

- **Kanban parents 死锁风险（区分两种卡）**: 合成卡**不要**用 `--parent`/`parents=[]`——任何 worker 崩溃都会让 orchestrator 永久等待；改用「等全部 done → 再建合成卡 → 合成卡内用 `kanban show` 读结果」。**但验证卡必须用 parents**（否则会在实现完成前就下结论）；验证卡的死锁风险由 reclaim/reassign 兜底，前提是有人会看板。
- **`hermes kanban dispatch` 打印 `Spawned: 0` 不等于没派发**: gateway 会在两次 tick 之间自己认领 ready 卡。判断真实进度只看 `hermes kanban list` 的状态与 worker PID，不看 spawn 计数。收完卡必须 `hermes kanban archive <id>`——板上还挂着 done 卡不算完成。
- **等待要有界且自行实现 deadline**: 单次调用内轮询、命中终态即退出；不要 shell 调 `timeout`（macOS 无此命令），也不要开无上限的长 sleep。
- **结果不会自动回传**: Kanban card 的 `kanban_complete summary` 不会自动推送到母进程。必须通过 `kanban_show(task_id)` 手动拉取。多模型评估时需轮询检查各卡状态。
- **delegate_task ignores delegation config (已知Bug)**: `delegate_task` 会忽略 `delegation.model`/`delegation.provider` 配置，子代理全部继承母进程模型。需要多模型派发时必须使用 Kanban 方案。
- **batch size limit**: `delegate_task` max 3 concurrent children per user. Send 4th as separate call.
- **Sub-agent model**: children inherit parent model + fallback chain unless pinned in config. They default to English output unless you specify language in context.
- **4th agent ordering**: The "wait for all to complete" only works within a single batch. Send the 4th agent separately — its result arrives as its own message later, not grouped with the batch.
- **Too many topics in one evaluation**: Limits output quality. Keep the scope focused (e.g., "evaluate this proposed 3-layer quant architecture" — not "and also design the UI").
- **User language**: If the user writes in Chinese, pass `respond in Chinese` in the context to each subagent. Otherwise they default to English summaries.
-- **复核 each fix**: User requires verification (复核) after every change, with explicit confirmation before proceeding to the next item.
- **P0 issue taxonomy reference**: See `references/p0-issue-taxonomy.md` for the 7-category P0 classification system discovered during 4-model review. Use this as a checklist when auditing data infrastructure.
