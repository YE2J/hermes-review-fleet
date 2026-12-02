# Operator-side kanban facts (orchestrator profile, measured 2026-09)

## Profile skill copies may be symlinks — check before copying (2026-11-10 实测)

Before syncing a skill edit to profile copies, **check path components for symlinks**:

```python
for d in ["profiles/<p>/skills/<cat>/<skill>", "profiles/<p>/skills/<cat>/<skill>/references"]:
    print(d, os.path.islink(os.path.expanduser("~/.hermes/" + d)))
```

Measured: `~/.hermes/profiles/architect/skills/productivity/task-intake/references/` is a **symlink** → the copy and the main library are the **same inode**. Editing the main library propagates automatically.

Pitfall: the usual heuristic ("nlink>1 means hardlink") is wrong here — these paths show `nlink=1` yet share one inode, because the *parent directory* is the symlink. `shutil.copy2()` then raises `SameFileError`.

Rule: **same inode via different paths ≠ needs manual sync.** Resolve `os.path.realpath` and check `islink` per path component first; only copy when the paths are genuinely distinct files.

## Gateway restart changes the owner epoch — workers stop dying (2026-11-10 实测)

Workers dying instantly with `Kanban owner refused / execution unknown` is usually **not** a broken gateway: the orchestrator's own turns hold the owner channel, so the worker cannot acquire it. A gateway restart rotates `runtime_epoch` and hands over a clean owner.

Measured: `runtime_epoch` 15 → 16 after `hermes gateway restart`; `session_admissions` had **no `queued`** rows (only `started` 2 / `terminal` 679) → owner channel clean.

**Safe-restart window** (restarting kills running workers — the worker turn executes inside the gateway process at `gateway/session_kanban.py:274` → `agent.run_conversation`):

| Precondition | Why |
|---|---|
| Active kanban cards = 0 | A running worker dies mid-turn |
| Worker processes = 0 | Same |
| `delivery_obligations` pending = 0 and failed = 0 | Otherwise the retry budget burns on restart |

**Restart command**: `cd ~/.hermes && hermes gateway restart`. ⛔ **Never `launchctl kickstart`** — on 2026-11-08 it SIGTERM'd the whole process group and killed running workers 684/685.

**Post-restart health check (all six)**:
1. `ps -Ao pid,lstart,etime,command | grep gateway` → new pid + new start time
2. `hermes gateway status` → `✓ Gateway is supervised by launchd (PID …)`
3. same → `✓ weixin connected` (one line per profile)
4. `hermes kanban diagnostics` → `dispatcher: embedded in gateway (interval=15.0s)` + singleton lock held
5. `hermes cron status` → `will tick N profile(s)` + recent ticker heartbeat
6. `state.db` → `runtime_epoch` incremented **and** `session_admissions` has **no `queued`** row (a queued row = still occupied)

## Archiving a reviewed card needs the machine approval marker (2026-11-10 实测)

`hermes kanban archive` rejects cards whose `result`/summary lacks the machine approval marker (e.g. `Review approved without additional evidence.`). Fix by writing the review result + marker first (`hermes kanban edit --result …`), then archive. Do not try to bypass the guard.

Only learnable by driving the board yourself — the worker lifecycle never mentions these.

