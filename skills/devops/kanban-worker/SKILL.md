---
name: kanban-worker
description: Pitfalls, examples, and edge cases for Hermes Kanban workers. The lifecycle itself is auto-injected into every worker's system prompt as KANBAN_GUIDANCE (from agent/prompt_builder.py); this skill is what you load when you want deeper detail on specific scenarios.
version: 2.1.0
license: MIT
platforms: [linux, macos, windows]
environments: [kanban]
metadata:
  hermes:
    tags: [kanban, multi-agent, collaboration, workflow, pitfalls]
    related_skills: [kanban-orchestrator]
---

# Kanban Worker — Pitfalls and Examples

> You're seeing this skill because the Hermes Kanban dispatcher spawned you as a worker with `--skills kanban-worker` — it's loaded automatically for every dispatched worker. The **lifecycle** (6 steps: orient → work → heartbeat → block/complete) also lives in the `KANBAN_GUIDANCE` block that's auto-injected into your system prompt. This skill is the deeper detail: good handoff shapes, retry diagnostics, edge cases.

## Workspace handling

Your workspace kind determines how you should behave inside `$HERMES_KANBAN_WORKSPACE`:

| Kind | What it is | How to work |
|---|---|---|
| `scratch` | Fresh tmp dir, yours alone | Read/write freely; it gets GC'd when the task is archived. |
| `dir:<path>` | Shared persistent directory | Other runs will read what you write. Treat it like long-lived state. Path is guaranteed absolute (the kernel rejects relative paths). |
| `worktree` | Git worktree at the resolved path | If `.git` doesn't exist, run `git worktree add <path> ${HERMES_KANBAN_BRANCH:-wt/$HERMES_KANBAN_TASK}` from the main repo first, then cd and work normally. Commit work here. |

## Tenant isolation

If `$HERMES_TENANT` is set, the task belongs to a tenant namespace. When reading or writing persistent memory, prefix memory entries with the tenant so context doesn't leak across tenants:

- Good: `business-a: Acme is our biggest customer`
- Bad (leaks): `Acme is our biggest customer`

## Good summary + metadata shapes

The `kanban_complete(summary=..., metadata=...)` handoff is how downstream workers read what you did. Patterns that work:

**Coding task:**
```python
kanban_complete(
    summary="shipped rate limiter — token bucket, keys on user_id with IP fallback, 14 tests pass",
    metadata={
        "changed_files": ["rate_limiter.py", "tests/test_rate_limiter.py"],
        "tests_run": 14,
        "tests_passed": 14,
        "decisions": ["user_id primary, IP fallback for unauthenticated requests"],
    },
)
```

**Coding task that needs human review (review-required):**

For most code-changing tasks, the work isn't truly *done* until a human reviewer has eyes on it. Block instead of complete, with `reason` prefixed `review-required: ` so the dashboard surfaces the row as needing review. Drop the structured metadata (changed files, test counts, diff/PR url) into a comment first, since `kanban_block` only carries the human-readable reason — comments are the durable annotation channel. Reviewer either approves and runs `hermes kanban unblock <id>` (which re-spawns you with the comment thread for any follow-ups) or asks for changes via another comment.

```python
import json

kanban_comment(
    body="review-required handoff:\n" + json.dumps({
        "changed_files": ["rate_limiter.py", "tests/test_rate_limiter.py"],
        "tests_run": 14,
        "tests_passed": 14,
        "diff_path": "/path/to/worktree",  # or PR url if pushed
        "decisions": ["user_id primary, IP fallback for unauthenticated requests"],
    }, indent=2),
)
kanban_block(
    reason="review-required: rate limiter shipped, 14/14 tests pass — needs eyes on the user_id/IP fallback choice before merging",
)
```

Use `kanban_complete` only when the task is genuinely terminal — e.g. a one-line typo fix, a docs change with no functional consequences, or a research task where the artifact IS the writeup itself.

**Research task:**
```python
kanban_complete(
    summary="3 competing libraries reviewed; vLLM wins on throughput, SGLang on latency, Tensorrt-LLM on memory efficiency",
    metadata={
        "sources_read": 12,
        "recommendation": "vLLM",
        "benchmarks": {"vllm": 1.0, "sglang": 0.87, "trtllm": 0.72},
    },
)
```

**Review task:**
```python
kanban_complete(
    summary="reviewed PR #123; 2 blocking issues found (SQL injection in /search, missing CSRF on /settings)",
    metadata={
        "pr_number": 123,
        "findings": [
            {"severity": "critical", "file": "api/search.py", "line": 42, "issue": "raw SQL concat"},
            {"severity": "high", "file": "api/settings.py", "issue": "missing CSRF middleware"},
        ],
        "approved": False,
    },
)
```

Shape `metadata` so downstream parsers (reviewers, aggregators, schedulers) can use it without re-reading your prose.

