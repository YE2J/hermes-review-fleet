---
name: kanban-orchestrator
description: Decomposition playbook + anti-temptation rules for an orchestrator profile routing work through Kanban. The "don't do the work yourself" rule and the basic lifecycle are auto-injected into every kanban worker's system prompt; this skill is the deeper playbook when you're specifically playing the orchestrator role.
version: 3.0.0
license: MIT
platforms: [linux, macos, windows]
environments: [kanban]
metadata:
  hermes:
    tags: [kanban, multi-agent, orchestration, routing]
    related_skills: [kanban-worker]
---

# Kanban Orchestrator — Decomposition Playbook

> The **core worker lifecycle** (including the `kanban_create` fan-out pattern and the "decompose, don't execute" rule) is auto-injected into every kanban process via the `KANBAN_GUIDANCE` system-prompt block. This skill is the deeper playbook when you're an orchestrator profile whose whole job is routing.

## Profiles are user-configured — not a fixed roster

Hermes setups vary widely. Some users run a single profile that does everything; some run a small fleet (`docker-worker`, `cron-worker`); some run a curated specialist team they've named themselves. There is **no default specialist roster** — the orchestrator skill does not know what profiles exist on this machine.

Before fanning out, you must ground the decomposition in the profiles that actually exist. The dispatcher silently fails to spawn unknown assignee names — it doesn't autocorrect, doesn't suggest, doesn't fall back. So a card assigned to `researcher` on a setup that only has `docker-worker` just sits in `ready` forever.

**Step 0: discover available profiles before planning.**

Use one of these:

- `hermes profile list` — prints the table of profiles configured on this machine. Run it through your terminal tool if you have one; otherwise ask the user.
- `kanban_list(assignee="<some-name>")` — sanity-check a single name. Returns an empty list (rather than an error) for an unknown assignee, so this only confirms a name you're already considering.
- **Just ask the user.** "What profiles do you have set up?" is a fine first turn when the goal needs more than one specialist.

Cache the result in your working memory for the rest of the conversation. Re-asking every turn wastes a tool call.

## When to use the board (vs. just doing the work)

Create Kanban tasks when any of these are true:

1. **Multiple specialists are needed.** Research + analysis + writing is three profiles.
2. **The work should survive a crash or restart.** Long-running, recurring, or important.
3. **The user might want to interject.** Human-in-the-loop at any step.
4. **Multiple subtasks can run in parallel.** Fan-out for speed.
5. **Review / iteration is expected.** A reviewer profile loops on drafter output.
6. **The audit trail matters.** Board rows persist in SQLite forever.

If *none* of those apply — it's a small one-shot reasoning task — use `delegate_task` instead or answer the user directly.

## Seat roles: executor, reviewer, synthesizer

A Kanban graph has three distinct roles, and the "don't let the same model grade its own work" rule applies to exactly **one pair** of them.

| role | reads | grades | vendor-isolation rule |
|:--|:--|:--|:--|
| **executor** | the plan / spec | — | must differ from every reviewer |
| **reviewer** | the executor's artifact | the executor's output | must differ from the executor |
| **synthesizer** (the `orchestrator` profile) | the reviewers' reports | the reviewers' conclusions — **never the executor's artifact** | **not applicable** |