| Fact | Detail |
|---|---|
| Archive behaviour varies by version | `kanban_await.py` sometimes only waits (2026-09-03: 6 `done` cards sat unarchived until an explicit `hermes kanban archive`); sometimes it auto-archives on completion (2026-09-08: prints `自动归档 N 张卡`). Re-check `hermes kanban list` after every batch. |
| `tasks.result` **is** the board's result source | The board / `hermes kanban show <id>` renders its "Result" field from `tasks.result`. It *looked* empty on ~97% of legacy cards only because workers never wrote it — an empty `result` is a defect to fix, not a fact of life. Read `latest_summary` + `attachments/<task_id>/*.md` for the full body, and backfill `result` by direct DB write (recipe below). |
| Copy attachments before archiving | Archiving GCs the workspace but keeps `attachments/`; copy them out anyway, that md is the only durable record. |
| Card ids | Always the full `t_` + 8 hex. A truncated id matches nothing. |
| `hermes kanban create` argument shape | The **title is positional**, not `--title`: `hermes kanban create "<title>" --assignee <profile> [--parent <id>]`. `--body-file <path>` is accepted and is the clean route for long/Chinese bodies; inline bodies can die with a surrogates encoding error when passed through a shell variable/heredoc, in which case build argv with `python subprocess.run([...])` list form. `at_agent --targets` has the same argv trap. |
| Nothing dispatches itself | Each card/batch needs the user's explicit approval first. A stage is not finished until it is archived; unarchived work reads as unfinished. |
| A gateway restart does not kill running cards | Kanban workers are spawned in their **own process group** and write `kanban.db` directly, so `hermes gateway restart` leaves them running to completion (measured: a card mid-flight survived a restart with its elapsed time unbroken). The dispatcher re-acquires its singleton lock and resumes within seconds, and cards waiting on a gate promote then. So a restart is not a reason to postpone a card, and a card still `running` afterwards does not mean the restart failed. |
| Attachments from a struggling worker arrive in pieces | A worker that could not fit its report in one turn leaves several stubs (`…(1).md`, `…(2).md`, `…_part1.md`, `…_full.md`, `pointer.txt`). Pick the largest `*_full`/完整 file as the authoritative version when writing the summary, and name it there — the un-suffixed filename can be a 15-byte stub, not the report. |

## Running a parallel batch of cards

Measured 2026-11-02 while fixing the reviewer eval set (4 execution cards in parallel, then one
rescore card, then one review card). The batch shape that worked:

```
N independent cards (parallel, disjoint files) → 1 serial card (needs all N done) → 1 review card (different vendor)
```

`--parent` chains this with no manual gating: a child created with `--parent <id>` lands in `todo`
and is auto-promoted to `ready` when every parent reaches `done`/`archived` (`recompute_ready` in
`kanban_db.py:2036`). Create the children with their parents in the same `kanban create` call.

Rules that made the batch safe:

- **The orchestrator owns the backups.** Do not let each card make its own: parallel cards would
  back each other up and overwrite the copies. Back up once, record the sha256 of every file in the
  batch's scope, and put the backup paths + baseline hashes **into each card body**.
- **Give each card an explicit allow-list of files** (absolute paths) plus an explicit deny-list,
  and state the escalation: any need to touch a file outside the list → `kanban_comment` + `kanban_block`.
  Two cards editing the same file is the one failure mode parallelism cannot survive.
- **Defer cross-verification to a later card.** A card that reads a file another card is writing may
  read it half-written. In-card checks must compare against an *independently known* expected value
  (measured earlier, or a documented constant), not against the sibling card's live output. The
  comparison against the sibling belongs in the serial card that runs after all of them.
- **Expect a re-run to replay edits.** If a card is requeued and re-claimed, it starts over and
  re-applies its writes — so a partially-applied card can double-insert a section or a table row.
  Write the idempotency requirement into the card body ("if the marker already exists, skip") or
  check for duplication before re-running.

CLI extras that help:

- `--idempotency-key <key>` — re-running the same create returns the existing card instead of
  duplicating it, so a retry after a timeout is safe.
- `--json` — machine-readable id/status/assignee for scripted creation and later assertions.
- `hermes kanban comment <id> "<text>"` — inject guidance into a card that is already running
  (measured: this is how a re-queued card learns a new expected value from the orchestrator without
  being restarted). Prefer this over editing a card body of a running card.
- `--body-file <path>` for long bodies; build argv as a list via `python subprocess.run([...])`
  when the body contains Chinese or quotes.

## `created_by` is not attribution — and a sibling session can archive your cards

Measured 2026-11-10 on a 9-card batch.

- **`created_by=user` does not mean the user created it.** The CLI stamps every card it creates with
  whatever `_profile_author()` resolves, which falls back to the literal string `user`:
  `hermes_cli/kanban.py:202-205` → `current_profile_name("user") or "user"`. A batch created from the
  default profile via `hermes kanban create` therefore shows `created_by=user` on all of them.  
  Attribution must come from other evidence: consecutive `created_at` timestamps (a create loop makes
  N cards within ~1s), the dependency graph you authored, and body-file sha256 matching what you wrote
  (`sha256(open(body_md).read()) == sha256(live tasks.body)`). Never claim or disclaim ownership from
  `created_by` alone — and never let a *reader* conclude "these are the user's cards" from it either.