## Shipping deliverables (`artifacts=[...]`)

If your task produced files a human actually wants — a chart, a PDF, a spreadsheet, a generated image, an archive — pass their **absolute paths** to `kanban_complete(artifacts=[...])`. The gateway notifier uploads each one as a native attachment to whoever subscribed to the task, so the deliverable lands in their chat alongside the completion message instead of being a path they have to go fetch.

```python
kanban_complete(
    summary="Q3 revenue analysis: 14% QoQ growth, EMEA the laggard. Chart + full PDF attached.",
    artifacts=["/tmp/q3-revenue.png", "/tmp/q3-report.pdf"],
    metadata={"rows_analyzed": 48000, "growth_qoq": 0.14},
)
```

Images and video embed inline; PDFs, docx, csv/xlsx/json/yaml, pptx, zip/tar/gz, audio, and html upload as files. Rules:

- **Absolute paths only**, and the file must still exist when you complete — don't point at a scratch file you already deleted.
- **Only real deliverables.** Skip intermediate logs, scratch files, and inputs the human already has.
- `artifacts` is the **top-level** parameter the notifier reads. Do not bury deliverable paths in `metadata` (e.g. `metadata.codex_lane.artifacts`) and expect them to upload — the notifier only scans the top-level `artifacts` list, with a best-effort fallback over your `summary`/`result` text. Metadata paths are for downstream-worker bookkeeping, not delivery.
- A bare string is auto-promoted to a one-element list, and it merges with any pre-existing `metadata.artifacts` without dupes.

Same primitive works outside kanban: any agent surface delivers a file just by writing its absolute path into the response, and Slack/Discord/Telegram/etc. upload it natively — the `artifacts` param is the structured kanban entry point.

## Claiming cards you actually created

If your run produced new kanban tasks (via `kanban_create`), pass the ids in `created_cards` on `kanban_complete`. The kernel verifies each id exists and was created by your profile; any phantom id blocks the completion with an error listing what went wrong, and the rejected attempt is permanently recorded on the task's event log. **Only list ids you captured from a successful `kanban_create` return value — never invent ids from prose, never paste ids from earlier runs, never claim cards another worker created.**

```python
# GOOD — capture return values, then claim them.
c1 = kanban_create(title="remediate SQL injection", assignee="security-worker")
c2 = kanban_create(title="fix CSRF middleware", assignee="web-worker")

kanban_complete(
    summary="Review done; spawned remediations for both findings.",
    metadata={"pr_number": 123, "approved": False},
    created_cards=[c1["task_id"], c2["task_id"]],
)
```

```python
# BAD — claiming ids you don't have captured return values for.
kanban_complete(
    summary="Created remediation cards t_a1b2c3d4, t_deadbeef",  # hallucinated
    created_cards=["t_a1b2c3d4", "t_deadbeef"],                   # → gate rejects
)
```

If a `kanban_create` call fails (exception, tool_error), the card was NOT created — do not include a phantom id for it. Retry the create, or omit the id and mention the failure in your summary. The prose-scan pass also catches `t_<hex>` references in your free-form summary that don't resolve; these don't block the completion but show up as advisory warnings on the task in the dashboard.

## Block reasons that get answered fast

Bad: `"stuck"` — the human has no context.

Good: one sentence naming the specific decision you need. Leave longer context as a comment instead.

```python
kanban_comment(
    task_id=os.environ["HERMES_KANBAN_TASK"],
    body="Full context: I have user IPs from Cloudflare headers but some users are behind NATs with thousands of peers. Keying on IP alone causes false positives.",
)
kanban_block(reason="Rate limit key choice: IP (simple, NAT-unsafe) or user_id (requires auth, skips anonymous endpoints)?")
```

The block message is what appears in the dashboard / gateway notifier. The comment is the deeper context a human reads when they open the task.

## Heartbeats worth sending

Good heartbeats name progress: `"epoch 12/50, loss 0.31"`, `"scanned 1.2M/2.4M rows"`, `"uploaded 47/120 videos"`.

Bad heartbeats: `"still working"`, empty notes, sub-second intervals. Every few minutes max; skip entirely for tasks under ~2 minutes.

## Retry scenarios

If you open the task and `kanban_show` returns `runs: [...]` with one or more closed runs, you're a retry. The prior runs' `outcome` / `summary` / `error` tell you what didn't work. Don't repeat that path. Typical retry diagnostics:

- `outcome: "timed_out"` — the previous attempt hit `max_runtime_seconds`. You may need to chunk the work or shorten it.
- `outcome: "crashed"` — OOM or segfault. Reduce memory footprint.
- `outcome: "spawn_failed"` + `error: "..."` — usually a profile config issue (missing credential, bad PATH). Ask the human via `kanban_block` instead of retrying blindly.
- `outcome: "reclaimed"` + `summary: "task archived..."` — operator archived the task out from under the previous run; you probably shouldn't be running at all, check status carefully.
- `outcome: "blocked"` — a previous attempt blocked; the unblock comment should be in the thread by now.