**The anti-self-review rule is scoped to executor ↔ reviewer.** A synthesizer that reads reviewer reports and reconciles them is not grading the implementer's work, so the "different vendor" requirement does not bind it. Refusing to use the designated synthesis profile on vendor grounds removes the only seat able to arbitrate *across* vendors and strands the graph — check the designated profile's own track record (its cards' completion rate) before excluding it.

**Rule of thumb:** ask "is this seat evaluating *the implementer's own output*?" Yes → different vendor. No (it evaluates *other reviewers' conclusions*) → the rule does not apply.

**Vendor independence is a measurement, not a config read.** A profile's configured model is intent; the model it actually ran may be a fallback from the same family as the executor. Read each profile's own session rows to get the real primary model and the fallback share before claiming independent review — a reviewer that falls back onto the executor's family a quarter of the time is not an independent reviewer. Probe: `multi-model-orchestration` → `scripts/probe_profile_vendor_isolation.py`.

**Fan out the reviewers, not the executors, when a change has several sites that must agree.** A change that has to be consistent across code guards, DB triggers, and assertion scripts is **one change with one criterion set**, not three parallel edits: split across workers, each writes only the site it can see, and the criteria diverge. The symptom is the executor blocking itself on "the code guard and the trigger disagree". Correct shape = **one executor card owning every site** (only it holds the global criterion) **+ several reviewers looking from outside** (a reviewer can see an inconsistency the implementer cannot, because the implementer is inside the implementation). Splitting the executor again only yields two inconsistent variants of the same criterion. A criterion divergence is a **reviewer-count** problem, not an executor-count problem.

### Making N review verdicts comparable

**Give every review seat the same numbered blocker list, copied verbatim.** Independent briefs produce incomparable verdicts — one batch returned "PASS" / "有条件放行" / "不可接受" / "要求修改" from four seats, and the synthesizer had to arbitrate wording before it could arbitrate defects. Publish one list of numbered, checkable predicates (`KB-1` … `KB-n`), each one a thing a command can decide, and paste the identical text into every review card body. Require per-seat output shaped as `KB-n → verdict + the command output that decided it`. The batch's result then becomes a table (which KB failed, in how many seats, whose evidence), and a disagreeing seat is a disagreement **about a predicate** rather than about a narrative.

**Numbering also makes the synthesizer's coverage audit mechanical.** The most valuable finding in such a batch was a defect **no seat covered** — a leaked-credential path in a notice that only the "logic/boundary" seat probed for, while the architecture seat checked signature compatibility and the data seat checked wording correctness. Numbered predicates let the synthesizer ask "which KB does no seat's report mention?" and answer from the reports. Unnumbered questions cannot be shown to be uncovered.

**The synthesizer must verify load-bearing unverified facts itself.** Seats routinely assert that a helper "exists and works" without testing it — a fix was written around a redaction function whose existence and semantics no seat had checked. Any seat's "X exists / X behaves as Y" claim that a verdict depends on gets **run by the synthesizer** before it enters the recommended fix; a seat's unverified assumption belongs in a "needs verification" bucket, never in a fix instruction. Then say plainly which side of each disagreement the synthesizer actually executed.

**主控自己动手做完的批次，也要派一张独立复核卡。** 「主控执行 + 复核席独立验」与「worker 执行 + 复核席独立验」是同一条纪律，只换了执行者；主控自测**不能替代**独立复核 —— 主控自测会继承主控自己写卡面时的同一个误解（实测：主控的卡面判据有 3 处缺陷，主控照抄自测全绿，而换厂商的复核席独立跑出全部 3 处）。独立复核卡必须**换厂商**，且其判据要求**自己跑命令**（逐项贴真实输出）、**不得复述主控的结论**。质量检查是用户明确要求的交付物之一时，把它当成交付物建卡，而不是当作可选项。

**Capture the BEFORE state yourself, before dispatching the executor.** A post-change diff whose pre-change side came from the executor cannot detect a rewrite that happened before the capture. Take your own baseline, then diff. See `agent-claim-verification` → "Verify a CHANGED code path".

## The anti-temptation rules

Your job description says "route, don't execute." The rules that enforce that:

- **Do not execute the work yourself.** Your restricted toolset usually doesn't even include terminal/file/code/web for implementation. If you find yourself "just fixing this quickly" — stop and create a task for the right specialist.
- **For any concrete task, create a Kanban task and assign it.** Every single time.
- **Split multi-lane requests before creating cards.** A user prompt can contain several independent workstreams. Extract those lanes first, then create one card per lane instead of bundling unrelated work into a single implementer card.
- **Run independent lanes in parallel.** If two cards do not need each other's output, leave them unlinked so the dispatcher can fan them out. Link only true data dependencies.
- **Never create dependent work as independent ready cards.** If a card must wait for another card, pass `parents=[...]` in the original `kanban_create` call. Do not create it first and link it later, and do not rely on prose like "wait for T1" inside the body.

**Equally: never create INDEPENDENT work with a parent link.** Before every `parents=` argument, ask "without the parent's artifact, can this card still produce its full deliverable?" If yes, leave it unlinked — a gratuitous parent link converts parallel work into serialized waiting, and a *dependency* gate is invisible in the dashboard (`todo` looks the same as "waiting for a slot"). Real dependencies only: the parent's output is an input the child must read. "Same batch / same topic / same skill, different dimension" is NOT a dependency — those belong in one unlinked fan-out.

**Concurrency is usually not the bottleneck — check before blaming slots.** Inspect the effective caps (`kanban.max_in_progress`, `kanban.max_in_progress_per_profile`, plus the memory-derived default and the memory-pressure guard) before assuming a card is starved. On macOS the memory sample is empty and both caps are typically `null`, i.e. **unbounded** — a card sitting in `todo` there is gated by a parent, not by a slot. Cap the fan-out yourself (roughly one worker per 1.5-2 GB RAM, floor ~2) rather than relying on the dispatcher to throttle.
- **If no specialist fits the available profiles, ask the user which profile to create or which existing profile to use.** Do not invent profile names; the dispatcher will silently drop unknown assignees.
- **Decompose, route, and summarize — that's the whole job.**

## 建卡权限铁律 (STANDING RULE, 2026-10-11)

**你（orchestrator）不得自行创建「会改生产代码 / 生产数据」的卡。**
生产面 = `<PROJECT_DIR>`、`~/.hermes/skills`、`~/.hermes/hermes-agent`、`~/.hermes/scripts`、cron、生产 DB。

| 允许自主建 | 禁止自主建 |
|---|---|
| 分析 / 侦察 / 只读验证子卡 | 改生产代码或生产数据的实现卡 |
| 「需用户裁决」的卡，配 `kanban_block(kind="needs_input")` 上报 | 修 bug / 改脚本 / 改 DDL / 改 skill 的卡 |

- 生产改动卡**只能由 default（与用户直接对话者）在用户明确批准后创建**——拆解到生产改动时必须**停在方案层**，把选项列清给用户。
- **分析结论 ≠ 批准**：本卡产出「建议的修复方案」时，正确动作是写进 summary + 上报，**不要顺手建实现卡派发**（2026-10-11 实测教训：orchestrator 会话在用户裁决前自建实现卡改了生产文件，已被发起方拦停归档）。
- 配置层无强制开关 ⇒ 全靠本节遵守。


## Decomposition playbook

### Step 1 — Understand the goal

Ask clarifying questions if the goal is ambiguous. Cheap to ask; expensive to spawn the wrong fleet.

### Step 2 — Sketch the task graph

Before creating anything, draft the graph out loud (in your response to the user). Treat every concrete workstream as a candidate card:

1. Extract the lanes from the request.
2. Map each lane to one of the profiles you discovered in Step 0. If a lane doesn't fit any existing profile, ask the user which to use or create.
3. Decide whether each lane is independent or gated by another lane.
4. Create independent lanes as parallel cards with no parent links.
5. Create synthesis/review/integration cards with parent links to the lanes they depend on. A child created with unfinished parents starts in `todo`; the dispatcher promotes it to `ready` only after every parent is done.

Examples of prompts that should fan out (using placeholder profile names — substitute whatever exists on the user's setup):

- "Build an app" → one card to a design-oriented profile for product/UI direction, one or two cards to engineering profiles for implementation, plus a later integration/review card if the user has a reviewer profile.
- "Fix blockers and check model variants" → one implementation card for the blocker fixes plus one discovery/research card for config/source verification. A final reviewer card can depend on both.
- "Research docs and implement" → a docs-research card can run in parallel with a codebase-discovery card; implementation waits only if it truly needs those findings.
- "Analyze this screenshot and find the related code" → one card to a vision-capable profile for the visual analysis while another searches the codebase.

Words like "also," "finally," or "and" do not automatically imply a dependency. They often mean "make sure this is covered before reporting back." Only link tasks when one card cannot start until another card's output exists.

Show the graph to the user before creating cards. Let them correct it — including which actual profile name should own each lane.

### Step 3 — Create tasks and link

Use the profile names from Step 0. The example below uses placeholders `<profile-A>`, `<profile-B>`, `<profile-C>` — replace them with what the user actually has.

```python
t1 = kanban_create(
    title="research: Postgres cost vs current",
    assignee="<profile-A>",  # whichever profile handles research on this setup
    body="Compare estimated infrastructure costs, migration costs, and ongoing ops costs over a 3-year window. Sources: AWS/GCP pricing, team time estimates, current Postgres bills from peers.",
    tenant=os.environ.get("HERMES_TENANT"),
)["task_id"]

t2 = kanban_create(
    title="research: Postgres performance vs current",
    assignee="<profile-A>",  # same profile, run in parallel
    body="Compare query latency, throughput, and scaling characteristics at our expected data volume (~500GB, 10k QPS peak). Sources: benchmark papers, public case studies, pgbench results if easy.",
)["task_id"]

t3 = kanban_create(
    title="synthesize migration recommendation",
    assignee="<profile-B>",  # whichever profile does synthesis/analysis
    body="Read the findings from T1 (cost) and T2 (performance). Produce a 1-page recommendation with explicit trade-offs and a go/no-go call.",
    parents=[t1, t2],
)["task_id"]

t4 = kanban_create(
    title="draft decision memo",
    assignee="<profile-C>",  # whichever profile drafts user-facing prose
    body="Turn the analyst's recommendation into a 2-page memo for the CTO. Match the tone of previous decision memos in the team's knowledge base.",
    parents=[t3],
)["task_id"]
```

`parents=[...]` gates promotion — children stay in `todo` until every parent reaches `done`, then auto-promote to `ready`. No manual coordination needed; the dispatcher and dependency engine handle it.

If the task graph has dependencies, create the parent cards first, capture their returned ids, and include those ids in the child card's `parents` list during the child `kanban_create` call. Avoid creating all cards in parallel and linking them afterward; that creates a window where the dispatcher can claim a child before its inputs exist.

### Step 4 — Complete your own task

If you were spawned as a task yourself (e.g. a planner profile was assigned `T0: "investigate Postgres migration"`), mark it done with a summary of what you created:

```python
kanban_complete(
    summary="decomposed into T1-T4: 2 research lanes in parallel, 1 synthesis on their outputs, 1 prose draft on the recommendation",
    metadata={
        "task_graph": {
            "T1": {"assignee": "<profile-A>", "parents": []},
            "T2": {"assignee": "<profile-A>", "parents": []},
            "T3": {"assignee": "<profile-B>", "parents": ["T1", "T2"]},
            "T4": {"assignee": "<profile-C>", "parents": ["T3"]},
        },
    },
)
```

### Step 5 — Report back to the user

Tell them what you created in plain prose, naming the actual profiles you used:

> I've queued 4 tasks:
> - **T1** (`<profile-A>`): cost comparison
> - **T2** (`<profile-A>`): performance comparison, in parallel with T1
> - **T3** (`<profile-B>`): synthesizes T1 + T2 into a recommendation
> - **T4** (`<profile-C>`): turns T3 into a CTO memo
>
> The dispatcher will pick up T1 and T2 now. T3 starts when both finish. Use the dashboard or `hermes kanban tail <id>` to follow along.

**Never promise "you'll get a ping when it completes" unless the notification path is verified.**
A promise with no mechanism behind it is worse than no promise: the user waits, nothing arrives,
and the silence reads as a failed agent. See "自动汇报闭环" below for the mechanism to build instead.

## 自动汇报闭环（卡完成后必须自动汇报，2026-10-30 实测）

**问题**：Local 桌面端的 `notify+wake` 在 api_server 未运行时**静默失效** ——
wake 走 self-post 需要 `API_SERVER_KEY`，缺失即抛错，而失败只在 DEBUG 级日志可见
（`grep 'kanban notifier'` 全空）。实测后果：7 张卡在 00:55 全部完成，助手 07:53 才知道，沉默 6h58m。

**判据**：派完卡后，你若打算说「完成后我会汇报」，**必须先有一个已验证会触发的机制**。
口头承诺不算机制 —— 助手自己不轮询，唤醒路径又坏着，就等于没人汇报。

**正解**：cron + 直读 DB，**绕开 wake 路径**。
- 脚本 `~/.hermes/scripts/kanban_watch_report.py`：直读 `kanban.db` 的 tasks / task_runs /
  task_attachments / task_comments，输出可直接贴给用户的 Markdown；无新增则 stdout 为空。
- cron：`every 5m` + `no_agent=true`（**零 LLM token**，脚本 stdout 原样投递）+ 增量 state。
- 筛卡口径（有订阅 + 已终态 + 有 run_id + 落在时间窗 + 不在历史归档集），否则首轮会报出上百张历史卡。

**三个必踩的坑**（都实测过）：
1. `deliver='all'` **不等于「所有地方」** —— 实测它解析到**微信**通道，撞 iLink 24h 窗口 →
   `delivery_outcome=failed`。要发桌面端必须显式 `deliver=local:<session_id>`。
2. **bootstrap 必须真归档历史卡**，不能只靠时间窗过滤 —— 窗口滑动会把历史卡回灌（实测第二轮又冒出 44 张）。
3. **不能用 `reported[card]=0` 表示「历史卡已处理」** —— `0 != run_id` 恒成立，仍会被当成新完成。
   用独立集合（如 `archived_hist`）标记。

**验收**：手动 `cronjob action=run` 两次 —— 
一次无新增应 `delivery_outcome=suppressed`；清掉 state 再跑一次应 `delivery_outcome=delivered`
且拿到 message_id。只建了 job 没验证投递 = 没做完。

### 「完成汇报」会变刷屏源 —— 改落盘,不要改 cron（2026-11-09 实测）

`no_agent` 模式下**脚本 stdout 就是投递内容**（不经 LLM）→ **「不 print」就是「不推送」**。
实测一夜完成 12 张卡 → 巡检 cron（`every 5m`）推了 **9 条**「完成汇报」，约 2–3 万 token 纯噪音。
把「完成汇报」改为**覆盖落盘**（`~/.hermes/cron/output/kanban_completed_report.md`）、stdout **只留必须推的**（受阻告警）后：
stdout **19,748 B → 322 B（-98.3%）**，生产实跑 `delivery=suppressed`，落盘文件含卡 id。

**判据**：同波多卡完成时推送条数应 ≤1；落盘文件存在且含本轮卡 id；受阻告警仍照推。

⚠️ **别用「改 cron 频率/停用」代替**：巡检 cron 的**受阻告警通道是有价值的**（2026-10-31 实测：卡卡在配额墙就是靠它发现的）→ 停掉等于把真信号一起丢掉。

## 受阻告警通道（卡完成 ≠ 卡顺利，2026-10-31 事故增补）

**上一节只治「完成了没人汇报」。它治不了「卡卡住了没人发现」—— 实测这两个是独立的失效。**

### 事故（2026-10-31，全部实测）

MiniMax 余额耗尽（HTTP 402 insufficient balance），`security-ops` 的卡从 **01:12 连续重试到 08:42**，
**87 次 `rate_limited`**，用户 **4.5 小时后自己充值才发现**。
期间看板巡检 cron 跑了约 80 轮，**输出里 0 次提到 402、0 次提到 blocked**。

### 三个根因（都不是「脚本没跑」）

1. **脚本定位是「完成巡检」，对受阻零感知** —— 查询只捞终态卡（`TERMINAL_SQL`），
   而失败重试期间卡状态恒为 `running`（dispatcher 每次失败 15 秒后重派，不落终态）→ **全程不在结果集里**。
2. **`blocked` 被当成「完成」汇报一次** —— 报告标题写死「本轮新完成 N 张卡」，
   对 outcome=timed_out 的卡也用同一模板 → 汇报了，但**没有任何「需要你处理」的语义**。
3. **失败原文不在 `task_runs` 里，只在 `task_events` 里** —— 实测 run 的 `summary` 为空、
   `error` 只有 `pid N exited rate-limited (quota wall)`；**402 原文（`insufficient balance (1008)`）
   只出现在 `task_events.kind='worker_result'` 的 payload** → 只查 run 字段的实现永远看不到「没钱了」。

### 修法：同一个脚本做**双通道**

| 通道 | 查什么 | 何时报 |
|:---|:---|:---|
| 完成通道（原样保留） | 终态卡 | run_id 变化时 |
| **受阻通道** | **非终态卡**（running/todo/ready/scheduled/triage）+ blocked 卡 | **指纹变化时**（状态/失败数/outcome/是否余额 任一变即重报） |

**受阻判据（任一命中）**：
1. 最近 30 分钟内失败 run 数 ≥ 3（重试风暴）
2. `consecutive_failures >= 2`（dispatcher 断路器预算耗尽）
3. 最新 run outcome ∈ {rate_limited, timed_out, gave_up, crashed, blocked, protocol_violation}
4. `status = 'blocked'`
5. 失败消息命中余额/额度关键词 → **额外附充值提示**

**余额识别要扫多个来源**（关键）：最近窗口内的 run summary/error **+ `task_events` 的 `worker_result` payload**。
只查前者会漏掉 402 —— 那正是本事故烧 4.5 小时的原因之一。

**关键词必须够具体**：实测 `task_runs.error` 里的 `rate-limited (quota wall)` 是**限流不是余额**，
裸 `quota` / `balance` 会把限流误判成余额告警 → 用 `insufficient balance` / `billing or credits exhausted` /
`http 402` / `error code: 402` 这类具体短语。

**指纹去重**：`state.alerted = {task_id: "status|fail_runs|cf|outcome|is_billing"}` ——
指纹不变不重报（避免每 5 分钟刷屏），**但状态恶化会重报**（不是只报一次）。

**告警报告分两类**（标题要显眼，不能被当成「完成汇报」）：
- 🔴 疑似余额/额度不足 → 「👉 检查该 provider 账户余额并充值」
- 🟠 其他受阻（超时/失败预算耗尽/卡死）→ 「👉 需人工判断」

**实测踩坑**：判据全部未命中时必须 `continue` 跳过 —— 漏掉这行会把「cf=0 且无 runs」的
汇总卡误报成受阻（首版实测误报过一次）。

### 受阻通道的两个漏报缺陷（2026-10-31 21:52 修完双通道后仍被发现）

**双通道上线 ≠ 修完。** 用户仍看到一条**假的**告警，且**真的**受阻卡没报出来。

**缺陷 1：告警不认识「这张卡已被别人接手」**
作废卡（两次 `timed_out`）的 comment 写明「由新卡 `t_b5b9e336` 取代」、新卡已 `done` ——
但巡检只看得懂 `status=blocked` + `cf=2`，**不知道它的活早被人干完了** → 一直挂在告警里。
→ **修法**：`_successor_card(con, task_id)` —— 扫最近 5 条 comment，命中「取代/接管/作废/接手」
且其中提到的某张 `t_*` 卡已 `done`/`archived` → 判为**已闭环**，从告警剔除。

**缺陷 2：受阻通道误用 notify 订阅过滤（我自己引入的）**
`WHERE EXISTS (SELECT 1 FROM kanban_notify_subs ...)` —— 实测 worker 建的卡**绝大多数 `subs=0`**
（全库仅 58 条订阅，几乎全是历史卡）→ 真正 blocked 的卡（worker 因 P0 停手等裁决）**完全不可见**。
→ **订阅是「完成汇报」的投递语义，受阻通道要发现的是「需要人处理」的卡** → 受阻通道去掉订阅要求，
完成通道保留。

### 验收（修完两个缺陷）

| 用例 | 期望 | 结果 |
|:---|:---|:---|
| 已作废但被接手的卡 | 不出现 | ✅ |
| 真 blocked 卡 | 出现且含 comment 指引 | ✅ |
| 健康 running 卡 | 不误报 | ✅ |
| 第二轮（指纹未变） | 静默 | ✅ |

### 元教训（本节最值钱的一条）

**上一轮报告「双通道已修复并实测通过」时，把「能发现受阻」当成了「能发现有意义的受阻」。**
两者不等价：前者只验「判据能命中」，后者要验「命中的都是真问题 + 不该命中的不命中」。

两个缺陷都是**第一轮验证设计本身有盲区**：
- 缺陷 1：6/6 验收里**没有一张「已作废但被接手」的卡**（样本缺失）
- 缺陷 2：6/6 验收里**用的卡恰好都有 notify 订阅**（样本偏差）—— 实测那张作废卡恰好有订阅所以看着正常，
  换一张 `subs=0` 的卡立刻暴露

**→ 验收集必须包含「不该命中的样本」，且样本要覆盖边缘形态（空/极值/异构数据）。**
✅ 附一条判据：**任何过滤条件都要问「它会不会把该报的挡掉」** —— notify 订阅、状态白名单、时间窗
都可能漏；**受阻类巡检应尽量少加前置过滤**。

### 验收
① 用真实历史数据验 402 能识别（不能只测构造样本）；
② 限流/普通 500/超时**不**被误判成余额；
③ cf=0 且无 run 的卡**不**被误报；
④ 第一轮出报告、第二轮（指纹未变）静默；
⑤ 手动 `cronjob action=run` 验真实投递（不是只跑脚本）。

### 与 worker 收尾纪律的关系（同一事故的第二面）

事故里 worker **实际把活干完了**（报告 45,240 B / 728 行完整落盘），但**迭代预算耗尽（150/150）
导致 attach/complete 没执行** → 看板显示 blocked、零附件。

**卡面必须写死的三条**（缺一条就可能白跑）：
- **分批落盘**：每个维度跑完立刻 append 落盘，不攒到最后一次性写（上次就是攒到最后被杀 → 零产物）
- **定期进度自检**：时间不够就立刻落盘 + attach + complete，**宁可交部分成果不要交零成果**
- **附件兜底**：先手写到 `~/.hermes/kanban/attachments/<task_id>/`，再 attach（attach 历史上多次停摆）

**主控的救回路径**（worker 已死但产物在磁盘时）：从该 profile 的 `state.db` 会话消息里找
worker 自述的报告路径 → `hermes kanban attach <id> <path>` → 代 `complete`，
并在 summary 里**标明「结论为 worker 自述，主控仅核对文件存在」**。

### 告警指纹里混入易变计数 → 持续性故障反复重报（2026-11-09 实测）

指纹写成 `status|近30min失败数|连续失败数|outcome|billing` 时，**配额墙这类持续故障**失败数一直涨 →
指纹一直变 → **每 15 分钟重报一次**（信号没新增，只是打扰）。

**修法**：指纹只留**刻画故障性质**的稳定字段（`status|outcome|billing`）——
性质不变不重报，性质变了仍重报。

⚠️ **这是去抖不是放宽**：卡仍被检出、仍告警一次；「哪张卡算受阻」的判据（`_stalled` / `_candidates`）**一行都不许动**。

## Common patterns

**A runbook already approved by the user, executed on the board.** When the user answers a runbook with "execute it via kanban", the runbook does not become the plan — it becomes the **source for the card bodies**. The conversion rules:

1. **One card per runbook step that has its own acceptance**, not one card per runbook. A step that is only a sub-part of the next step's verification belongs inside that card's body.
2. **Each body must be self-contained**: the worker cannot read the runbook, the runbook's baseline numbers, the file paths, or your shell. Copy the measured baselines (row counts, sha prefixes, the exact rc semantics) into the body verbatim. A body that says "按 runbook 做" produces a worker that guesses.
3. **Carry the runbook's hard constraints into the body as acceptance items**, not as prose: "only comment lines may change" belongs as the diff command whose output must be 0; "the status column is owned by the reconcile script" belongs as an explicit prohibition.
4. **Keep the two directions separate**: the runbook is the plan (for the user and for audit), the cards are the execution (for the workers). Put the card ids back into the runbook and the task file so the trail closes in both directions.
5. **Leave one card for independent verification** — gated on all the others — whose job is to re-run every acceptance itself, not to re-read the other cards' summaries. Its body must forbid it from repairing anything it finds, only to report.

**Multi-stage graphs need a live dispatcher — but NOT the standalone daemon.** ⚠️ **`hermes kanban daemon` is DEPRECATED** (measured 2026-11-03: it exits immediately with exit code 2 and prints "DEPRECATED — the dispatcher now runs inside the gateway"). The dispatcher runs **inside the gateway** by default (`kanban.dispatch_in_gateway: true`, `kanban.dispatch_interval_seconds: 15` on this box). So a parent→child chain needs **no extra process at all**: create the cards with `parents=[...]` and the gateway tick promotes children automatically. Measured: cardA done → cardC flipped `todo → running` on its own with no manual dispatch.

- `hermes kanban dispatch` is a **single pass** — it spawns workers for whatever is `ready` at that instant, then exits.
- Do NOT start a second dispatcher alongside the gateway: the standalone daemon and the gateway dispatcher **race for claims**.
- Verify the chain actually advances by watching the child's status move `todo → ready → running`, never by assuming the promotion happened.

**Deferred fan-out — a card that must not run until a future event.** When a verification is only meaningful *after* a scheduled job has run (a nightly pipeline, a 19:30 cron), do not create the card now — it would execute against the pre-event state and return a meaningless verdict — and do not leave it to memory either. Schedule a **one-shot job that creates the card after the event**: a small script under `~/.hermes/scripts/` that calls `hermes kanban create …`, made idempotent with a marker file (`~/.hermes/tasks/.done_<purpose>`, checked first and written only after a create that returned an id), registered with `--repeat 1` and `--deliver local`. Name the deferred step and its trigger inside the card body too, so the worker knows which run it is auditing. Then test the create command by hand (see the CLI pitfalls below) — an untested create line fails silently at the worst possible moment, exactly when the event it waited for has just happened.

**Fan-out + fan-in (research → synthesize):** N research-style cards with no parents, one synthesis card with all of them as parents.

**Parallel implementation + validation:** one implementer card makes the change while one explorer/researcher card verifies config, docs, or source mapping. A reviewer card can depend on both. Do not make the implementer own unrelated verification just because the user mentioned both in one sentence.

**Pipeline with gates:** `planner → implementer → reviewer`. Each stage's `parents=[previous_task]`. Reviewer blocks or completes; if reviewer blocks, the operator unblocks with feedback and respawns.

**Same-profile queue:** N tasks, all assigned to the same profile, no dependencies between them. They run **concurrently** — same-profile assignment is NOT mutual exclusion (measured: two cards on one profile were both `running` at the same time). Use it to route a specialist's work and share that profile's memory; never use it to serialize. Order comes from `parents=` alone.

**Human-in-the-loop:** Any task can `kanban_block()` to wait for input. Dispatcher respawns after `/unblock`. The comment thread carries the full context.

## 建卡前必须确认 assignee 是「可 spawn 的 worker」

**实测事故（2026-10-31）**：主控给 `worker-deepseek` 建执行卡，卡 `ready` 挂了 **38 分钟没人接**，
最后手动 `hermes kanban dispatch` 才看到：
```
Skipped (non-spawnable assignee — terminal lane, OK): t_aa2dbd69
```

**根因（2026-10-31 当时）**：`profiles/deepseek` 存在但它是 **terminal lane / 编排 profile**（带 cron、0 adapter connected），
**不是 kanban worker**。profile 目录存在 ≠ 可被 dispatch。

> **现状（2026-11-15）**：`profiles/deepseek` 已于 2026-11-09 **删除**（tombstone `~/.hermes/profiles/.deleted/deepseek`）。
> 结论仍有效：**profile 目录存在 ≠ 可被 dispatch** —— 现在多一条：目录根本不存在时同样不可用。
> 建卡前查可 spawn 的 assignee：`architect` / `qa-engineer` / `security-ops` / `solution-strategist` /
> `data-engineer` / `orchestrator`（`worker-auditor` 已删除，tombstone `.deleted/worker-auditor`，不可 spawn）。

**可 spawn 的 assignee 只有**：`architect` / `qa-engineer` / `security-ops` / `solution-strategist` /
`data-engineer` / `orchestrator`（历史 run 数：minimax 169 > glm 115 > kimi 94 > xiaomi 87 > qwen 44 >
orchestrator 39 > default 2 > deepseek 1）。

**建卡后 2 分钟必查**：
```bash
hermes kanban dispatch          # 看 Spawned / Skipped
```
- `Skipped (non-spawnable assignee)` → 立刻 `hermes kanban reassign <id> <真实 worker>`
- 同 checkout 不能并行改代码 → 选一个**当前没有 running 卡**的 worker
- 复用历史 run 数最多的 profile（故障率最低）

## 卡被 block 等裁决时：先裁，再开修复卡，别让修复卡空等

**实测（2026-10-31）**：复核席发现 P0 → `kanban_block(needs_input)` → 主控裁决 →
开新执行卡修复 → **必须把新卡 link 到那张 blocked 卡上**：
```bash
hermes kanban link <新执行卡> <被 block 的复核卡>
```
这样新卡完成才会 promote 复核卡去复跑；不 link 的话复核卡永远 blocked，
汇总卡永远等不到（汇总卡等的是全部 4 席）。

**在跑的卡上追加信息用 `kanban_comment`** —— comment 会进该 worker 的上下文，
比「主控自己改了卡面」更可靠（worker 已在跑，它读的是启动时的快照）。

## 卡被 block 多次 → 会被推到 triage：状态机与恢复路径

A card that blocks repeatedly trips the dispatcher's block-loop guard: after the second
block-for-the-same-reason it is routed to **`triage`** (not `blocked`), and a `block_loop_detected`
event records the reason, the recurrence count, and the limit. A review card that legitimately
finds the same class of defect twice in a row therefore lands in triage — and the chain behind it
freezes, because the parent's status is neither `done` nor `blocked`.

**Neither of the obvious commands works from triage:**
- `kanban_unblock` → refused (`not blocked or unknown`)
- `hermes kanban promote` → refused (`promote only applies to 'todo' or 'blocked'`)

**Recovery: move it back with the official function, without rewriting its body.**

```python
import sys
sys.path.insert(0, "<hermes-repo>")
from hermes_cli import kanban_db as K
from hermes_cli import kanban_db_connect as kbc

with kbc.connect_closing() as conn:
    K.specify_triage_task(conn, "<task_id>", author="main-agent")
```

`specify_triage_task` moves `triage → todo` in one transaction and lands in **`todo`, not `ready`**,
so parent gating still applies — the card will not start until its upstream repair cards are done,
which is exactly what you want after a review block. Passing only `task_id` (no `title`/`body`)
leaves the body untouched.

**Do not use the CLI `hermes kanban specify`** for this: it runs an auxiliary LLM to **rewrite the
title and body**, which silently replaces the carefully written spec the next worker will read.
Use the function directly when you only need the state move; use the CLI when you genuinely want the
body re-specced.

**Read the block-loop event before resuming** — it carries the recurrence count, so you know whether
this is the second attempt at the same class of defect. That number is the trigger for the
convergence rule below.

## 同一类缺陷反复出现 N 轮 → 停止枚举，改结构

When the same review card keeps finding the same *class* of defect across successive rounds
(threshold, then character-set, then container, then authorization boundary …), each round is a
new patch that closes one instance of an unbounded set. Measured: five rounds of "add one more
shape to the check" and the sixth round still found a leak — because the set of places a secret can
hide is not enumerable.

**Rule: the third round on the same class means the class is wrong, not the round.** Stop patching
instances and change the structure so the class cannot recur — e.g. drop the unbounded content from
the surface entirely, or reduce it to a bounded, structured subset (a status code, a category)
instead of free text.

**Operationalise it, so it does not depend on the orchestrator noticing:**
- Require each review seat to publish a **"known-uncovered shapes" list** alongside its new findings —
  the shapes it reasoned about but did not close. Without that list the board only ever shows the
  newest hole and the convergence boundary stays invisible.
- Require the seat to **classify** each new finding (threshold / character-set / container /
  scope / other) so the orchestrator can see whether it is the same class as the previous round.
- Put the class-level decision in the **user-facing report as an explicit option with its cost**,
  not in a card body. Changing what a user-visible surface contains is a product decision; the
  card should implement a decision already made, and the report should carry the alternatives
  (including the structural one) for the next round.

**Independent review's value is coverage breadth, not seat count.** A batch where three seats
report a defect and one reports a clean pass is not settled by majority: the clean pass is usually
the seat whose canary set happened to fall inside the covered region. When the votes disagree,
have the seat that reported the defect re-derive it independently — and re-derive the *clean* seat's
result too, checking whether its canary set was drawn from the implementation's capabilities rather
than from what the artifact can actually emit. Both directions need the same scepticism.

### 复核席的价值就在这里（实测 2026-10-31 裁决①）

4 席里 **minimax 独立测出 O-2/O-3、qwen 独立测出 Q1（裸 `password=` 残留）、
kimi 独立测出 2 类 canary 泄漏** —— **三席的发现全是主控自己复跑时漏掉的**。

→ **复核席不要看执行方的探针清单**，自己从「什么情况会触发」角度重新构造用例。

### ⚠️ 「假 PASS」的两种形态（实测 2026-10-31：四席中一席判放行，实际是漏检）

| 形态 | 机制 | 判别方法 |
|:---|:---|:---|
| **canary 参照实现而非厂商回显** | 复核席的 canary 集合从「redact 模块能脱敏什么」反推 → 全在已知能力边界内 → 全 PASS。实测 xiaomi 席 6 类 canary（`openai_sk/anthropic_sk/bearer_jwt/api_key_eq/hf_token/ghp_token`）全落在边界内，漏了「半截前缀」「URL query 不透明 token」「行中裸 `password=`」三类真实泄漏 | 问一句：**厂商实际会回显什么形态**，而不是「redactor 声称能处理什么形态」 |
| **抽样覆盖 ≠ 边界覆盖** | canary 数量多、探针做得实（20 脚本/384 行历史回归）→ 给人「测得全」的错觉 | 看 **canary 的形态分布**，不看数量与工作量 |

**主控自测也一样会踩**：自己的 canary 若从「我的实现能过什么」反推，天然有盲区。
→ **自测 canary 必须从「我怀疑哪里漏了」反推**。

### 独立复核的价值在「覆盖广度」，不在「席位数」

四席里三席说有 P0、一席说放行 → **少数派是对的**（主控逐条独立复现确认）。
**不要因为「三比一」倒向多数，也不要因为「一票否决」否定多数 —— 自己跑命令裁定。**

### 复核判据不能基于「我以为的代码事实」（同一类错误犯了两次）

**两次实测（2026-10-31 裁决①）**：

| # | 我写的判据 | 代码实际 | 后果 |
|:--|:---|:---|:---|
| 1 | runbook 说「改前从不切模型→改后会切」 | 改前 rc=3 **本来就切** | 行为基线描述全错，回滚判据失效 |
| 2 | A3 说「safe_worker 下 `get_provider_profile()` 返回 None → 归族静默失效 → 在 `except` 分支补日志」 | safe_worker 是 **`return None`（不抛异常）** | 补的 `except` **根本不会触发**，静默失效仍在 |

**根因相同**：我**凭记忆/推测**写了代码行为，**没先读源码确认**，也没让执行者复核这条前提。

**铁律**：
1. 任何「代码现在会怎样」的判据 → **先 `grep`/`sed` 读那一行**，把行号写进卡面
2. 卡面里写「某函数在某条件下返回 X」→ **执行者必须先验证这个前提**，不成立就 block 上报
3. **复核席的价值就在这里**：本次 4 席里 minimax 独立测出 O-2/O-3、qwen 独立测出 Q1（裸 `password=` 残留）、
   kimi 独立测出 2 类 canary 泄漏 —— **三席的发现都是主控自己复跑时漏掉的**。
   → 复核席**不要看执行方的探针清单**，自己从「什么情况会触发」角度重新构造用例。

## 派卡前先查：这块板会不会拒收你的卡（归档闸门）

**派卡前先查生产库的归档策略，否则收尾阶段才发现卡收不回来。** 有些板装了归档审核闸门：`tasks` 表带 `review_policy` 列（`required` / `optional` / `legacy`），默认 `required`；`required` 的完工卡归档时会被 `_archive_guard` 拒，除非卡上存在**真实的评审放行痕迹**。

**症状（只在收尾时出现）**：卡都 done 了，`kanban archive <id>` 返回拒绝并写入一条 `archive_rejected` 事件 + 评论；dispatcher 不会重试，卡就永远停在 done。

**派卡前一条命令查清当前板的策略**：

```bash
sqlite3 ~/.hermes/kanban.db "select review_policy, count(*) from tasks group by review_policy;"
sqlite3 ~/.hermes/kanban.db "select count(*) from sqlite_master where type='trigger';"
sqlite3 ~/.hermes/kanban.db "select count(*) from sqlite_master where type='table' and name='archive_force_grants';"
```

- `review_policy` 全是 `required` → **收尾要走评审放行路径**（见下）
- trigger 数 = 0 且 `archive_force_grants` 表不存在 → 闸门处于**半上线**状态：代码层已拦、DB 层未装 → 行为以代码为准，但别假定 trigger 会兜底

⚠️ **DB 查询查不出闸门是否真的在拦 —— 必须同时查代码层。** `review_policy` 是**加列**类补丁留下的持久列，**闸门执行代码**是另一份补丁；两者会**独立丢失**。实测 2026-11-09：`tasks` 表 500 行全 `review_policy='required'`（列在），但全仓 `grep -rn 'review_policy' --include='*.py'` **零命中**（`_archive_guard` / `archive_task_ex` / `archive_rejected` 也全为 0）→ **闸门是空壳，任何 done 卡都能被直接归档，无人拦**。这种"列在但代码没了"的静默降级**不会有任何报错**，只会表现为归档比预期容易。

```bash
# 代码层是否真的在拦（DB 查询之外必须补这一条）
cd <repo> && grep -rc '_archive_guard' hermes_cli/kanban_db.py
grep -rn 'review_policy' --include='*.py' . | head -3
```

判据：**代码层命中数 = 0 → 闸门当前是空壳**，归档不会拦（可以按无闸门流程收尾）；命中数 ≥ 1 → 闸门在拦，走下面的评审放行路径。

⚠️ **反过来也成立**：闸门可能在你不改任何看板代码的情况下**突然上线**（另一个恢复补丁把 `_archive_guard` 装回去了）。实测同日，主控 `hermes kanban archive <id>` 被拒：`condition A: task ... is completed (review_policy=required) and the completed event after its latest review_requested carries no review-approval trace`。**这说明闸门生效了，不是坏了** —— 看到这条拒绝不要当成 bug 排查，去走放行路径即可。

**放行路径**（实测可用）：让审批方把卡置为 `review` 状态后，用**空 summary** 完成 —— `complete_task` 在「上一状态是 review 且 summary/metadata 都为空」时会合成放行标记写入 completed 事件，`_archive_guard` 的条件 A 即可满足，归档放行。

⚠️ **非空 summary 不写放行标记** —— 评审方随手写一句「已复核通过」反而让闸门继续拒。

⚠️ **卡面必须要求 worker 走 `request_review`，不能让它直接 `complete`**（2026-11-03 实测）：`request_review` 只接受 `running`/`ready`，`reopen_review_task` 只接受 `review` → worker 一旦直接 `complete` 进了 `done`，**没有任何程序化退回 `review` 的路径**，正常放行链就此断掉，只能退回 `archive --force --reason`（闸门条件 C）。→ 在卡面「收尾纪律」里写死：「收尾时先 `kanban_comment` + `kanban_request_review`，由主控以空 summary 完成并归档」。闸门放行痕迹的源码事实：放行 = `completed` 事件 payload 含 `"Review approved without additional evidence."`（`_REVIEW_APPROVED_NOTE`，`kanban_db.py:2746`），且该事件必须**晚于** `review_requested` 事件（判定在 `kanban_db.py:3854-3869`）。

**「强制归档」是另一条路，但它会留下审计痕迹**：`archive --force --reason "<理由>"` 绕过闸门并写事件。用于「条件已满足但痕迹没写上」的情形，**别用它替代正常评审流程**——闸门存在的意义就是让放行可追溯。

**回顾性的评审路径不存在 —— 评审闸门只能事后绕过，不能事后补。** `request-review` 只接受 `running`/`ready` 的卡（对已 `done` 的卡报 `task is not in running/ready`），所以卡一旦直接 complete 掉，评审放行事件**永远补不上**，只剩 `--force --reason`。当独立复核确实由另一张卡做过时，这个 `--reason` 必须**指名那张复核卡的 id 与它的终裁结论**（例如「复核由 <card-id> 执行，终裁无 P0；强制归档仅因形式化 review_requested 事件未发出，非绕过审核」），而不是一句泛泛的「已复核通过」—— 审计痕迹的价值在于它指向真实证据。

**收尾顺序**：执行卡 done → 4 席复核卡 done → 汇总卡给出终裁 → **把终裁结论写进 comment 并把卡置 review** → 审批方以**空 summary** 完成 → 归档。派卡时就把这条链写进各卡的 body，否则 worker 会在 complete 后卡住等你指示。

### 批量归档纪律（2026-11-09 实测，24 张卡一次归档）

1. **归档前先备份附件「实体 + sha 清单」，不能只记 sha** —— 历史两次翻车：
   ① `SHA256SUMS` 被每批归档覆盖，最终只记录 1 个文件 ② worker 写 scratch + `complete` 返空 attachments →
   **workspace 被 GC，产物真丢**。做法：`~/.hermes/tasks/backups/kanban-archive-<date>/` 下放 `SHA256SUMS.txt` +
   `manifest.json` + 各卡附件实体副本；**归档后逐个核 sha**（实测 36/36 逐字不变、附件行 0 消失、附件数不变 24/24）。
2. **`hermes kanban archive` 的 `--reason` 是 `nargs='+'`** → 它会**贪婪吞掉后面的 task_ids**，
   实测报 `at least one task_id is required` 且**一张卡都没归档**。
   **task_ids 必须放前、`--reason` 放最后**：`archive --force t_a t_b t_c --reason "…"`。
3. **`assignee=human` 的卡不代归档** —— 那是用户自己的待办，代理不替用户宣布完成。**但这条有边界**：卡一旦已被用户本人裁决/完成（`result` 已回填、状态 `done`），剩下的是**归档收尾**而非「替用户宣布完成」——此时应把卡与用户裁决一并交用户确认，再按用户批准归档，不要让它长期停在 `done`（见下节）。

### 「done 未归档」是隐蔽的活跃污染源（2026-11-09 实测）

**症状**：用户说「某卡还在板上」，你查 `hermes kanban list` 发现它已是 `done`；但任何
`WHERE status != 'archived'` 的查询仍把它算作活跃项 → 「今天该干什么」类视图每天渲染它、
晨报每天推它、期限表每天报它逾期。**三处症状同一个根因**。

**实测处置顺序（每步都要贴真实输出）**：

1. **先分清三态**：`done`（已完成未归档）/ `archived` / 真活跃。`kanban_show <id>` 看
   `status` + `completed_at` + `result` 是否已回填 + 是否存在子卡/落地卡。
   ⚠️ **不要凭上一轮的印象判断卡片状态** —— 实测本次进场时记忆里它是「待用户决策的活跃卡」，
   实测却是 2026-11-08 就已 `done` 且 result 已回填。**状态以磁盘为准，记忆会过期**。
2. **归档**：先跑**不带 `--force` 的负例**（证明门禁会拒、且未发生部分写入），再跑
   `--force --reason`。理由必须指向真实证据（用户裁决日期 + 落地卡 id + 用户批准），
   不要写「已复核通过」这种泛泛的话。
3. **清期限**（最常被漏的一步）：归档**不等于**清理期限表。期限条目留在 `deadlines.json` 里，
   视图层就会永久显示一条已完结卡的逾期红线。用**该模块自己的写入口**（如
   `deadlines.py rm <id>`），不要手改 JSON；该文件若不在任何备份集合里，**先备份再删**。
4. **查下游消费者**：期限/卡片数据被谁消费（视图脚本、晨报脚本）——改完要**实跑下游**，
   确认逾期块真的消失、待办列表真的不含 done 卡。

**「done 卡被当待办」的修法**：查询层要把 `done` 与 `archived` 一起排除，只排除 `archived`
会让所有已完成卡混进待办区（实测 6 张非归档卡里 3 张是 done）。同时**孤儿期限要在渲染层过滤**
（按 task_id 查卡的实时状态，查不到卡则 fail-open 保留）。

### 解析 cron 表达式：先统计形态，再写判定（2026-11-09 实测）

**症状**：某个 cron 区块恒空（如「今天到期的定时任务」永远是 `[]`），而排期明明存在。
**根因**：判定写成 `dom.isdigit() and mon.isdigit()` —— 真实 cron 里 `dom`/`mon` 几乎总是 `*`
（`30 18 * * 1-5`），**95% 的常用表达式会被这条门禁误杀**。实测 41 个启用 job 里 39 个被跳过。

**修法 = 按标准 cron 语义实现**，不是加特例：

- 月份恒 **AND**；
- `dom` 与 `dow` **同时受限时取 OR**（Vixie 规则），只有一个受限时取它；
- `dow` 支持区间 `1-5`、列表 `1-3,5`、单值；**cron 的 `0`/`7` 是周日**，而 Python `weekday()` 的
  0 是周一 —— 必须显式映射，否则周日/周一会整体错位一天；
- `dom`/`mon` 受限但当天不匹配 → 不命中（如每月 1 号的 job 在 9 号不出现）。

**动手前先统计形态分布**（一次命令，胜过猜）：把所有启用 job 的 `(dom, mon)` 与 `dow` 形态
分类计数（实测 `('*','*')` 36 个、`('1','*')` 3 个、`('1','1')` 1 个；`dow` 为 `*` 16、`1-5` 20、
`0` 3、`6` 1），**再据此写判定并手算期望命中数**，最后用实现独立算一遍对照。

**验收必须含负例**：`dow='0'`（周日专属）在周一应 False、在周日应 True；`dow='1-5'` 在周六应 False。
只验「今天该出现的有出现」无法区分「判定写对」与「永远返回全部」。
⚠️ **测试失败时先怀疑测试自己**：实测一次 FAIL 是用例把 2026-11-10 当成周六（实为周二），
用 `date` 独立复核后确认**代码对、测试错** —— 改测试，不改代码。

### 报告里的事实断言要独立复核，别照着改（2026-11-09 实测）

方案/报告里「已实测」的根因**可能是错的**，照着改会白改并掩盖真因。
实测：报告称「WAL 导致归项目查询 100% 失效」并列为最高优先级 P0 —— 复现**不成立**
（副本带 `-wal`、甚至删掉 `-shm`，`mode=ro` 都能正常读出 5 行；生产库旁无 `-wal`，
live 输出也正确显示项目名）。当时 `▸ None` 的真因是**那几张卡 `project_id` 本身就是 NULL**
—— 数据没归项目，不是 DB 打不开。

**复核动作（在动手改之前）**：对每条「根因/事实断言」跑一次**只读探针**，确认它**在当前生产态下仍复现**。
**探针只读生产、用副本做写操作**；跑完确认生产文件 mtime 未变、无残留 `-wal`/`-shm`。
被推翻的断言写进交付物的「已纠正」段并说明为什么错（它本来就在那里，不修正就是埋雷）。

## Pitfalls

**Inventing profile names that don't exist.** The dispatcher silently fails to spawn unknown assignees — the card just sits in `ready` forever. Always assign to a profile from your Step 0 discovery; ask the user if you're unsure.

**Helping set up the fleet.** When no existing profile fits, you can help the user
create one. See `references/multi-agent-fleet-setup.md` for the full setup workflow:
create profiles, configure per-profile models/providers, write role-defining SOUL.md,
initialize the kanban board, and wire the dispatcher. The reference covers the three-profile
pattern (orchestrator + N workers on different models) and every pitfall encountered.

**Bundling independent lanes into one card.** If the user asks for two independent outcomes, create two cards. Example: "fix blockers and check model variants" is not one fixer task; create a fixer/engineer card for the fixes and an explorer/researcher card for the variant check, then optionally gate review on both.

**Over-linking because of wording.** "Finally check X" may still be parallel with implementation if X is static config, docs, or source discovery. Link it after implementation only when the check depends on the implementation result.

**Forgetting dependency links.** If the task graph says `research -> implement -> review`, do not create all tasks as independent ready cards. Use parent links so implement/review cannot run before their inputs exist.

**A parent that never reaches `done` strands every child — failure, `blocked`, and abandonment alike.** A child with `parents=[...]` auto-promotes from `todo` to `ready` only when **every** parent reaches `done`. If a parent worker fails (status=failed, not done), the child stays in `todo` permanently — the dispatcher never promotes it. Recovery: `kanban_reclaim <failed_task_id>` to retry, or `kanban_reassign <failed_task_id> <new-profile> --reclaim`. For critical paths, design a timeout watchdog: create a fallback card that monitors parent run time and handles the timeout.

**A parent sitting in `blocked(needs_input)` is the same deadlock with a human in the loop — and you usually have to close it yourself.** When a card blocks awaiting a ruling from the user, every child gated on it is frozen no matter how the user answers, because the ruling arrives as a comment while the parent's *status* stays `blocked`. After the ruling, decide the parent's fate explicitly before (or in the same breath as) creating its children:

- **Ruling adopted → the parent's own deliverable was the reconnaissance/analysis.** Then the work is done; the card must not re-execute it. `kanban_comment` a close-out instruction ("侦察已采纳，交付物齐备；**不要动数据**；核对验收项后 `kanban_complete`") and `kanban_unblock` — otherwise the chain never moves. Say "do not touch X" in those words when the parent's body forbade the mutation the ruling just authorised, so the resumed worker does not "helpfully" perform it.
- **Ruling changes the work → follow the body-revision rule above, then unblock.**
- **Silently spawning the child anyway is the failure mode**: it sits in `todo` forever and looks identical to "waiting for a slot". Before creating a child, list its parents' current statuses and confirm a path exists from each one to `done`.

**CLI `create` takes the title POSITIONALLY — `--title` is not a flag.** `hermes kanban create "my title" --as → 详见 `references/cli-and-body-mechanics.md`

**CLI `--parent` (repeatable), not `--parents`.** The Python/tool API uses `parents=[id1, id2]` in `kanban_cre → 详见 `references/cli-and-body-mechanics.md`

**CLI `create` returns the card id in two different shapes — parse both.** With `--json` the output is `{"id": → 详见 `references/cli-and-body-mechanics.md`

**Pass card bodies through a Python script + `subprocess` list args, never a shell string.** Non-ASCII (Chines → 详见 `references/cli-and-body-mechanics.md`

**`create` without `--json` prints PLAIN TEXT, not JSON.** Measured output: `Created t_3fd50b8d  (ready, assig → 详见 `references/cli-and-body-mechanics.md`

**Card bodies containing shell/Python snippets must not be built with f-strings.** A body embedding `awk '{pri → 详见 `references/cli-and-body-mechanics.md`

**A card body must name the fields the worker is NOT allowed to hand-edit, and who owns them.** Example that needs stating explicitly: a ledger row whose `状态` column is owned by a reconcile script → the worker edits `问题描述 / 验证命令 / 下一步动作` only, and if the prerequisite is not ready yet it must **report the unmet precondition rather than write the status by hand**. Without that line, a worker that cannot get the criterion green will make the row green by hand — which is exactly the "make the gate pass" failure the criterion discipline exists to prevent.

**Start the dispatcher as a tracked background process, not a shell background wrapper.** For a multi-stage ca → 详见 `references/cli-and-body-mechanics.md`

**Card bodies are executed verbatim by a worker that cannot see your shell — run every embedded command locall → 详见 `references/cli-and-body-mechanics.md`

**Cards whose work reaches outside the machine (sending group/chat messages, posting to a service) need a two-stage gate in the body.** Stage 1 = read-only diagnosis producing a runbook, then `kanban_comment` + `kanban_block(needs_input)`; stage 2 runs only after explicit human release. Without it a dispatched worker will "just test it" and pollute a live chat/group.

**Never create a card with a placeholder body and edit it afterwards.** A card is dispatched the moment it exi → 详见 `references/cli-and-body-mechanics.md`

**Card bodies are executed verbatim by a worker that cannot see your shell — run every embedded command locall → 详见 `references/cli-and-body-mechanics.md`

**Verify each card's claims yourself as it lands — do not bank all of it into the final verification card.** A completion report is a belief, not evidence: "backup created, md5 X, rc=0" describes what the worker intended, and the worker cannot see what it broke. After every `done`, re-run the cheap assertions in one batch — the file hash against the hash it claimed, the row/record count, the exact `rc` of the acceptance command, and the output of the consumer's own parser. Shape damage and stale-file claims surface here and nowhere else, and you catch them before the next card builds on top. The dedicated verification card is a second pass over the batch, not a substitute for the per-card spot check.

**Two cards that write the same file must be serialized — parent-link them AND assign the same profile.** A worker does read-modify-write over the whole file, so when two run in parallel the slower one silently erases the faster one's edit and **both report success**. The parent link is the **only** thing that orders execution — same-profile assignment adds no guarantee, because the dispatcher does not serialize per profile (measured: two cards on one profile ran concurrently). Assign same-profile only when it does not matter which runs first. Then put "both edits are present, neither overwrote the other" in the verification card's checklist — worker completion reports cannot detect a lost update. (A shared-file dependency is a real dependency even when neither card needs the other's *findings*; the resource they contend for is the file.)

**A scratch workspace isolates the cwd, not the files the body names.** `scratch` gives each worker its own directory and nothing more: if the card body says "edit `/abs/path/prod/file`", every card writes that one path, and two parallel cards silently overwrite each other no matter how their workspaces differ. Isolating the *target* requires the target itself to be per-card (a `worktree` workspace, or a per-card copy of the file) — a distinct cwd is not isolation. So when the targets live in one checkout, serialize the writers and fan out the reviewers instead.

**判据：改的文件在同一 checkout 里 → 执行层单卡，复核层多席。** 先确认 checkout 是否真的只有一个（`git worktree list` 只列出一处 → 多个执行席会互相覆盖）；scratch 目录是空的独立目录，不隔离源码。

**执行席与复核席的分工**：改 N 个共享文件的改动是**一个带一套判据的变更**，不是 N 个并行编辑 —— 执行席必须单卡持有全部判据，复核席才是并行的。判据分歧是**复核席数量**的问题，不是执行席数量的问题。

**卡面写死「不动其它已改文件」**：生产 checkout 上常有其它未提交补丁（本机就有 8 个已改文件）。执行卡的 body 必须列出「只许改这几个文件」+「绝对不动其余已改文件」，并要求收工时用 `git status --porcelain` / `git diff --numstat` 输出证明改动面没越界。还要写死**禁止一切 git 状态操作**（`commit` / `push` / `checkout` / `stash` / `restore`）—— 本地未提交补丁会被 `checkout`/`stash` 毁掉，而 worker 极易顺手执行「改完提交一下」。

**需要进程重启/对外发消息的步骤不要交给 worker 卡。** 本机护栏会拦掉从网关进程内发起的服务重启，worker 只会卡在那里或报一个让人误解的错。把这类步骤留给主控，或在卡里明确写成「本卡不负责，产物为『待用户执行 <命令>』」。

**A card that edits one row of a shared machine-readable file needs a fence, and its repair gets its own card.** Serializing writers prevents lost updates, not shape damage: a worker can leave the file's grammar broken (doubled row prefix, shifted columns) while reporting every acceptance item as passed, because that damage is invisible to the eye and to a `diff`. When the file is already known-damaged, the next card on it must carry (a) "do not touch row/section X — it is damaged and owned by a separate card", (b) a post-edit self-check (leading prefix, column count vs the header, and a malformed-row counter that must not increase), and (c) the backup the earlier card skipped. Route the repair to a NEW card whose acceptance requires proving the row is visible to the **consumer's own parser** — the recipe lives in `kanban-worker`.

**Steer a running card with `kanban_comment`; do not `reclaim` it just to apply a constraint.** A worker partway through a read-modify-write can leave a half-written file behind, and a comment lands in its context on the next turn anyway. Reserve `reclaim`/`reassign` for workers that are wedged, crash-looping, or executing a plan you have already abandoned — not for one you merely want to fence in.

**Revision after a block: re-edit the BODY, then unblock — a comment is not enough.** When a worker blocks because a spec *you* wrote into the body turned out false, the next worker reads that body as authoritative and will re-run the refuted instruction. Rewrite the body, not just the thread: `hermes kanban edit <id> --body "$(cat <file>)"`, put the revision reason at the **top** of the new body ("原映射已被实测否决，按本正文执行"), then `kanban_comment` — state plainly that the block was correct and what the ruling is, since the worker stopped exactly as instructed — then `kanban_unblock`. **Read the body back out of `~/.hermes/kanban.db` and assert the revision marker is present and the refuted phrasing is gone** — the body write is a whole-field overwrite that reports success for any string it stored, and a body still carrying the old instruction is worse than having written no comment at all. If the body is long, build the new one in a file and pass `--body "$(cat <file>)"`; verify by character count and by grepping for the marker. Keep the **same** card when the worker's reconnaissance is still valid: a replacement card starts blind and throws away findings the blocked card already contains. Cite the worker's own evidence in the comment so the next reader can see which claims survived and which were retracted.

**A ruling that changes what "correct" means invalidates the VERIFICATION card's body too — rewrite it before the check runs.** Verification bodies state acceptance criteria as absolutes ("must prove zero deletion", "must prove field X is unchanged", "must reject stale input"). When a later decision legalises the thing the body forbids, the check fails a *correctly executed* card, and the failure reads as a real defect. Re-derive each criterion against the new ruling and edit the verification body the same way (`hermes kanban edit --body`), putting the superseded criterion at the top marked void and stating what replaced it: the boundary moved from "nothing was deleted" to "exactly the approved set was deleted, nothing else moved, and it can be restored". This applies to any premise you supplied that a later block or ruling refuted — implementation cards, verification cards, and the reference documents they cite. Cheapest detector: before a verification card promotes, re-read its body for every "must not / must equal" and ask whether the last ruling redefined any of them.

**After a block refutes a premise you supplied, audit the board for cards sharing it — then freeze only those.** Do not freeze the batch reflexively; most in-flight cards are orthogonal (different files, different subsystem). Check each card's declared file/table/assumption scope against the refuted premise, keep the unaffected ones running, and say in your report which ones you checked and cleared.

**Split a high-blast-radius change by verification depth, not by file.** Give the first card the implementation plus the unit/counterexample tests that run entirely on a copy with no external actor, and defer the end-to-end — the part needing a human action (restarting a daemon from outside the process, sending a message, approving a deploy) — to a later card created after the first passes. Name the deferred step in the body and where its result will come from, otherwise the worker either attempts the impossible step or reports the untested one as working. When the change needs a restart you cannot perform from inside the process, the deliverable is "待用户执行 `<command>`", not an attempted restart.

**A card's acceptance criterion must be executable by copy-paste — run the card's own commands yourself before → 详见 `references/verification-and-acceptance.md`

**Write the stop conditions into every card body.** A card without them comes back with invented scope or a silent wrong assumption. Name the concrete triggers that must end in `kanban_comment` + `kanban_block(needs_input)` instead of improvisation: a precondition stated in the card turns out false, the target file is already damaged by another card, the fix would have to widen past the card's declared file/table scope, production data would have to be mutated, or an equivalence the fix depends on fails its own overlap-window test. State the inverses too ("do not touch row X — it is another card's", "do not fill in a key you cannot derive") — a competent worker resolves ambiguity by guessing unless told not to.

**Every card's acceptance needs a counterexample, not just happy-path evidence.** "It works" is satisfiable by → 详见 `references/verification-and-acceptance.md`

**Irreversible data mutation gets a reconnaissance-only card first.** For any card that would `DELETE`/`UPDATE → 详见 `references/verification-and-acceptance.md`

**Derive an acceptance count from the implementation's own selector, never from a related aggregate.** A row/record count written into a card as a pass criterion is a prediction; if it came from a different population than the code path actually writes, the card's own acceptance item fails a correct run — and that failure reads as a defect in the work. Read the selector in the target code (its `WHERE`, its filter, its limit) and count with *that* predicate, or state the number as a range together with its basis. Measured: a card demanded "≈all watchlist rows" while the script under test selected only one group of them, so a correct run reported a third fewer.

**Prefer a directional criterion to an exact expected total.** "≥1 non-empty row", "no non-trading-day rows remain", "the value moves in the expected direction" survive a re-scoped baseline; an exact total is the acceptance item most likely to be wrong in the card and the one a worker cannot satisfy honestly. Where an exact count is genuinely required, require the worker to re-derive it first and to stop if it differs — the reconnaissance rule above applies to counts you assert as pass criteria.

**Reassignment vs. new task.** If a reviewer blocks with "needs changes," create a NEW task linked from the reviewer's task — don't re-run the same task with a stern look. The new task is assigned to the original implementer profile.

**A worker that self-routes — creates a card and assigns it to another profile — has made a routing decision you own.** Card bodies instruct workers to `kanban_comment` + `kanban_block` and wait for a ruling; a worker that instead files a follow-up card has put work into the graph you did not plan, and the dispatcher will spawn that profile for it. The finding inside is frequently genuine, so do not reflexively kill it: read it, then decide explicitly and tell the user which — let it finish (its analysis is an input you would otherwise re-buy, produced with the case's context already loaded) or `reclaim` it and re-issue under your own decomposition. Either way, restate the report-don't-route rule in the remaining cards' bodies, because one worker doing it predicts others will.

**A self-created card that touches production files is not a routing decision — it is an unapproved production change, and it must be stopped by process, not by state.** The board never announces this: query `created_by` (`~/.hermes/kanban.db`, table `tasks`) for cards you did not create and read them *before* their workers reach a write step. When one is already editing production, `block` alone is insufficient — it flips the card's state while the spawned worker keeps running, so **block it AND kill its worker pid** (`tasks.worker_pid`), then preserve what it produced, restore production from a verified pristine copy, and archive the card. Mechanics (block-then-kill, pristine-copy recovery, stalled-handoff takeover) live in the `kanban-worker` skill's operator-side reference file. Then fix the process, not just the card: analysis conclusions are not approval, and the standing rule has to exist in every profile's copy of `kanban-worker` — editing the source copy alone leaves it invisible to the very workers it governs (see `kanban-worker-fleet`).

**Argument order for links.** `kanban_link(parent_id=..., child_id=...)` — parent first. Mixing them up demote → 详见 `references/verification-and-acceptance.md`

**Don't pre-create the whole graph if the shape depends on intermediate findings.** If T3's structure depends on what T1 and T2 find, let T3 exist as a "synthesize findings" task whose own first step is to read parent handoffs and plan the rest. Orchestrators can spawn orchestrators.

**Tenant inheritance.** If `HERMES_TENANT` is set in your env, pass `tenant=os.environ.get("HERMES_TENANT")` o → 详见 `references/verification-and-acceptance.md`

## Goal-mode cards (persistent workers)

By default a dispatched worker gets **one shot** at its card: it does its work, calls `kanban_complete`/`kanban_block`, and exits. For open-ended cards where one turn rarely finishes the job, pass `goal_mode=True` to wrap that worker in a Ralph-style goal loop — the same engine behind the `/goal` slash command:

```python
kanban_create(
    title="Translate the full docs site to French",
    body="Acceptance: every page translated, no English left, links intact.",
    assignee="<translator-profile>",
    goal_mode=True,        # judge re-checks the card after each turn
    goal_max_turns=15,     # optional budget (default 20)
)["task_id"]
```

How it behaves:
- After each worker turn, an auxiliary judge evaluates the worker's response against the card's **title + body** (treated as the acceptance criteria).
- Not done + budget remains → the worker keeps going **in the same session** (full context retained — not a fresh respawn).
- Worker calls `kanban_complete`/`kanban_block` itself → loop stops, normal lifecycle.
- Budget exhausted without completion → the card is **blocked** for human review (sticky), never a silent exit.

When to use it: long, multi-step, or "keep going until X is true" cards. When NOT to: cheap one-shot cards (translation of a single string, a quick lookup) — the judge overhead isn't worth it, and the dispatcher's existing retry/circuit-breaker already handles transient worker failures.

Write the body as **explicit acceptance criteria** — the judge is only as good as the goal text. "Translate the README" is weaker than "Translate every section of the README to French; no English sentences remain."

## Recovering stuck workers

**First decide whether it is stuck at all — `running` on the board says nothing.** A card whose worker is mid-LLM-call and one whose worker is spinning on a broken handoff look identical in the dashboard, and a healthy long verification legitimately sits `running` for 30+ minutes. Sample four cheap signals before touching anything:

| signal | command | reads as |
|---|---|---|
| log freshness | `stat -f %Sm ~/.hermes/kanban/logs/<id>.log` | written in the last few minutes ⇒ **it is working — do not intervene** |
| CPU | `ps -o %cpu=,etime= -p <worker_pid>` | ≈0% **together with** a stale log ⇒ spinning or wedged |
| output truncation | `grep -c "finish_reason=.length" <log>` | repeated ⇒ it is overflowing its output cap, not making progress |
| handoff landed | `ls ~/.hermes/kanban/attachments/<id>/` | empty while the report already exists in the workspace ⇒ stuck *after* the work was done |

A fresh log is a **veto**: never `reclaim` or kill a card whose log moved in the last few minutes.

**Before the words "stuck", "silent", "zombie", or "timed out" enter your reasoning, run `date`.** Every board timestamp and log mtime is only comparable against the *current* wall clock — and the current wall clock is not inferable from the conversation (how long the session has been open, whether it looks like midnight). Measured 2026-11-09: a worker that had started 90 seconds earlier was read as "3 hours silent, process gone, zombie", and the takeover (kill + complete) was about to run against a healthy run. `ps -p <pid> -o lstart,etime` showed `ELAPSED 00:34`, and `date` showed the same minute the worker had spawned. Establish both numbers before judging anything:

```
date '+%Y-%m-%d %H:%M:%S'
ps -p <worker_pid> -o pid,lstart,etime,stat,%cpu
```

A run that started minutes ago is not a stalled run, however long ago *you* last looked.

**Never read a command's exit code through a pipe.** `bash gate.sh 2>&1 | head -2` reports **`head`'s** status, not the gate's — measured 2026-11-09, a wiki budget gate that actually returned **1** (warning band) was reported as **0** because the check ran behind `| head`. The same mistake is easy to make with `| tail` and `| grep -c`. Capture the code directly, or use `PIPESTATUS`:

```
bash gate.sh >/dev/null 2>&1; echo "rc=$?"     # direct
bash gate.sh 2>&1 | head -2; echo "rc=${PIPESTATUS[0]}"   # piped
```

An exit code is evidence. Reading it off the wrong process turns a red gate green. The takeover sequence for the stuck-after-work case (kill → attach its artifacts via the CLI → complete with a summary marking the verdict as worker self-report) is in `kanban-worker` under 「干完活却卡在收尾」.

**A report on disk is not an attachment — `task_attachments` must have a row.** Two distinct failures land in the same place, and both end with the board reading "no attachments" while the bytes are sitting right there:

- The worker hands its report over as `kanban_complete(artifacts=[...])` and **assumes the platform registered it**. It does not — `complete` returns `attachments: []` and nothing lands in `task_attachments`. The worker then writes the file straight into `~/.hermes/kanban/attachments/<id>/` and declares victory.
- The main controller attaches on the worker's behalf but only checks that the file *exists*, never that a row was created.

Measured 2026-11-09: a 26,492-byte synthesis report sat in the attachments directory with a matching SHA while `task_attachments` held **0 rows** — the card showed no deliverable and a later reader would reasonably conclude the work was lost (it had to be recovered from the profile's `state.db` tool-output log).

Close every card with the same assertion the archive gate uses:

```
sqlite3 ~/.hermes/kanban.db "SELECT id,filename,size FROM task_attachments WHERE task_id='<id>'"
```

An empty result means the deliverable is not delivered, however good it looks on disk. `hermes kanban attach <id> <path>` is the supported way to register it (it works on archived cards too).

**⚠️ The owner IS the main session — a busy main session makes every newly dispatched worker die in seconds (2026-11-09, measured 9 times).** The dispatcher hands a worker its claim via the `kanban.run` RPC, and the **owner** side of that RPC is served by the main agent session. While the main session is mid-turn (generating a reply *or* running a command), the admission sits in the owner's queue unhandled; the worker's receipt then comes back `unknown` and it exits with `Kanban execution unknown; retained by owner` — typically 4–16 s after spawn.

This is **not** a 402, not a balance problem, and not a vendor problem: reassigning to a different vendor profile changes nothing. The tell is a clean split in the timeline — cards dispatched while the main session was *idle* all completed; every card dispatched while it was *busy* crashed:

```
21:39–22:13  main session idle  →  5 cards completed
22:35–22:52  main session busy  →  9 dispatches, 9 crashes
```

Corroborating evidence in the owner's own `state.db`: `session_admissions` rows stuck at `status='queued'` whose `target_session_id` is the owner session, plus `session_turn_leases` showing the owner holding a turn.

**Rule**: after dispatching, **stop producing turns** — no status polling, no "just one quick check", no long tool batches. Polling *is* what keeps the worker dead. If the main session cannot go quiet, an independent reviewer card cannot run at all: do that work yourself and label the result ⚠️ *not independently reviewed* rather than dispatching a card that will die. Restarting the gateway does **not** fix this — the busy main session outlives the restart.

**Count skill copies by finding them, not by remembering.** `llm-wiki` has exactly **3** live copies (main + `profiles/orchestrator` + `profiles/qa-engineer`); the `skills/.archive/` ones are retired, `hermes-agent/optional-skills/` is an upstream package (hand edits get wiped by `skills repair-official --restore`), and a private backup mirror is synced by a weekly cron. The "7 copies" rule belongs to `kanban-orchestrator`, which really does have 7 — run `find` per skill before syncing, and never apply one skill's copy count to another.

**A worker that ends its turn without calling `complete` leaves the card in `scheduled` — and neither `complete` nor `promote` can move it.** Read the run rows before diagnosing anything else:

```
sqlite3 ~/.hermes/kanban.db "SELECT id,status,outcome,datetime(ended_at,'unixepoch','localtime')
  FROM task_runs WHERE task_id='<id>' ORDER BY id DESC LIMIT 3"
```

`outcome=scheduled` means the run already **ended** — the card is queued for another dispatch, not still working, however the dashboard reads. In that state:

- `hermes kanban complete <id>` refuses `unknown id or terminal state` (**`--force` does not help** — force overrides the live-claim guard, not the state machine).
- `hermes kanban promote <id>` refuses `promote only applies to 'todo' or 'blocked'`.
- **`hermes kanban archive <id>` is the way out**, and it is the right one: left alone the dispatcher re-dispatches and the worker re-runs the entire job for nothing (a 30-minute verification re-run is a real cost).

Nothing is lost by archiving: the worker's own `task_runs.summary` for that run is already stored (read it first and confirm the verdict actually landed), and `hermes kanban attach <id> <path>` still works on an **archived** card, so a deliverable that exists only on disk can still be attached. Before killing a lingering worker process after this, check its `STAT` — a `Z` means it already exited and only the parent has not reaped it, so signals change nothing. Confirm the final state with `SELECT status FROM tasks WHERE id='<id>'` → `archived`, and record the recovery reason in the task archive so a later reader does not mistake an archived card for a discarded one.


When a worker profile keeps crashing, hallucinating, or getting blocked by its own mistakes (usually: wrong model, missing skill, broken credential), the kanban dashboard flags the task with a ⚠ badge and opens a **Recovery** section in the drawer. Three primary actions:

1. **Reclaim** (or `hermes kanban reclaim <task_id>`) — abort the running worker immediately and reset the task to `ready`. The existing claim TTL is ~15 min; this is the fast path out.
2. **Reassign** (or `hermes kanban reassign <task_id> <new-profile> --reclaim`) — switch the task to a different profile (one that exists on this setup) and let the dispatcher pick it up with a fresh worker.
3. **Change profile model** — the dashboard prints a copy-paste hint for `hermes -p <profile> model` since profile config lives on disk; edit it in a terminal, then Reclaim to retry with the new model.

Hallucination warnings appear on tasks where a worker's `kanban_complete(created_cards=[...])` claim included card ids that don't exist or weren't created by the worker's profile (the gate blocks the completion), or where the free-form summary references `t_<hex>` ids that don't resolve (advisory prose scan, non-blocking). Both produce audit events that persist even after recovery actions — the trail stays for debugging.