- **A parallel session on the same profile can complete + `--force`-archive your cards.** Observed:
  another live session (different task line, same `default` profile) archived five of a batch's cards
  with `actor=cli` + `archive_forced` while the owning session was paused. The archive itself is legal
  (`review_policy=required` leaves completion/archiving to the controller), but the *ownership* of the
  batch's wrap-up was not that session's. It self-labelled the summaries "worker self-report; the
  originator must verify independently" — treat any `archive_forced` event you did not issue as an
  unreviewed claim. Re-run the acceptance checks yourself before reporting the cards as done.
  Detect it with: `SELECT id,task_id,kind,datetime(created_at,'unixepoch','localtime') FROM task_events
  WHERE kind='archive_forced' ORDER BY id DESC;` and compare against your own session.
- **Disk card bodies and live bodies drift.** Editing `kanban_bodies_2026xxxx/cN.md` does **not** change
  the running card. Push with `hermes kanban edit <id> --body "$(cat cN.md)"` (or the list-argv form),
  then assert `tasks.body == open(cN.md).read()` verbatim. A stale live body with a wrong baseline will
  make a review card report a **false P0** on a correct artifact.

## When a spec's prose contradicts the value it produced

Measured 2026-11-10: an acceptance criterion said "hash the file after **removing exactly 2 lines**",
but the anchor value in the same file had been produced by **replacing** those 2 lines with a `<SELF>`
placeholder. Both are plausible readings; they give different digests (`35cc1e61…` vs `ab03cd35…`), so
the card's positive case could never pass under the literal wording.

- **The value is ground truth, the prose is the suspect.** Recompute every reading you can think of and
  see which one reproduces the recorded value; the reading that matches wins and the prose is the errata.
- **Recover the real implementation instead of guessing.** Prior tool-call code is stored, not lost: the
  tool *result* row has `messages.tool_call_id`; find the assistant row whose `tool_calls` JSON contains
  that id and read `function.arguments` → its `code` field is the exact implementation.
  ```sql
  -- tool_call_id for a result row
  SELECT tool_call_id FROM messages WHERE id=<result_id>;
  -- then in python: scan assistant rows for that id, json.loads(row['tool_calls'])[0]['function']['arguments']
  ```
- **Never re-anchor to fit the prose when the prose can change instead.** Re-sealing an anchor means
  bumping the version and re-confirming with the user (the digest excludes the anchor/summary lines,
  so editing *other* lines silently invalidates it). Correcting the card body is free; re-anchoring is
  a user decision. Also note the requirement doc's own prose may be wrong — it is read-only for the
  implementation card, so record the errata rather than editing the confirmed artifact.

## Adjudicating a `needs_input` block from a worker

A worker that blocks with a well-formed either/or (its comment states the contradiction, the measured
numbers for each reading, and a recommendation) is doing its job — answer it, don't re-derive it.
Sequence that worked:

1. **Reproduce the contradiction yourself** before agreeing (recompute both readings, paste both digests).
2. `hermes kanban edit <id> --body "$(cat corrected.md)"` — correct the card body; add a self-check row
   to the acceptance table ("your computed value must equal <baseline> verbatim, print it") so the next
   worker re-derives instead of trusting.
3. `hermes kanban comment <id> "<ruling + your own evidence>" --author <you>` — durable, survives the
   worker's death, and the respawned worker reads it first.
4. `hermes kanban unblock <id> --reason "<one line>"` — `unblock` accepts `--reason` and records it as a
   comment before flipping state; the card promotes to `ready` only if all parents are done.
5. Re-check `owner_admitted`/`worker_bound` in `task_events` within ~20s; if only `spawned` appears, the
   worker died in the pre-admission window and the card needs another pass.

## Blocking ≠ stopping