## Notification routing

You can configure the gateway to receive cross-profile Kanban task notifications by adding `notification_sources` to `~/.hermes/config.yaml`.
- `notification_sources: ['*']` accepts subscriptions from all profiles.
- `notification_sources: ['default', 'zilor-ppt']` or `"default,zilor-ppt"` restricts subscriptions to specified profiles.
- Omitting the key keeps the default behavior (profile isolation).

## STOP-WORK TRIGGER — 发现严重问题立即停手上报 (standing rule)

**Any *serious* problem found mid-execution stops the card.** Serious = the approach/design looks wrong, a data-caliber or schema conflict surfaces, the acceptance criteria cannot be met, or the task would need a plan change. Do these three things, in order, then stop:

1. `kanban_comment` — the problem, its blast radius, the evidence (real command output / file path / DB assertion), and 2–3 concrete options with your recommendation.
2. `kanban_block(kind="needs_input", reason="<one line pointing at the comment>")`.
3. Stop. Do NOT keep working the same problem, do NOT "fix it along the way", do NOT widen scope, do NOT complete the card. The operator decides; you respawn with their answer in the thread.

The failure this prevents: carrying a known-serious defect forward (or quietly working around it) and only surfacing it after the whole batch ran.

**Orchestrator/planner side:** if a child card or a sibling's result reveals a design flaw, freeze the remaining fan-out first, then escalate the same way — never let queued siblings keep burning on a plan you already know is wrong.

## 同一文件的「受控临时改动」必须串行 + 精确还原 (2026-11-02, 实测事故)

**实测事故**：复核卡与主控并行操作同一份生产文件 `SKILL.md` —— 主控为验证「门禁失败告警通道」
在白名单小节插入临时行（19:39:09），复核卡恰在 19:39 收尾扫描，读到**门禁 rc=2**（假红）。
19:41:25 主控自行还原，两边都「看起来正常」——**这次没出事纯属运气**。

**为什么会静默丢失**：还原若用「整文件快照覆盖」（`cp -p file.keep file`），
A 方的 `.keep` 会**整文件覆盖** B 方此刻在途的改动；而 A 方再与**自己的** `.keep` 比 sha 仍显示「一致」
→ **双方各自校验都通过，改动却被静默销毁**，无任何报错。

**铁律**：
1. **同一文件**的「受控临时改动」（插入标记 → 跑判据 → 还原）**必须串行派发**；
   与其它卡并行时，先确认对方不在同一时段动同一文件。
2. **还原不用整文件快照覆盖**：改为「精确删除自己插入的那一行 + 断言命中数 == 1」。
   （与本 skill 的 *exact replacement with hit-count assertion* 一致。）
3. 插入的临时内容**必须可被 grep 唯一定位**（例如带唯一标记词），以便事后归因是「谁写的」。
4. 若发现文件内容**不是你预期的那个版本**（sha 与自己备份不符）→ **立即停手 + comment 上报**，
   不要用自己的 `.keep` 覆盖回去——那会把别人的改动连根抹掉。

## 评审卡的对象必须是「冻结副本」，不能是主控还在编辑的工作底稿 (2026-11-16 实测事故)

**实测事故（LLM wiki 索引治本互检）**：主控同时做两件事 —— ①派 4 张互检卡，评审对象是
`tasks/reports/20261115_治本runbook_v2.md` ＋ `scripts/wiki_index_add.py`；②自己按席 1 的报告
**继续修改这两个文件**。结果：席 2 连续两次 `kanban_block(needs_input)`，理由是
「开工 SHA ≠ 卡面冻结 SHA ⇒ 报告作废」⇒ 被自动转入 triage，浪费一整轮工时。

**这不是 worker 的错** —— 席 2 按卡面纪律（「SHA 不一致 ⇒ 报告作废 / 越权即停手」）停手是**完全正确**的。
根因在**发起方**：把「工作底稿」当成了「被评对象」。

### 铁律

1. **被评对象 = 冻结副本**，建在独立目录（如 `tasks/reports/_frozen/`），**卡面只给冻结区的绝对路径 + sha**。
   主控改主本不影响任何在跑的评审卡。
2. **冻结区只增不改**：需要改被评对象时，**新建**一份带版本后缀的冻结副本（如 `_frozen/v2/`），
   **永不原地改** —— 原地改 = 又一次基线漂移。
3. **主控改主本后，必须主动 `kanban_comment` 通知在跑的评审卡**，说明：
   新冻结区路径 + 新 sha + 「旧 sha 的哪些结论仍然有效」。不要让 worker 自己撞上 sha 不一致才发现。
4. **主控在评审窗口内不要改被评对象**。若非改不可（生产修复），先改**生产代码**，再更新冻结区**新副本**，
   旧冻结区保持不动供已完成的评审作证。
5. **worker 侧**：开工时 sha 与卡面不符 ⇒ **停手 block 是对的**，但要在 block 里说明「我读到的是哪个 sha、
   主本是否还在变」，便于发起方定位是流程问题还是环境问题。

### 配套：生产修复要在评审卡里显式声明

若主控已按某席的建议改了生产代码（被评对象之一），**必须在该席的卡面/评论里写明**：
- 改了哪些行、为什么改
- 修复后的验证脚本与结果
- **该席要复核的是「修复对不对、有没有新引入问题」**，不是重新发现旧问题

否则 worker 会花一轮工时重复发现已修的问题。

## Editing a machine-readable / shared artifact

A change to a file another process parses (a ledger table, a config, a generated index) is done when **the consumer still recognises the row** — not when it reads correctly to a human.

- **Back up before the first write, every time.** `cp <file> <file>.bak-<YYYYMMDD>-<purpose>` plus `md5 -q` on both copies. A card that says "change line N" does not exempt you; a missing backup is an acceptance failure even when the edit itself is perfect.
- **A WAL-mode SQLite file's bytes are not a stable baseline.** Checkpointing can rewrite the main `.db` file while the logical content is untouched, so a file-level `sha256` diff reports a false "someone else changed it" and stops the card for nothing. Baseline on a **content fingerprint** instead — per-table row counts plus a digest over the rows you care about — and compare fingerprints, not file bytes. When you must copy the DB for a drill, checkpoint the WAL first (`PRAGMA wal_checkpoint(TRUNCATE)`) so the copy is self-contained.
- **Before shipping a threshold-based guard, measure the signal's distribution over the historical records it will judge.** A threshold that every historical record already satisfies detects nothing while looking like it works — e.g. a "stalled worker" cutoff on heartbeat age, where completed work naturally stops heartbeating: every finished record exceeds any plausible cutoff, so the guard fires on exactly the cases it should ignore and the rule is vacuous. Check the candidate threshold against the population (how many existing rows would it flag?) before trusting it; a guard that fires on 100% of historical rows is a bug, not a safety net.
- **Prefer an exact replacement with a hit-count assertion over a fuzzy-matching edit tool.** Read the whole file, `assert text.count(old) == 1`, `text.replace(old, new, 1)`, write back. Fuzzy/context matchers (the `patch` tool among them) can re-emit a boundary character: editing a markdown table row has produced a doubled leading `||`, shifting every column by one.
- **Assert the row's shape after editing, not just its text.** Three cheap checks, all of them:
  - prefix — `sed -n '<N>p' <file> | cut -c1-8`
  - column count vs the header — `awk -F'|' 'NR==<N>{print NF-2}' <file>`
  - malformed-row sweep — `grep -c '^||' <file>`; this damage is invisible to the eye and to `diff`, so a counter is the only cheap detector, and its count must not increase.
  - Helper: `scripts/assert_table_row.py <file> --row N [--consumer <script.py> --expect-id <id>]` runs all of the above plus the visibility check below.
- **Prove it with the consumer's own parser, never a replica of its logic.** Load the consuming script as a module and call its real parse function on the edited content:
  ```python
  import importlib.util, inspect
  spec = importlib.util.spec_from_file_location("consumer", "<script>.py")
  m = importlib.util.module_from_spec(spec)
  try: spec.loader.exec_module(m)
  except SystemExit: pass                     # most CLIs exit on import
  print(inspect.signature(m.parse_rows))      # read the signature, don't guess the arg
  rows = m.parse_rows(open(f, encoding="utf-8").read().split("\n"))
  assert "<row-id>" in [cells[0] for _, cells in rows]
  ```
  Re-implementing the parse rule in your own one-liner reproduces your *belief* about the format: a permissive regex matches rows the real consumer rejects, so a broken file passes your check. Find the function name via `inspect` first — a `TypeError` on the first call means you guessed the signature, not that the file is broken.
- **Never hand-edit columns the consumer owns** (status flags, timestamps, lag counters written back by a scheduled job). Setting them yourself destroys the only evidence that the consumer actually recovered — leave them stale and confirm the flip at its next scheduled run.
- **Only touch the rows you were asked to touch.** A damaged neighbouring row is a finding to report, not a favour to fix: repairing it widens the diff and can collide with the card that owns that row.

## 建卡权限铁律 (STANDING RULE, 2026-10-11)

**非 `default` profile（`worker-*`、`orchestrator`）不得自行创建「会改生产代码 / 生产数据」的卡。**
生产面 = `<PROJECT_DIR>`、`~/.hermes/skills`、`~/.hermes/hermes-agent`、`~/.hermes/scripts`、cron、生产 DB。