`kanban_block` / `hermes kanban block` only changes the task's **state**. The worker process already spawned keeps running to the end of its current plan and keeps writing files — a card can read `blocked` while its worker rewrites a production file seconds later (measured: blocking a card did not stop the worker making an unapproved production edit). Stopping needs the pid:

```bash
python3 -c "import sqlite3,os;print(sqlite3.connect(os.path.expanduser('~/.hermes/kanban.db')).execute(\"select worker_pid from tasks where id='t_<id>'\").fetchone())"
kill -TERM <worker_pid>          # then confirm: ps -p <pid> -o stat → Z / gone
```

Freeze sequence, in this order: block the card (stops re-dispatch) → `kill -TERM` its worker pid (stops in-flight writes) → snapshot what it already produced → restore production from a verified pristine copy → archive the card. Block-then-kill, never block alone.

## Pristine recovery when the target is not under version control

Runtime trees (`~/.hermes/skills`, `~/.hermes/scripts`, engine dirs) are frequently **not** git repos, so a backup is the only rollback — and the edit may have landed before you looked. Every other profile keeps its own copy of each skill, so a pristine original is usually still on disk:

```bash
find ~/.hermes -name '<file>' -not -path '*/cache/*' | xargs md5 -q    # hash then path, one per line
```

Take the copy whose hash matches the pre-edit value (or the one that differs from the live file), `cp` it back, and assert the live hash equals it. Recording the pristine hash *before* the first edit of a production file is what makes this a one-liner — do it even when the card claims it made its own backup.

## 「卡已 done 但 dispatcher 仍重派」竞态 — 收到"崩溃/放弃"通知先查卡状态 (2026-11-08 实测)

**症状**：卡片通知说「任务已交付评审」或「已放弃（重试次数耗尽），崩溃，dispatcher 将重试」，
但你上一轮**已经** `kanban_complete` 过这张卡了。两条通知时间上相邻、内容互相矛盾。

**实测时间线**（Q13 卡 `t_7e06901a`）：
```
run 700  crashed   22:47 → 23:25   WS 断开 (code=1013) → EOFError → worker_lost
run 705  review    23:25 → 00:24   worker 真正干活并交付 → 发起方 complete
run 706  crashed   00:24 → 00:24   dispatcher 重派，15 秒即崩（会话已收尾）
run 707  completed 00:33            发起方的 complete 落库
```
run 706 的 `error` 里最后输出是**已在 run 705 交付过的报告内容** —— 说明它是在重复交已被接收的活。

**根因**：worker 崩溃 → dispatcher 重派 → 但**卡已经进入终态**，重派的 worker 拿到一个没有未完成工作的卡，
几分钟内再次失败退出，于是产生「崩溃」通知。**通知描述的是 run，不是卡**。

**处置顺序（收到此类通知的第一动作，不是查生产数据）**：

1. **先查卡状态**（不是先信通知）：
   ```bash
   sqlite3 ~/.hermes/kanban.db "SELECT id,status,length(coalesce(result,'')) FROM tasks WHERE id='<id>';"
   sqlite3 ~/.hermes/kanban.db "SELECT id,status,outcome,started_at,ended_at,substr(coalesce(error,''),1,150) FROM task_runs WHERE task_id='<id>' ORDER BY id;"
   ```
   卡 `status='done'` 且 `result` 非空 ⇒ **竞态通知，无需再处理**。
2. **看板全局扫一遍**：`SELECT id,status FROM tasks WHERE status IN ('running','ready','todo','blocked','review','scheduled')` → 应为 0 活跃。
   全库同类竞态计数：`JOIN tasks ... WHERE r.status='crashed' AND t.status='done'`。
3. **仍要验生产未被重派 worker 碰过**（重派会重放写操作）：
   - 目标文件 `mtime` 晚于最后一个**有效** run 的结束时间 ⇒ 有嫌疑；
   - 表行数 + 关键不变量复查（如 `<margin_table>` 行数、不完整日计数）；
   - DB 看 `stock_data.db-wal` 是否已归 0（已 checkpoint = 无未落盘写入）。
4. **不要重派、不要重建卡**。卡已 done，重建会产生重复执行。