| 允许自主建 | 禁止自主建 |
|---|---|
| 分析 / 侦察 / 只读验证卡 | 改生产代码或生产数据的实现卡 |
| 「需用户裁决」的卡，配 `kanban_block(kind="needs_input")` 上报 | 修 bug / 改脚本 / 改 DDL / 改 skill 的卡 |

- 生产改动卡**只能由 default（与用户直接对话者）在用户明确批准后创建**。
- **开工前先自问**：这张卡是否已获用户批准？未获 → `kanban_block` 上报，**不得动手**。
- **分析结论 ≠ 批准**：跑分析卡时发现「建议的修复」，正确动作是写进 summary/comment 并 block 上报；**不要顺手建实现卡派发**（2026-10-11 实测教训：orchestrator 会话在用户裁决前就改了生产文件）。
- 配置层无强制开关（`kanban` 段全是调度参数，无权限项）⇒ 全靠本节遵守。


## worker 被网关拒后留下的「假活」空壳（Gateway draining:not_ready，2026-11-08 实测）

**症状**：`task_runs` 显示 `status=running`、心跳在跳、进程也在，但**worker 一个指令都没执行**。worker 日志里是：

```
Kanban owner refused: Kanban owner silent for 192s: Gateway draining: not_ready
[kanban-worker-exit] rc=1
```

**成因**：网关正在重启（drain）时，dispatcher 把卡派了出去。worker 起来要向 owner 会话要权限，owner 处于 `draining` → 拒发 → worker 直接 rc=1 退出。**但 claim 锁已经写在 `task_runs` 上**（`claimed` 事件带 `lock` 与 `expires`），dispatcher 认为 worker 还活着，**claim 未过期前不会重派** → 卡无限期停在「running 但没人干活」。

**与「模型空转」的区别**：模型空转是 worker 活着但反复发不出工具调用；本故障是 worker **会话根本没建立**，日志里有明确的 `owner refused` / `rc=1`。

**识别判据**（三条同时成立）：

1. `task_runs` 里 `status=running` 但 `task_events` 只有 `heartbeat`，**无任何 `worker_bound` 之后的实质事件**；
2. worker 日志出现 `Gateway draining: not_ready` 或 `[kanban-worker-exit] rc=1`；
3. **该 worker session 在它自己 profile 的 `logs/agent.log` 里零命中**（worker 日志在 `~/.hermes/profiles/<profile>/logs/agent.log`，不在 default 的 `agent.log`——查错文件会误判成「它没日志所以没问题」）。

**处置（不能等 dispatcher 自愈，它不会自愈）**：

```bash
# 1) 确认 worker 进程真无子进程（真在跑的不杀）
for p in <worker_pid>; do echo "$p 子进程数=$(pgrep -P $p 2>/dev/null | wc -l)"; done
# 2) 杀空壳
kill -TERM <worker_pid>
# 3) 释放 claim，让卡回到 ready 由 dispatcher 重派
hermes kanban reclaim <task_id> --reason "<原因>"
```

杀前必须先验「无子进程」——真在干活的 worker 也有 0 子进程时会被误杀。用 `pgrep -P <pid>` 数子进程，而不是看进程存不存在。

⚠️ 脚本里写 `kill` 等字样可能被 lifecycle guard 拦（连带扫被引用脚本正文）→ **写成 `.sh` 文件再用 `bash <路径>` 调**，不要写成 inline 命令。

## 干完活却卡在收尾（attach/complete 空转）— 识别与处置 (2026-10-11, 实测)

**症状（三件同时出现才算）**：
1. 日志反复出现 `⚠️ Response truncated (finish_reason='length') - model hit max output tokens`
2. 日志反复念**同一句意图**（如 "I should attach the report and complete it"），却始终发不出该工具调用
3. `ps` 显示进程活着但 **CPU ≈ 0%**、日志 **≥10 分钟无新内容**、`kanban/attachments/<id>/` **仍为空**

**判据**：`grep -c "finish_reason=.length" ~/.hermes/kanban/logs/<task_id>.log` + `stat -f %Sm` 日志时间 + `ls kanban/attachments/<id>/`（空 = 确实没挂上）。
**第二种症状（2026-11-02 新增）**：`outcome` = `timed_out`，错误文本含 **`Iteration budget exhausted (N/N)`**，
而卡 body 里「已完成」的内容**全部齐了**（verify 通过 / 判据全绿 / 报告文件已在工作区）。
→ 这是**收尾动作把预算烧光**，不是活没干完。**处置：立刻停手别再试 attach**，走 CLI `hermes kanban attach <id> <path>`
（入参是**路径**），必要时由发起方**代挂 + 代 complete**（见下），不要重新跑一遍活。**光看板面「running」看不出来**——这类空转会伪装成"还在跑"。