**教训**：通知里的「崩溃 / 已放弃 / dispatcher 将重试」是 **run 层面的状态**，不等于**卡层面未完成**。
「已交付评审」与「已崩溃」同时出现时，以 `tasks.status` 为准。

## A finished worker that never finishes the card

Symptom: the card is still `running` but the work looks done — report present in the workspace, `attachments/<task_id>/` **empty**, worker log silent for >10 min, worker CPU ~0. Tail the log: a repeating `⚠️ Response truncated (finish_reason='length')` beside the same intent sentence ("I should attach the report and complete it") means the model cannot emit its final tool calls — it overflows the output cap mid-thought every turn and never reaches `kanban_attach`/`kanban_complete`.

```bash
kill -TERM <worker_pid>
hermes kanban attach <task_id> <workspace>/<report>.md     # once per deliverable
hermes kanban complete <task_id> --summary "<what was produced — verdict is the WORKER'S SELF-REPORT and still needs independent re-verification>"
```

Use the CLI for this, not the tools: `kanban_attach` accepts inline base64 only, so pushing a multi-KB report through it burns tokens for nothing.

**Completing over a dead worker's claim may need `--force`.** If the killed worker is still a **zombie** (`ps -p <pid> -o stat=` → `Z`) the claim still reads as live and `hermes kanban complete` refuses:

> cannot complete <id>: a live worker is running it. Wait for the worker, `hermes kanban reclaim <id>` to release it, or re-run with `--force` to close its run and complete anyway.

Re-run with `--force`. The gateway dispatcher also reaps zombies on its own tick (`kanban dispatcher: reaped 1 zombie worker(s), pids=[…]`), after which a plain `complete` goes through — but `--force` is the deterministic path right after a kill, so do not wait on the reaper.

**Attach before you complete — the workspace can be gone right after.** Completing a card drops its `scratch` workspace (measured: `~/.hermes/kanban/workspaces/<task_id>/` no longer existed seconds after `hermes kanban complete`, while `~/.hermes/kanban/attachments/<task_id>/` survived). A takeover that completes first and then goes looking for the report has nothing left to attach, and that report was the only copy. Same order for a normal worker run: `write_file` → `kanban_attach` → `kanban_complete`.

Prevention is card-authoring: tell the worker to **keep its final message short** (verdict + attachment pointers; report body in the file only). A card that asks for 分点【结论】【证据】【判定】 output invites the worker to restate the whole report in its last turn — exactly what trips the cap.

## Backfilling `result` for already-archived cards (direct DB)

`hermes kanban edit <id> --result "…"` works only on **`done`** cards; on an `archived` card it refuses with `cannot edit … (--result used on a task that is not done)`. Making the whole board readable therefore means writing the DB directly — safely:

```python
import sqlite3, json, hashlib, os
k = sqlite3.connect(os.path.expanduser("~/.hermes/kanban.db"))
cols = [d[1] for d in k.execute("PRAGMA table_info(tasks)")]
# 1) full-table snapshot + fingerprint BEFORE the first write = the rollback artifact
snap = [{c: v for c, v in zip(cols, r) if c != "body"} for r in k.execute("SELECT * FROM tasks")]
fp = hashlib.md5(json.dumps([(d["id"], d.get("status"), d.get("result") or "") for d in snap], ensure_ascii=False).encode()).hexdigest()
# 2) one transaction, empty rows only, `result` column only
cur = k.cursor(); cur.execute("BEGIN")
for tid, txt in plan.items():
    cur.execute("UPDATE tasks SET result=? WHERE id=? AND COALESCE(result,'')=''", (txt, tid))
k.commit()
# 3) then prove non-destructiveness (see the rules below)
```

Rules measured on a 296-card backfill:

- **Source the text, never invent it.** Priority: card comment → attachment report (its verdict lines) → honest placeholder `[历史卡·无留存产物] title / assignee / status — no artifact retained`. A placeholder costs the reader nothing; a fabricated summary poisons the board for every later reader.
- **A batch loop of CLI calls fails silently — count rows, not calls.** The same loop reported "27 backfilled" while every call had been refused (exit codes never checked). Assert the **before/after non-empty count** and read one card back with `hermes kanban show <id>` before reporting.
- **Prove you touched one column.** Row-diff the whole `tasks` table before vs after and assert the only changed column is `result`; report that assertion as the acceptance evidence.
- The backfill is cosmetic on its own: the durable fix is on the authoring side (workers must write `result` at completion — see SKILL.md 「收尾必做」).

## 受阻巡检：余额耗尽事故复盘（2026-10-31）

事故：厂商余额耗尽，看板累计 87 次 rate_limited，4.5 小时无人发现（事后从 `task_events` 取证）。operator 巡检与 worker 收尾都按本节执行。

### 三个根因（均已实测）

1. **巡检只查终态卡**：失败期的卡状态恒为 `running`（worker 进程活着，只是每回合被 402 打断）——「只查 done/archived」的巡检天然漏掉它，必须覆盖 `running` 且心跳超时的卡。
2. **blocked 被当「完成」汇报**：block 是状态不是结局，汇报口径必须分开「完成」与「受阻」。
3. **402 原文只在 `task_events.worker_result`**，`task_runs.summary/error` 里没有（实测同库只读查询：`worker_result` 含 '402' 共 87 条，`task_runs` 0 条）——只扫 runs 表等于全盲。

### 修法：同脚本双通道巡检

- 同一脚本同时报「完成通道」与「受阻通道」；受阻不等终态，超时即报。
- 余额识别扫**两源**：`task_runs.summary/error` **加上** `task_events` 中 `kind='worker_result'` 的 payload。
- 关键词必须具体：`insufficient balance` / `billing or credits exhausted` / `http 402` / `error code: 402`；裸 `quota`/`balance` 会把限流误判成余额（`quota wall` 是限流非余额）。源码侧权威表：`agent/error_classifier.py:104` 的 `_BILLING_PATTERNS`；歧义词 `_BILLING_AMBIGUOUS_PATTERNS`（额度不足/配额不足/用量已达上限）判定必须排在限流信号之后，永不反超。
- 同一事件按指纹去重，但**状态恶化即重报**（如从「限流」恶化为「连 orchestrator 也起不来」）。

### worker 收尾三纪律（保证失败期可观测）

1. **分批落盘**：长任务每完成一段就写文件，不攒到最后一次性输出；
2. **定期进度自检**：给常驻目标挂 `/goal gate add` 硬门，回合边界强制核对进度；
3. **先手写附件目录再 attach**：先确认 `attachments/<task_id>/` 可写、文件已落，再调 attach。

## 配额墙期间的卡片状态：2026-11-02 实测已变（requeue 而非卡住）

2026-10-31 事故时失败期的卡状态恒为 `running`（worker 进程活着，每回合被 402 打断）→ 巡检靠「`running` 且心跳超时」才发现。**2026-11-02 实测该行为已变**（MiniMax Token Plan 额度耗尽，HTTP 429 code 2056）：

- dispatcher 把卡**退回 `ready`**，`task_runs.outcome=rate_limited`，`last_failure_error` 记 `pid <pid> exited rate-limited (quota wall) — requeued without counting a failure`，`consecutive_failures` 保持 **0**（不误烧 `failure_limit`）。
- 额度一恢复，卡被重新领取**从头重跑** → 已落盘的改动会被**重放**（重复插入段落 / 表格行）。幂等风险由卡片作者承担，dispatcher 不管。
- 新增错误码/文案：`anthropic.RateLimitError` + `HTTP 429` + body `{'type':'error','error':{'type':'rate_limit_error','message':'已达到 Token Plan 用量上限：请升级 Token Plan 套餐或购买积分补充用量。 (2056)'}}` → 巡检关键词要认 `2056` 与「已达到 Token Plan 用量上限」。它是**限流**不是余额（`quota wall` 同理），别归进 402 余额通道。
- 巡检口径要跟着改：失败期的卡现在读作 **`ready`**（看着像新工作），不再只藏在 `running` 里 → 「只查 done/archived」和「只查 running+心跳超时」两种口径**都会漏掉它**。必须按 `last_failure_error` 含 `rate-limited` 或 `task_runs.outcome='rate_limited'` 单独扫。
- 厂商端点可能没有余额查询 API（MiniMax 的 anthropic 端点 `/v1/query/billing`、`/v1/billing`、`/v1/user/info` 全部 404）→ 「余额还够不够」只能靠错误码观测，**不能主动探测**。