**先量时钟再判死（误判防护，必做）**：heartbeat 约每 60s 一次，所以 **1–6 分钟静默属于正常在跑**；报告文件已落盘也不代表收尾失败——worker 写完报告还要 attach/complete。判死前必须取两个**时间戳**再相减：① `date '+%H:%M:%S'` 取现在；② 最后心跳时间 `sqlite3 ~/.hermes/kanban.db "SELECT datetime(max(created_at),'unixepoch','localtime') FROM task_events WHERE task_id='<id>';"`。只有间隔 `≥10 分钟` 才满足判据。凭「报告 mtime 好像很久以前」或凭印象估时间就 kill，会杀掉正常 worker 并连带销毁它正在做的收尾动作。

**根因**：把长报告/长结论塞进最终消息 → 撞模型输出上限被截断 → 重试又走同一条路。**不是卡的问题，是收尾写法的问题。**

**worker 侧预防**：
- 报告**只落盘**（`write_file` 到工作区），最终消息**只写 1~3 句摘要 + 附件路径**，**绝不复述全文**
- 收尾动作（`kanban_attach` → `kanban_complete`）**尽早做**，不要等把所有分析都说完再做

**发起方处置**（default / 用户侧）：
1. `kill -TERM <worker_pid>` 终止空转进程（产物已在工作区，不会丢）；E3 之类正常在跑的不动
2. 用 CLI 代挂产物：`hermes kanban attach <task_id> <path>`（可多次，比手塞 DB 正规）
3. `hermes kanban complete <task_id> --summary "…"`，summary 里**必须写明「结论为 worker 自述，发起方将独立复核」**
4. 保留原始日志 `~/.hermes/kanban/logs/<task_id>.log` 供追溯
5. **卡停在 `scheduled` 时只有 `archive` 能动它。** 一个 run 没发 `complete` 就结束时，可能以 `outcome: "scheduled"` 收场：卡停在 `status=scheduled`、`current_run_id` 为空、worker 进程已是 zombie（`STAT Z`，kill 也无害）。此状态下 `hermes kanban complete <id>` 和 `--force` 都拒收（`cannot complete … (unknown id or terminal state)`），`promote` 也拒收（`only applies to 'todo' or 'blocked'`）。可用的是 `hermes kanban archive <id>`：它落终态、保留该 run 的 `summary`，之后 `hermes kanban attach <id> <path>` 仍能挂产物。**不要放着不管**——未被 archive 的 `scheduled` 卡会被调度器重新派发，把一份已经做完的活再烧一遍完整工时。

**若 run 已结束但卡没进终态（`status=scheduled`）——第二条死路。** 症状：`task_runs.outcome` 也是一 `scheduled`，`current_run_id` 为空。此时 `hermes kanban complete --force` 报 `unknown id or terminal state`，`hermes kanban promote` 报 `promote only applies to 'todo' or 'blocked'`——两个动词都不接受这个状态。

- 先确认 worker 真死了：`ps -p <pid> -o stat` 为 `Z`（zombie，父进程未回收）即已退出；再用心跳时间与 `date` 相减确认 ≥ 10 分钟。
- **直接 `hermes kanban archive <task_id>`**——归档接受 `scheduled` 状态，且会**保留 run 里已写好的 summary**；归档后 `hermes kanban attach <task_id> <path>` 仍可挂产物（实测 10,206 B 正常挂上）。
- **必须在下一个 dispatcher tick 前做完**：`scheduled` 的卡会被重新派发，等于把同一任务白跑一遍（实测会再烧 ~30 分钟）。
- 归档后 `run.outcome` 仍是 `scheduled` 而非 `completed`，可接受，但要在任务档/汇报里写明「结论为 worker 自述，发起方已独立复核第 X/Y/Z 项」。

**建卡侧预防**：写验证/审计类卡时，在卡面加一句「**最终消息保持简短；报告只落盘，不要复述全文**」。


## 收尾必做：写 `result` + 用 CLI 挂附件 (2026-10-11, 实测)

板面「结果」取 `tasks.result`。**不写它，读者看到的就是「结果不可用」**——即使报告躺在附件里，也没有入口。

1. **完成时必须写 `result`**：`kanban_complete(summary=...)`，或事后补 `hermes kanban edit <task_id> --result "<1~3 句>"`（⚠️ 仅对 `done` 卡有效；已归档的 `archived` 卡 CLI 会拒绝：`cannot edit … (--result used on a task that is not done)`）。
   内容要能独立读懂：**做了什么 / 关键判据（PASS-FAIL-⚠️）/ 权威附件文件名**。
   （实测：某批 5 张评审卡 result 长度全为 0，板面全部显示无结果；`tasks.result` 长期为空是历史常态，不是完成度问题，但**今天起必须写**。）