### 配额墙恢复前的处置顺序

1. `hermes kanban block <card>` 停止重派——**但 block 不杀 worker**，要真停按上面「Blocking ≠ stopping」的 pid kill 顺序。
2. 快照该卡已落盘的改动（`git diff` / `ls -lt`）——恢复后会从头重跑。
3. 额度恢复后：逐张核对**重复写入风险**（同段落是否插了两次、表格行是否重复），再 unblock 串行尾卡。

## 秒退归因：崩溃全在 review lane，根因是 skill 缺失（2026-11-12 实测）

11 月的 worker 秒退中，**41/42（98%）根因是 worker 第一轮加载 skill 时抛 `ValueError: kanban_skills_unavailable`**（skill 缺失），owner 通道中断（code 130）仅 2 次、通道 EOF 1 次，约占 5%，**不是重点**。

### 决定性证据：run 时序

`review_requested → crashed → crashed → completed`（`session_kanban.py:48-49` 自动注入 `sdlc-review`）—— 崩溃全部落在 review lane。

### 两个归因陷阱（会让你得出发全错的结论）

1. **`managed worker failed` 是通用壳，不是原因。** `task_runs.error` 把这 41 条统一记为 `managed worker lost: managed_worker_failed`，并附一大段中文 last output，看起来像「跑完交回结果时失败」，实际是**第一轮加载 skill 就崩**。
2. **`Worker last output` 取自上一次成功 run**（`kanban_db_dispatch.py:1071-1074`），**不能**用来推断本次崩溃原因。

> 由此固定的判据：last output 只证明**上一次** run 成功过，与本次崩溃原因无关。

> 历史计数纠正：「45 次 crashed 全为 owner 通道类」与「owner 通道是 11 月分界原因」均已被上述实测推翻；「45 次 crashed 中 35 次是 skill 缺失」数法有误（skill 崩溃不进 `task_runs`）但方向正确。`worker_lost` 自 11-08 出现，实为 skill 崩溃的落库形态。

### 沙箱探针三坑

1. **软链 skills 会写穿原库** → 探针里必须**复制**而非软链。
2. **禁用名单只读 `config.yaml` 的 skills 段** → `.curator_suppressed` 不参与 build 判定。
3. **skill 常在类别目录下**（如 `a-share/code-review-checklist`）→ 压平目录会毁掉相对路径 load_name。

## Recovering a deliverable whose workspace was already GC'd

Reachable when `attachments/<task_id>/` is empty *and* the scratch workspace is gone. Each rung is cheap; take them in this order and keep everything you find:

1. **The worker log's diff/markdown preview** — `~/.hermes/kanban/logs/<task_id>.log` echoes the head of each file the worker wrote, so it yields a genuine partial (typically the first N lines).
2. **base64 blobs in that same log** — if the worker ran `base64 <report>` (a common workaround when an upload kept failing), the payload may be sitting in the log in full. Search for long `[A-Za-z0-9+/]{300,}` runs, decode the longest first, and confirm the result contains the report's own heading before trusting it.
3. **The worker's own profile store** — `~/.hermes/profiles/<worker>/state.db`, table `messages`. A file-body written with `write_file` lives in the tool-call payload, so search **all three** of `content`, `tool_calls`, and `api_content` for a distinctive string from the report; scope by session id once found. Highest-yield rung, but it can come back with only short *references* to the report rather than the body — check the length before concluding it is recovered.
4. `task_runs.summary` / `metadata` for that run.

Then **merge the remnants into one file and label the seams**: an earlier revision of a report often carries the full reasoning chain with a verdict that was later overturned. Header it explicitly (`段1 = <time> revision (superseded: its A2 verdict was refuted) / 段2 = recovered from the log`) and say so in the card's `result` — otherwise the next reader quotes the superseded verdict as the conclusion. Copy the merged file somewhere durable and attach it via `hermes kanban attach`; never leave the only copy in a scratch workspace.