2. **附件通道有两条，签名不同，别混**（2026-11-02 实测 + 源码核对 `tools/kanban_tools_schemas.py`）：

   | 通道 | 入参 | 适用 | 坑 |
   |:--|:--|:--|:--|
   | **CLI** `hermes kanban attach <task_id> <path>` | **文件路径**（第 2 个位置参数） | **大报告首选**；不经网络、不截断 | 把 md 正文/base64 串塞进这个参数 → 产物只挂上占位文本（实测 200 B，只剩标题） |
   | **工具** `kanban_attach(task_id, filename, content_base64)` | **base64 文本**（schema 原文：`The file contents, base64-encoded`） | **≤3 KB 的摘要/结论** | base64 串必须**在终端生成后逐字粘贴**；大报告的 base64（30 KB → ~39 KB）会超输出上限被**截断**（历史上只挂上 200 B） |

   **附件通道三选一，按产物大小定（2026-11-01 复测，2026-11-02 核对源码后修订）**：
   - **CLI** `hermes kanban attach <task_id> <path>` —— 本地交付最稳（不经网络、不截断）；**大报告走这条**。
     但**工具侧已能用时优先工具**（容器化 backend 里 CLI 不存在）。
   - **工具** `kanban_attach(task_id, filename, content_base64)` —— **只用于 ≤3 KB 的产物**：base64 串必须由 `base64 -i file` 在终端生成后**逐字粘贴**；
     实测 888 B / 2143 B 两份字节数精确无误，而 29 KB 报告的 base64（~39 KB）会被输出上限截断（历史上只挂上 200 字节）。
     所以：**大报告走 CLI，摘要/结论卡走 base64**，不要硬塞。
   - **`kanban_complete(artifacts=[绝对路径])`** —— **2026-11-01 复测可用**（30,686 B 报告由 `kanban_complete` 自动生成附件记录，`uploaded_by=kanban_complete`）；
     先前记录的「SSRF 拒绝本地地址」是**特定版本/配置**下的历史现象，**不是必然** → 先试，失败再退 CLI。

   **正确两步（CLI）**：① 报告先落盘到工作区或 `~/.hermes/cache/scratch/` ② `hermes kanban attach <task_id> <文件路径> --name <文件名>`。
   **正确两步（工具）**：`base64 -i file` 终端生成 → 逐字粘贴进 `content_base64` → 只用于 ≤3 KB。
   **无论走哪条，收尾都用 `kanban_attachments(task_id=…)` 回读一次**：文件躺在 `kanban/attachments/<id>/` 目录 ≠ DB 有记录（A1c 卡就是这么漏的，靠发起方补挂）。
   **attach 后核验 sha256 逐字一致**：`shasum -a 256 <源文件> ~/.hermes/kanban/attachments/<task_id>/<文件名>`。
   ⚠️ **2026-11-02 实测事故（卡 `t_3d4449f9`）**：worker 把 150 轮迭代预算**全烧在反复试 attach 上**
   （`run663: timed_out — Iteration budget exhausted (150/150)`），而它的产物（verify 15/15、recall 修正、
   2 条新用例）**早已全部完成**，只卡在挂不上去 → 卡回 ready、`fails=1`、白烧一轮配额。
   **症状对照**：日志反复念「我要 attach 报告了」但**始终发不出正确入参** + 迭代数逼近上限 → 立即停止尝试，
   改走 CLI 路径（见上），或交由发起方代挂（见 §干完活却卡在收尾）。
   ⚠️ 实测反例与正解（2026-11-02 按源码核对 `tools/kanban_tools_schemas.py` 后修订）：
   ① 把 base64 串塞进 **CLI** 的路径参数 → 产物只挂上 **200 字节**（仅剩标题）。
   ② `kanban_complete(artifacts=[...])` **曾**触发 SSRF 拦截本地地址、complete 卡死 30+ 分钟，
      但 **2026-11-01 复测已可用**（30,686 B 报告由 `kanban_complete` 自动生成附件记录，`uploaded_by=kanban_complete`）
      → 那次 SSRF 是**特定版本/配置**下的历史现象，**不是必然**；先试，失败再退 CLI。
   **本地大报告一律走 CLI `hermes kanban attach <task_id> <path>`**（不经网络、不截断）。
   📌 **worker 上下文例外（2026-11-01 实测）**：dispatcher 派生的 worker 会话里 **CLI attach 被拒**
   （`delegate_task child contexts cannot mutate Kanban tasks via the CLI`，rc=1）→ 只剩**工具通道**
   （`kanban_attach(content_base64=…)`，≤3 KB）或**发起方代挂**两条路。
3. **先 attach，再 complete**：完成会清掉 scratch 工作区；工作区没了就再也挂不上（实测：某卡完整报告 7,687 B 随工作区清理**永久丢失**，日志只留 diff 预览前半段）。
   **worker 侧漏挂补救**：首报路径失效时，把产物重建到持久归档位 `~/.hermes/tasks/reports/`，用 `shasum -a 256` 留证，再以 `kanban_comment` 写明「首报路径已失效 + 新路径 + sha + 结论全文」。这与 `references/operator-side-facts.md`「Recovering a deliverable whose workspace was already GC'd」中发起方从日志/state.db 挖掘的办法互补，不能互相替代。`base64` 手挂失败的截断实证：>3 KB 内容会被终端输出省略号截断，实测 16 KB 流中间出现字面 `...`，粘贴后的内容因此不再完整。
4. **被拒时的兜底**：若 `complete` 报 “a live worker is running it” → `--force`；若自己已卡在完成循环 → 发起方会 `kill` + 代为 attach + `complete --force`，并把结果写进 `result`（见 operator-side-facts 的接管流程）。
   若改报 `unknown id, stale run, or already terminal`，说明卡已终态，**不能**再 complete，也不能用 `--force`（同样会被拒：`unknown id or terminal state`），只能走「产物重建 → attach → comment」补救。
5. **`result` 文本必须与报告结论一致，不能是你自己的转述**：派生 result 时先重读报告的**结论段**再落笔，并与 worker 自己的完成摘要对照——实测出现过派生摘要把「该簇是真实信号」写成「该簇是口径失真」，与 worker 摘要相反，须回头改正（发出去的错摘要是要收回的）。素材来源按优先级：卡内评论 → 附件报告的判定行 → **事实性占位**（「标题 + assignee + 状态 + 无留存产物」，**绝不编造内容**：占位对读者零成本，编造则污染整块板）。
6. **已归档（`archived`）卡的 `result` 只能直连 DB 补写**（CLI 拒绝），安全配方（全表快照 + 单列 UPDATE + 非破坏性自证 + CLI 回读）见 `references/operator-side-facts.md`「Backfilling `result`」。


## Do NOT

- Call `delegate_task` as a substitute for `kanban_create`. `delegate_task` is for short reasoning subtasks inside YOUR run; `kanban_create` is for cross-agent handoffs that outlive one API loop.
- Call `clarify` to ask the human a question. You are running headless — there is no live user to answer. The call will time out (default ~120s) and the task will sit silently in `running` with no signal that it needs input. Use `kanban_comment` (context) + `kanban_block(reason=...)` (decision needed) instead — the task surfaces on the board as blocked, the operator sees it, unblocks with their answer in a comment, and you respawn with the thread.
- Modify files outside `$HERMES_KANBAN_WORKSPACE` unless the task body says to.
- Create follow-up tasks assigned to yourself — assign to the right specialist.
- Complete a task you didn't actually finish. Block it instead.

## Pitfalls

**Task state can change between dispatch and your startup.** Between when the dispatcher claimed and when your process actually booted, the task may have been blocked, reassigned, or archived. Always `kanban_show` first. If it reports `blocked` or `archived`, stop — you shouldn't be running.

**Workspace may have stale artifacts.** Especially `dir:` and `worktree` workspaces can have files from previous runs. Read the comment thread — it usually explains why you're running again and what state the workspace is in.

**Don't rely on the CLI when the guidance is available.** The `kanban_*` tools work across all terminal backends (Docker, Modal, SSH). `hermes kanban <verb>` from your terminal tool will fail in containerized backends because the CLI isn't installed there. When in doubt, use the tool.

**Finish the handoff in the same turn the work ends — never restate the report in your final message.** A long final turn overflows the output cap (`finish_reason='length'`) before your `kanban_attach` / `kanban_complete` calls are emitted: the tool calls never run, the card sits in `running`, and to a human it looks like the work is still progressing. Write the report to a file, attach it, complete with a short verdict plus the pointer. If you catch yourself re-deriving the same conclusion across turns, stop and emit the handoff.

## Operator-side facts (orchestrator side)

Running the board yourself (`hermes kanban …`) has its own traps: archive behaviour varies by
version, results do NOT live in `tasks.result`, and nothing dispatches without the user's
go-ahead. Blocking a card does **not** stop its worker — the pid keeps writing until you kill it. Full table, the block-then-kill freeze sequence, pristine-copy recovery for non-git trees, and the stalled-handoff takeover: `references/operator-side-facts.md`.

## CLI fallback (for scripting)

Every tool has a CLI equivalent for human operators and scripts:
- `kanban_show` ↔ `hermes kanban show <id> --json`
- `kanban_complete` ↔ `hermes kanban complete <id> --summary "..." --metadata '{...}'`
- `kanban_block` ↔ `hermes kanban block <id> "reason"`
- `kanban_create` ↔ `hermes kanban create "title" --assignee <profile> [--parent <id>]`
- etc.

Use the tools from inside an agent; the CLI exists for the human at the terminal.
