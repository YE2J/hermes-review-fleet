---
name: agent-claim-verification
description: "Use when a worker reports work done — verify the claim."
version: 1.0.0
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [verification, kanban, multi-agent, evidence, handoff]
    related_skills: [kanban-worker, standard-task-lifecycle]
---

# Verifying Agent Claims

Every completion summary, handoff, review request, and MOA seat report is a **claim**, not evidence — it is written by the same process that may have failed. A claim is accepted only once the resource it names resolves in its store of record.

This skill covers the *recipes*: which command disproves which claim. For the review-lane verdict workflow see `sdlc-review`; for fan-out/routing see `kanban-orchestrator`. For the ordered gate list a parent runs when merging N worker pieces into one artifact (including the overlap/overflow/silent-glyph probes and stale-log traps) see `references/assembled-artifact-integration-checks.md`. For a **rewritten document/spec** claimed to have "fixed all N issues", the line-map + residual-scan recipe (plus the three rewrite-specific defect classes) is in `references/document-rewrite-verification.md`. For **building the probe that decides a verdict** — cross-module enum comparison, loading `.bak` snapshots, runtime-generated credentials, synthetic exception shape, and attributing a change to the right batch in a multi-batch sequence — see `references/probe-construction-pitfalls.md`.

## When to apply

- A worker/child completes and its summary names side effects ("job created", "file written", "rows inserted", "card created").
- A handoff or review request asserts tests ran, files changed, or resources exist.
- A MOA reference seat narrates tool use ("I already ran X", "I created Y").
- You are about to repeat any of the above to the user as fact.

## Core rule

**A claim is a string; the store of record is the fact.** "Created job: `b0950dde74b5`" is satisfied by the *text* whether or not that job exists. Never relay a side-effect claim you have not resolved yourself, and never let a summary's confident phrasing substitute for the lookup.

## Recipes by claim type

| Claim | Store of record | Check |
|---|---|---|
| cron job created | `~/.hermes/cron/jobs.json` (+ `hermes cron list`) | job count before vs after; whether the claimed id appears at all |
| job ran / dry-run passed | `~/.hermes/cron/executions.db` + `~/.hermes/cron/output/<job_id>/` **+ the produced artifact** | a row for that job_id **and the produced-unit count**. Exit code and a success banner are the wrong instrument whenever the deliverable is countable: a wrapper that fails all N units and still prints `✅ 完成 (exit=0)` is a recurring shape, so assert rows/records/files produced (`MAX(date)`, `COUNT(*)`, output size), not `rc` |
| file written / script installed | filesystem | `ls -l` (mtime) + `md5`; check the path the runtime will actually load, not the path claimed |
| DB rows written | the table itself | re-derive with `COUNT(*)` / `MAX(col)` — never reuse the number the worker quoted |
| card created / linked | kanban (`~/.hermes/kanban.db`) | `kanban_show` / `kanban_list`; the worker's own narrative + structured evidence lives in `task_runs` (`select summary, metadata from task_runs where task_id='<id>'`) — the table is **`task_runs`**; `runs` does not exist |
| "I left a comment / notified the parent / suggested a hand-off" | `task_comments` | `select count(*) from task_comments where task_id='<id>'`. A metadata string like "已留 comment 建议处置" is routinely false: the defect it describes can be real while the notification never landed. Re-check every "已通知 / 已留痕" self-report against the table, then do the missing step or record that it was never done |
| "job/flag/resource does **not** exist" | the resource's **owning scope**, not the reporter's | re-run the lookup under the scope that owns it (`-p default` for cron jobs and main-profile config) before accepting the absence |
| "production script untouched" | filesystem | `md5` + mtime of each named copy, plus a content check for the thing that was supposed to stay absent (e.g. `grep -c "sys.exit"` still 0) |
| "pure addition — no existing check was weakened" | the artifact's own output | run the **pre-change** and **post-change** artifact over the **same fixture** and unified-diff the two output line lists: only-additions (`+` and zero `-`) is the proof. More lines than before does not mean nothing was removed |
| "pure addition — no existing code was touched" (source-level) | the VCS working tree | `git diff --stat`: **N insertions and 0 deletions**, together with `git status --porcelain` listing **exactly** the declared files and `git rev-parse --short HEAD` unchanged. Insertion-only is the structural proof that no guard, constant, or branch was rewritten in passing — it catches "while I was in there" collateral edits that a behavioural test on one path never exercises. A non-zero deletion count means a "pure addition" claim needs re-reading |
| "deliverable attached to the card" | the attachment entity | check **size** (and hash), not existence. Large artifacts pushed inline as base64 can be silently truncated to a handful of bytes; "the file is there" is not "the file is intact" |
| MOA seat "I ran tool X" | the artifact X would have produced | seats frequently have no tools at all — treat narrative attribution as unverifiable even when the *content* is usable |
| agent self-reports its runtime identity ("我现在是 qwen3.7-plus") | that profile's own `state.db` (`sessions.model`, `session_model_usage`, `sessions.model_config.gateway_runtime`) plus its `config.yaml` `model.default` | the main `~/.hermes/state.db` holds only the default profile's sessions, so a worker's model never appears there — read the worker's own profile db. `session_model_usage` gives the per-call billing model; `gateway_runtime.fallback_active=false` proves the configured model actually served the call instead of a fallback |
| agent self-reports its runtime identity ("我现在是 qwen3.7-plus") | that profile's own `state.db` (`sessions.model`, `session_model_usage`, `sessions.model_config.gateway_runtime`) plus its `config.yaml` `model.default` | the main `~/.hermes/state.db` holds only the default profile's sessions, so a worker's model never appears there — read the worker's own profile db. `session_model_usage` gives the per-call billing model; `gateway_runtime.fallback_active=false` proves the configured model actually served the call instead of a fallback |
| deliverable cites evidence by line/path ("L639", "见表 2") | the cited source file | open a **sample** of the cited line numbers and read them. A plausible-looking citation scheme is cheap to fabricate and only reading the cited line catches it; a spot-check that matches (16/16 in one pass) is what makes the rest of the report safe to relay |
| "我按你的意见改好了，N 条全部修复" (rewritten doc/spec) | the **rewritten document itself** | map every claimed fix to a **line number in the new version** (grep the new wording — one claim, one line); then residual-scan the **old phrasing** (0 hits = removal proven; hits only in the archived/`.bak` copy = pass); then check the three rewrite-specific classes the author never self-checks: worked example decoupled from the definition tables, cross-reference rot after renumbering, terms introduced but never defined. Recipe: `references/document-rewrite-verification.md`. **Two cross-document checks the rewrite cannot satisfy inside its own file**: (a) residual-scan the OLD phrasing across the whole document SET — a stale sentence in a *sibling* doc (rules vs PRD vs worked example vs appendix) is a separate finding to file, never waved off as out of scope; (b) compare **identifier schemes**: two docs numbering the same cases differently (same `TC-27` meaning different scenarios) makes acceptance unverifiable — require an explicit mapping table or a ruling on which document owns the numbers before accepting either |
| "every unit passed its own checker" (fan-out of N pieces to be assembled into one artifact) | the **assembled** artifact | build the assembly and run integration checks no unit can produce: unit count/ordering, each unit present in the output, cross-boundary collisions, overflow, and the build log's warning count == 0. Unit-level green is **not compositional** — see below |
| "N units assembled" (titles/anchors all present and ordered, zero warnings) | the **units' own sources** | presence is not completeness: compare a per-unit **content-block count** in the assembled source against the unit's source, and for multi-part units an **area ratio** of the full render vs a first-part-only render. Truncating extraction (e.g. a non-greedy match over repeated blocks) drops all but the first part while every other gate stays green |
| "the build succeeded / this is the new artifact" | the output file itself | hash the output **before and after** the build: an unchanged hash means the build failed and the previous artifact is still in place — every number you then measure belongs to the previous version. Confirm with the fresh log (`grep "^!" <build>.log`) |
| "the gate/audit passed" | the checker's **own classification counts** | re-run it and count **judged vs skipped/undecided** inputs. A PASS over 2 judged out of 47 is coverage of 2, not of 47 — publish the undecided count beside the verdict |

## Runtime identity is a claim too

An agent asked "what model are you?" answers from whatever sits in its context — a stale memory line, an old SOUL.md, a cached answer. The runtime fact lives in two places per profile, and both can disagree with the answer:

```bash
# configured — parse with a YAML parser (macOS grep/awk have no \s)
python3 - <<'PY'
import yaml, os
p = os.path.expanduser("~/.hermes/profiles/<worker>/config.yaml")
print(yaml.safe_load(open(p))["model"])
PY

# actually billed — read-only (state.db is multi-hundred-MB, never copy it)
python3 - <<'PY'
import sqlite3, os
db = os.path.expanduser("~/.hermes/profiles/<worker>/state.db")
c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
for r in c.execute("select session_id, model, billing_provider, api_call_count "
                   "from session_model_usage order by last_seen desc limit 5"):
    print(r)
row = c.execute("select model, model_config from sessions "
                "order by last_activity_at desc limit 1").fetchone()
print("latest session:", row[0], "| fallback_active:",
      "fallback_active" in (row[1] or "") and "true" in row[1])
PY
```

Rules that fall out of this:

- **A group-chat transcript cannot establish which model answered.** The shared room log (`hosted_room_events` in the main db) stores message text and the actor's profile id but no model field — the model lives in that profile's own db. Verify per profile.
- **Read `session_model_usage` (per call), not only `sessions.model` (per session)**: the session column is what was configured at start, while usage rows record what each call was billed to; a fallback swap shows up as a *different* model on the usage row.
- **`fallback_active` decides the reading**: `true` means the configured model was unavailable and another one served the reply; `false` means the configured model served it. An agent quoting an old model id may simply be quoting a stale memory line while actually running the current one — and the reverse (quoting the right id while running a fallback) is just as possible.
- **Never grep a profile directory for the model id.** The provider catalogues under `~/.hermes/profiles/<name>/` (`provider_models_cache.json`, `models_dev_cache.json`, `endpoint_model_metadata.json`) are multi-MB lists of every model the endpoint ever offered; a recursive grep pulls megabytes of irrelevant JSON into context and its hits are catalogue entries, not the active configuration. Scope the search to `config.yaml` / `.env`, or read them with a parser.
- **macOS `awk` silently fails on `\s`**: POSIX ERE has no `\s`, so `awk '/^\s+/'` matches nothing — measured: a config scan that returned empty for every profile and read as "none of them configured a model". Use a YAML parser instead of pattern-matching the file; where a parser is unavailable, match literal spaces (`/^[ ]+/`) not `\s`.

## Runtime identity is a claim too

An agent asked "what model are you?" answers from whatever sits in its context — a stale memory line, an old SOUL.md, a cached answer. The runtime fact lives in two places per profile, and both can disagree with the answer:

```bash
# configured — parse with a YAML parser (macOS grep/awk have no \s)
python3 - <<'PY'
import yaml, os
p = os.path.expanduser("~/.hermes/profiles/<worker>/config.yaml")
print(yaml.safe_load(open(p))["model"])
PY

# actually billed — read-only (state.db is multi-hundred-MB, never copy it)
python3 - <<'PY'
import sqlite3, os
db = os.path.expanduser("~/.hermes/profiles/<worker>/state.db")
c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
for r in c.execute("select session_id, model, billing_provider, api_call_count "
                   "from session_model_usage order by last_seen desc limit 5"):
    print(r)
row = c.execute("select model, model_config from sessions "
                "order by last_activity_at desc limit 1").fetchone()
print("latest session:", row[0], "| fallback_active:",
      "fallback_active" in (row[1] or "") and "true" in row[1])
PY
```

Rules that fall out of this:

- **A group-chat transcript cannot establish which model answered.** The shared room log (`hosted_room_events` in the main db) stores message text and the actor's profile id but no model field — the model lives in that profile's own db. Verify per profile.
- **Read `session_model_usage` (per call), not only `sessions.model` (per session)**: the session column is what was configured at start, while usage rows record what each call was billed to; a fallback swap shows up as a *different* model on the usage row.
- **`fallback_active` decides the reading**: `true` means the configured model was unavailable and another one served the reply; `false` means the configured model served it. An agent quoting an old model id may simply be quoting a stale memory line while actually running the current one — and the reverse (quoting the right id while running a fallback) is just as possible.
- **Never grep a profile directory for the model id.** The provider catalogues under `~/.hermes/profiles/<name>/` (`provider_models_cache.json`, `models_dev_cache.json`, `endpoint_model_metadata.json`) are multi-MB lists of every model the endpoint ever offered; a recursive grep pulls megabytes of irrelevant JSON into context and its hits are catalogue entries, not the active configuration. Scope the search to `config.yaml` / `.env`, or read them with a parser.
- **macOS text tools silently fail on `\s`**: `grep -E '\s'` and `awk '/\s+/'` match nothing (POSIX ERE has no `\s`), which reads as "this profile has no model configured". Parse the YAML instead of pattern-matching it.

## The tell: the claimed identifier resolves nowhere

Fabrication is easiest to detect when the report names a concrete id. Search the resource's own directory for it:

```bash
grep -rl "<claimed-id>" ~/.hermes/cron/    # scope to the resource dir
```

Empty result plus no execution row plus no output directory = the step did not happen. **Scope that grep to the resource directory**: grepping a home that holds multi-hundred-MB SQLite files (`state.db` and friends) blocks for minutes and returns nothing useful — measured: a 180 s timeout with no output.

## Verify your instrument before you trust its verdict

A failing fixture is **not** a finding until the fixture itself satisfies the precondition. A large share of false findings comes from the probe rather than the artifact: a "positive" fixture that was never brought into the compliant state returns exactly the same failure the artifact emits for a real violation, and escalating that sends the owner hunting a bug that does not exist.

Before escalating any FAIL:

1. Re-read the fixture's **own setup** line by line and confirm every precondition the artifact tests for is actually met — permissions of *each* path in the chain (not just the leaf), files the checker requires, the env var it reads.
2. Attribute the exit code to the **right** line. A bare non-zero rc says nothing when unrelated prerequisites are missing; a checker's fixture base dir frequently cannot satisfy the unrelated layers at all, so rc=1 there is expected. Quote the specific failing line, or mark the item ⚠️ unverified. And read the code itself correctly: **never take `$?` after a pipe** — `bash check.sh | tail -3; echo $?` reports `tail`'s status, so a failing check reads as success (measured: a false `rc=0` on a guard whose real status was 1, printed three lines under its own FAIL list). Redirect to a file and read `$?` on the very next statement.
3. Only then decide whether the artifact is wrong.

Corollary for container-style checks: **validating the container does not validate the contents.** A parent directory being hardened tells you nothing about its children (they may still be world-readable), so a check that inspects only the parent reports OK while the exposure remains — i.e. it is a no-op dressed as a green light. When auditing such a check, always test it against a fixture where the *child* is the violated element.

The reverse direction is a severity error of your own: **a loose child mode is not an exposure until every ancestor is traversable.** Relaying `-rw-r--r--` as "any local user can read it" while `~/.hermes` (700) and the parent (750) sit above it overstates a live leak that does not exist, and the claim has to be retracted in front of the user. Walk the whole chain (`stat -f '%Sp'` on each ancestor, or `namei -l <path>`) before grading the finding, and report it as what it is — a defence-in-depth violation whose residual risk is a **copy** escaping the protected tree (into a repo, a sync, an archive, a chat upload), not a live exposure. Fix the mode anyway (the copies are real, and they carry `.env`-class files), but grade it correctly; re-check the same chain before any "credential leaked" claim.

### Reading the instrument's output is its own skill

A correct command can still yield the wrong number. Four shapes, each of which produced a wrong verdict in practice:

- **Prefer the structured output over the pretty-printer.** `pandoc -t native` wraps `Header` onto its own line, so `grep -c '^Header'` returns `0` on a file with 88 real headings — and "0 headings" reads as "the structure is broken", not as "the grep is wrong". Use the tool's machine mode and parse it: `pandoc -t json` and count `"t":"Header"`, a CLI `--json` flag, or the library's own parser. Same rule for any "count the elements" assertion.
- **One metric flag at a time.** BSD `wc -m -c <file>` prints a single number (`-c` wins), so a character-count assertion silently reads bytes — 65,372 chars came back as 71,713 and was briefly reported as a 6.3k blow-up. When the number **is** the assertion, run each flag as its own command and label the output.
- **Read the whole artifact before judging its structure — especially the end.** An excerpt inverts verdicts. Inspecting only the first ~900 chars of a patch's `new_string` showed "the section heading is gone"; its tail appended that heading back verbatim, so the real operation was a clean prepend and the proposed "fix" would have been the damage. Anchor-based edits routinely restore the anchor at the end: check both ends, or `grep` the anchor inside the new text.
- **Grep for the knob's real name instead of guessing it.** A guessed env var or flag silently falls back to the default, which then *confirms the wrong hypothesis*. Passing `SKILL_SOURCE_FILE` where the script reads `SKILL_SIZE_LIMIT_SRC` left the gate printing its built-in 100,000 — reading as "the value is hardcoded", while the mechanism was fine. `grep -n 'environ\|getenv' <script>` costs one call and settles it.
- **Confirm the comparison artifact actually exists.** A non-zero `cmp`/`diff` is read as "changed", but it is also what you get when one side does not exist. Comparing the live file against a `.bak` that lived one directory over reported "the file was modified" while its sha256 had not moved at all — the sha was the real evidence. `ls` both operands (or test readability) before interpreting a difference.

### Reading the instrument's output is its own skill

A correct command can still yield the wrong number. Four shapes, each of which produced a wrong verdict in practice:

- **Prefer the structured output over the pretty-printer.** `pandoc -t native` wraps `Header` onto its own line, so `grep -c '^Header'` returns `0` on a file with 88 real headings — and "0 headings" reads as "the structure is broken", not as "the grep is wrong". Use the tool's machine mode and parse it: `pandoc -t json` and count `"t":"Header"`, a CLI `--json` flag, or the library's own parser. Same rule for any "count the elements" assertion.
- **One metric flag at a time.** BSD `wc -m -c <file>` prints a single number (`-c` wins), so a character-count assertion silently reads bytes — 65,372 chars came back as 71,713 and was briefly reported as a 6.3k blow-up. When the number **is** the assertion, run each flag as its own command and label the output.
- **Read the whole artifact before judging its structure — especially the end.** An excerpt inverts verdicts. Inspecting only the first ~900 chars of a patch's `new_string` showed "the section heading is gone"; its tail appended that heading back verbatim, so the real operation was a clean prepend and the proposed "fix" would have been the damage. Anchor-based edits routinely restore the anchor at the end: check both ends, or `grep` the anchor inside the new text.
- **Grep for the knob's real name instead of guessing it.** A guessed env var or flag silently falls back to the default, which then *confirms the wrong hypothesis*. Passing `SKILL_SOURCE_FILE` where the script reads `SKILL_SIZE_LIMIT_SRC` left the gate printing its built-in 100,000 — reading as "the value is hardcoded", while the mechanism was fine. `grep -n 'environ\|getenv' <script>` costs one call and settles it.
- **Confirm the comparison artifact actually exists.** A non-zero `cmp`/`diff` is read as "changed", but it is also what you get when one side does not exist. Comparing the live file against a `.bak` that lived one directory over reported "the file was modified" while its sha256 had not moved at all — the sha was the real evidence. `ls` both operands (or test readability) before interpreting a difference.

**Read what a red criterion is red *with*.** A criterion can fail cleanly (`rc=1` — the intended "not satisfied") or fail by erroring (`rc=2`, a shell/type error). Both read as "not green", but the erroring form is a latent fragility that will misfire on real inputs too: an aggregate over zero rows is NULL, so `[ "" -gt 0 ]` aborts with `integer expression expected` instead of returning false. Wrap aggregates (`IFNULL(SUM(...),0)`) and, when you record a counterexample, record **which of the two** it produced — "it went red" is much weaker evidence than "it returned false for the stated reason".

### Coverage is part of the verdict

A checker's verdict is only about the inputs it actually classified. Before relaying a PASS, re-run the checker and count how many inputs it **judged** versus **skipped or could not decide**, then publish both numbers. A gate that fails to recognise the real input formats falls into its own "nothing to check here" branch and reports green while auditing almost nothing — the most dangerous shape, because that green is indistinguishable from real coverage.

- Make "could not decide" a **separate, visible state**, never folded into a benign "skipped" bucket. A neutral skip label is exactly how a majority blind spot hides.
- Auditing both rates is the standard: **false positives and false negatives**. A measured false-positive rate of 0% is fully compatible with a majority false-negative rate, and only the first is usually measured.
- Cheapest false-negative detector: **feed the checker its own artifact** — the file documenting the task that built it. Whatever state that lands in (rather than PASS) is the bug to chase first.

**Never let the writer run the judge step.** An audit step placed inside the same run as the work it audits is structurally green: same agent, same pass, its own output satisfies its own criterion. Split it into an independent job and schedule it **after** the producer's write so it never reads a half-finished artifact.

Depth — judge-source selection, field anchoring, state design, window/cutover choice, self-reference test recipe, and the post-launch red lines: `references/audit-criteria-design.md`.

## Snapshot the registry before an approved change

Copy the registry file before executing an approved mutation, then compare **id sets** afterward — not file size and not mtime. A registry that also records last-run timestamps gets rewritten (size/mtime move) by unrelated activity while gaining no entries:

```python
import json, os
def ids(p):
    d = json.load(open(os.path.expanduser(p)))
    j = d if isinstance(d, list) else d.get("jobs", d)
    return {x.get("id") for x in j}
b = "~/.hermes/cron/jobs.json.bak_<stamp>"
print("backup-only: ", ids(b) - ids("~/.hermes/cron/jobs.json"))
print("current-only:", ids("~/.hermes/cron/jobs.json") - ids(b))
```

Identical sets across the window in which the change was reported = nothing was created.

## Claims of absence are scope errors before they are findings

The recipes above resolve a claimed identifier. The inverse claim — "this does not exist / was never registered / was never configured" — fails for a different reason and is **the more expensive one to accept**, because it reads as diligence and gets escalated as a P0.

Stores are frequently partitioned per profile. A worker runs inside its own profile, where a per-profile store legitimately looks empty:

- `cron list` shows **only** the current profile's jobs → a job living in `default` yields `No scheduled jobs`.
- `config get <key>` returns empty/default for keys set only on the main profile.

So a reviewer's "the safeguard was never installed" is usually a **viewing error**, not a defect. Procedure:

1. Ask *whose* store the claim is about, and re-run the lookup in that scope (`hermes -p default cron list`; read the owning `jobs.json` directly).
2. Only if it is absent there too, treat it as a finding.
3. When you do relay a refuted claim, relay it **as a rejected claim with the evidence that refuted it** — never silently drop it (the reviewer will raise it again) and never pass it through as fact.
4. **Refuting a positive claim is the same family of scope error.** When the claimant named a concrete path, run your check at the path **as cited, verbatim** — one-level-apart look-alike directory names are the trap: a claim about `<home>/.curator_backups/blobs/` was "refuted" by inspecting `<home>/skills/.curator_backups/`, a different directory that legitimately lacked the payload. The false refutation cost a full review round plus a retraction staged in front of the user. If your lookup and the citation differ by even one path segment, you have not tested their claim yet.

Corollary for the cards you write: pre-declare these scope traps in the reviewer's instructions, so the false P0 is never produced. Cheap to state up front, expensive to arbitrate later.

## When your check disagrees with the claim, suspect your own instrument first

The claim under review is not the only thing that can be wrong — **your independent check is also a claim**, and it is the one you control. A disagreement between your number and the worker's is a two-sided finding until you have re-derived yours on the same basis. Two of the cheapest self-inflicted errors produce an implausible **zero**:

- **Cross-store key formats.** Two tables in the same database can store the same key in different shapes (`YYYYMMDD` strings vs `YYYY-MM-DD` strings). A semantically correct `JOIN`/`IN` across them matches nothing and returns `0` — with no error, no warning, and the same output a genuinely-empty result would produce. Measured: a count that was 230,549 rows came back `0`, and the near-miss was relaying that as "the worker's figure does not reproduce".
- **Basis and unit.** Counting a different population than the claimant (a different window, a per-row vs per-day grain, a currency unit, gross vs net) is the other common mismatch.
- **Your own search pattern.** Checking whether an earlier edit survived by grepping a hand-typed heading/label that is not verbatim what the file contains returns 0 hits — and 0 hits reads as "someone reverted my change", i.e. a false accusation aimed at the wrong writer. Grep a **short unique substring** instead, or re-read the region: remembered wording and file wording differ (the section title you recall vs the sentence actually drafted), and a single mistyped pattern is enough to manufacture a phantom incident.

Procedure before any "the worker is wrong" verdict:

1. **Re-derive your own query against the claimant's stated basis** — same table, same key shape, same window, same grain. Print the participating counts on both sides (rows under the raw key vs under the normalised key) so a format mismatch shows up as a number rather than a mystery.
2. **Only if the corrected query still disagrees** is it a finding about the claim. Then you have two independent numbers and a concrete difference to quote.
3. **If your own number was the bug, say so plainly and re-state the correct figure.** Name which number you got wrong and the mechanism (e.g. a key-format mismatch), then move on — a retraction you narrate is cheap; a retraction the user discovers later is not. Never let the corrected number enter the summary as if it had always been yours, and never quietly drop the wrong one.

Corollary: **an implausible exact `0` (or exactly the total, or exactly "all rows identical") from your own probe is a prompt to test the instrument, not a result.** Widen or denormalise the key, count the two sides separately, or re-run the same query restricted to a row you know exists — a query that cannot find a known-positive row is broken.

**Line adjacency in filtered output is not attribution.** Piping a checker's output through `grep` and reading the surviving lines attributes a detail line to whichever object happens to end up next to it — the lines belong to *different* objects and the pairing is an artifact of the filter. Measured: a keyword filter kept a `└─` detail line adjacent to the author's own file, which read as "my file landed in the undecided bucket"; the checker's per-object structured output (`--json`) showed it in the *expected* bucket. Rule: attribute status by re-reading the **per-object** record (a `--json` mode, a single-object query), never by proximity in filtered text; any conclusion drawn from a filtered view stays ⚠️ unverified until the object is re-read on its own.

## Recompute the baselines you supplied

When you hand a child the context it reasons from — counts, distributions, file sizes, schema facts — those numbers become the deliverable's assumptions, and the child may be the only thing that recomputes them. Two rules:

1. **State the counting basis, not just the number.** "31 papers" is ambiguous until you say which set is counted (batch membership by id list vs rows matching a date column); the two diverge whenever a stored date belongs to an adjacent batch. A distribution whose parts do not sum to the stated total is the tell that the basis was never pinned — and it is the reader's first reason to distrust the whole report.
2. **Treat a child's "given vs measured mismatch" as a claim to re-verify — neither truth nor noise.** Recompute both sides yourself, then correct your own side in the user-facing report explicitly. A silent fix leaves the user holding the wrong baseline; waving the mismatch through swaps one unverified figure for another.

3. **Pin the counting basis in the number itself, and repair it downstream if you got it wrong.** `grep -c '^|'` on a markdown table counts the header row and the `|---|` separator, so "23 data rows" was really 21 — and that wrong base had already been written into two dependent cards' acceptance criteria, where it would have failed correct work. Two habits: state the basis with the number ("21 data rows, header+separator excluded"), and when a base you supplied turns out wrong, push a correction into **every dependent card before it runs** (gated children auto-promote on one dispatcher tick) instead of letting them grade against it.

3. **Pin the counting basis in the number itself, and repair it downstream if you got it wrong.** `grep -c '^|'` on a markdown table counts the header row and the `|---|` separator, so "23 data rows" was really 21 — and that wrong base had already been written into two dependent cards' acceptance criteria, where it would have failed correct work. Two habits: state the basis with the number ("21 data rows, header+separator excluded"), and when a base you supplied turns out wrong, push a correction into **every dependent card before it runs** (gated children auto-promote on one dispatcher tick) instead of letting them grade against it.

A range derived from a sample is not the population range: label it as sampled or compute it over the whole set. Ranges and distributions get quoted downstream as fact.

## Unit-level pass is not compositional

When many workers each deliver a piece that the parent then assembles into one artifact, "my piece compiles/passes" is a claim about the **unit's own harness**, which is never the assembly's environment. The parent must re-run the unit checker itself **and** add a second, integration-only check; the two catch disjoint defect classes:

The defect classes this layer catches — build-environment differences, geometry/slot reflow, silent glyph loss, a single-document capacity ceiling, and truncating extraction in the merge step — are each written up with symptoms and fixes in `references/assembled-artifact-integration-checks.md` (§2 probes, §3 stale evidence, §5 capacity ceiling). Read it before assembling; the rules below assume it.

Rules for the parent:

1. Re-run each unit's checker yourself on the **unit artifacts** (never accept the child's quoted verdict), then run a distinct integration check on the assembled file. Include a check for **cross-boundary intrusion** (a unit's marks crossing another unit's title/caption) — it is the cheapest measurable signal of "content leaked into the wrong band", far more reliable than eyeballing a full page.
2. Count units in the assembled output (titles/anchors present and ordered) and compare to the expected N; "N files exist" and "N sections rendered" are different facts.
3. A defect that reproduces in the assembly but **not** in isolation is a layout/environment defect, not a bad unit. Measure each unit's natural size and adapt the **layout** (scale-to-fit, give the oversized unit its own full-width row) — do not patch the unit's content.
4. "Isolated reproduction is clean" is not a rebuttal. Re-measure at the assembled slot's actual dimensions; a repro at full page width proves nothing about the slot.
5. Harvest the integration layer's findings back into the unit-level checker as new gates (e.g. add an environment/source-level scan that fails a unit for the class of defect the assembly revealed) so the next wave cannot re-introduce it.
6. **Never edit a unit artifact while its wave is still running.** Files land before the wave completes and keep changing; wait for the wave-completion notice, then re-verify. "Present on disk" is not "that wave is done".
7. **Presence is not completeness.** "N units present and ordered" plus zero warnings is compatible with every unit having silently lost its inner parts. Gate completeness explicitly against the units' sources (element/block counts; area ratio for multi-part units). This is the check a green-looking assembly most often skips.
8. **Never relay acceptance numbers without proving the artifact is fresh.** A failed build leaves the previous output in place; hash before/after and read the fresh log's `^!` lines first. Reporting a full acceptance table measured on a stale artifact is the same defect as relaying a worker's unverified claim.

## Verify a CHANGED code path, not just a function you can call

Two failure modes bite when auditing a fix whose changed lines sit inside a function that cannot be called in isolation.

**The changed block may be unreachable without live credentials.** When the audited function internally resolves a provider client / opens a socket / reads a secret, mocking the whole chain is not a task — it is a rewrite of the code under test, and the mock drifts from it. Extract the **exact production source block** and execute it with a stub namespace instead: `inspect.getsource(fn)` → slice **by lines** → dedent by the minimum indentation of the non-blank lines → `exec(compile(block, "<name>", "exec"), ns)` with the block's free names injected. Slice by lines, never by `str.find` on a substring: that starts mid-line, drops the first line's indentation, and produces a misleading `IndentationError` that points at indentation rather than at the real cause. This executes production text, so it cannot drift; what it does **not** cover is the surrounding call chain — report that limit explicitly rather than calling the result end-to-end.

**The orchestrator must own the BEFORE state.** A post-change diff is only evidence if the pre-change side was captured by someone who did not also produce the change: if the executor supplies its own "before" table, a rewrite of the code before the capture is invisible. Capture the baseline yourself before dispatching the executor, then diff against it. When the executor independently captured the same baseline and it matches yours, that agreement is itself the strongest single piece of evidence in the batch — quote it, and quote the *cases* that agree, not just the count.

**Give N reviewers the same numbered criteria, not free-form briefs.** Seats given independent briefs return incomparable verdicts ("PASS" / "有条件放行" / "不可接受" / "要求修改"), and the synthesizer then spends its whole budget arbitrating wording instead of defects. Publish one list of numbered, checkable predicates (`KB-1` … `KB-n`), copy it **verbatim** into every review card body, and require each seat to report **per-KB verdict plus the command output that decided it**. Verdicts then become a table: which KB failed, in how many seats, on whose evidence. Numbering also makes the synthesizer's "no seat covered this" audit mechanical — an unnumbered question cannot be shown to be uncovered.

**A verdict must not rest on an unverified existence claim.** Seats routinely assert that a helper "exists and works" without testing it — a whole fix was written around a redaction function whose existence, signature, and `force=` semantics no seat had checked. Any seat's "X exists / X behaves as Y" claim that a verdict depends on gets **run by the synthesizer** before it enters the recommended fix. A seat's unverified assumption belongs in a "needs verification" bucket, never inside a fix instruction.

## Two residue traps when auditing a fix

1. **Exclude backups from residual-pattern greps.** A sweep for the old/banned form (`grep -rn "<old form>" <tree>`) also hits every `*.bak-*` / `*.orig` copy you deliberately kept, so the result reads as "leak still present" — and the reverse failure is worse: a fix is declared complete while a *second* live file still carries the same defect. Rule: grep, then split the hits into live files vs backups. Pass condition is "the only hits are backups"; N hits in `.bak` files is not a residue. When a residual lives in a *different* skill/file than the one under repair, that is a new finding — file it, do not wave it off as out of scope.
2. **A root cause that was never reproduced is a hypothesis, not the cause.** Reports routinely reach a plausible mechanism from configuration evidence alone while the failing behaviour stays unreproduced (the probe samples clean). Relay it as the *most likely* cause, keep the tests that would confirm it visible, and name the natural-run acceptance that will settle it — never let it enter the user-facing summary as "the cause". Give credit where due: if the change under audit also removes the suspected trigger, say so as an expected consequence, still pending the natural run.

## Prove it with the consumer's own code, not a re-derivation

When the claim is "the record is now readable by X", verifying means **importing X and calling its own parse function** — not re-implementing X's logic and watching your copy agree with itself.

- A hand-copied algorithm proves you can re-derive the row; it does not prove X sees it. Measured: a re-implementation of a ledger parser returned every row from a file whose damaged row was invisible to the real parser, because the real one filters on `line.startswith("| Q")` and the reused snippet filtered more loosely.
- A permissive matcher is not a pass either: the damaged row **matched** the looser regex yet yielded an empty id cell — "the row is present" and "the consumer reads the row" are different facts. Assert on the parsed **id list** matching the expected set, and on the consumer's own warning channel being silent.
- Expect a signature. Call the real function with the argument shape its source shows (a parser that takes the already-split `lines` list will raise `TypeError` on a path), and try the plausible shapes rather than reporting "cannot call it".

**A parameter that exists is not a parameter that acts.** Before crediting any config knob, function argument, or "mode" with the behaviour you observe, read the body that consumes it: retained-for-compatibility parameters and decorative args are inert, and an observed difference then gets attributed to a knob that does nothing. Measured: a metric documented as "window = 1 year, never change back to 3" came from a parameter the function **never reads** — the real control was the caller's fetch range, so changing the parameter had zero effect while changing the range had a large one. Cheap disproof: call it twice with different values of that argument and compare, or `grep -n '<param>' <file>` and check the name appears only in the signature/docstring. Corollary for the code you ship: put a comment on the *effective* switch, not on the inert one, or the next reader "fixes" the wrong line.

**A grep hit is not a consumer.** Before claiming "this code reads the deprecated column/field/table", read ±10 lines around each hit and classify it: real reader, writer, or **generator**. Hardcoded-proportion fixture builders and mock adapters name the same columns while reading nothing from the store. A wrong consumer list becomes a wrong fix scope — and if you already told the user, a claim you have to retract.

**Prove a substitution on the overlap window, and never infer a column's semantics from the newest data alone.** When a fix replaces column A with column B "because they mean the same thing", test on the window where **both** are populated — assert the identity that should hold and inspect the sign/magnitude distribution — because a pipeline cutover can give one column two meanings over time (gross amount before the cutover, net amount after). Measured: the newest date showed the substitute carrying negative values (net semantics) while the overlap window showed `net = buy − sell` holding 100% and the two columns matching 8.6% — the substitution was valid for new rows only, and any time series spanning the cutover would have been silently corrupted. When such a cutover is confirmed, the finding is bigger than the fix: record it where downstream consumers will look, with the cutover date, per-column before/after semantics, and an explicit ban on splicing across it. Assume the substitution is wrong until the overlap window says otherwise, and treat a single fresh date as the least reliable evidence about semantics.

**A "before/after" pair is itself a claim — check the two artifacts are actually on different sides.** A verifier who diffs two artifacts, sees no change, and concludes "the change never happened" is only right if one of them is post-change. Measured: an auditor compared two snapshots that were **both taken before** the mutation (identical md5 — the tell), and reported "0 rows changed, the backfill was never executed" for a backfill that had in fact rewritten 135 rows. Rules:

- The diff is evidence only when (a) the two inputs are **not** byte-identical and (b) at least one is provably post-change (its timestamp follows the mutation). Identical hashes across an alleged pair mean both were taken on the same side and the diff is vacuous.
- **Compare a pre-change snapshot against the LIVE store**, not against a second snapshot — the store is the only artifact guaranteed to be current.
- **An auditor's negative finding is an agent claim too.** "The change never happened / 0 rows changed" gets the same one-command cross-check (re-derive the delta against live) before you act on it — a false P0 costs more than a missed one. Relay it corrected, with the row-by-row evidence, and state which baseline the auditor should have used.
- **Producer side, so it cannot recur:** a mutation script's snapshots must be named by **phase and mode** (`..._snapshot_BEFORE_apply_<stamp>.csv`, `..._snapshot_AFTER_apply_<stamp>.csv`) and cover both sides of the script's own write. Naming every run's snapshot identically — including the one taken by a `--dry-run` guard — manufactures a plausible-looking before/after pair that is entirely one-sided.

**A backup is proven by matching the pre-change hash, not by differing from live.** "backup md5 ≠ live md5" is satisfied by any two different files, including two that are both post-change. Record the artifact's hash *before* the change and assert the backup equals **that** value; the rollback artifact is then known-good instead of merely present.

**A renamed or re-scoped criterion silently re-scores the thing it measures.** When a fix replaces a criterion, check what the new one actually tests against what the entry's problem is. Measured: a ledger row's criterion was migrated off a deprecated column and now tests *data presence*, while the tracked defect lives in *code* — so the gate goes green while the code path is still broken. Verify the fix, then say plainly which layer the green covers.

## Whose writes your verification plan covers

A per-card verification plan structurally covers the **workers'** writes and skips **yours**. When you (orchestrator/reviewer) also mutated production during the batch — a stop-bleed `UPDATE`, a backfill script, a comment/annotation cleanup — those changes have no verifier, and they are the ones with no review gate in front of them. Add an explicit card class for it: an independent profile re-derives your deltas against the live store, diffs against your named backups, and re-computes a sample of your values with the same functions you used. Measured: that card found a real defect in the producer side of a backfill (snapshots named so that a dry-run copy and the apply copy were byte-identical, which made an unrelated auditor's diff vacuous) — a defect no worker-facing card was positioned to see.

## Partial truth is the common shape

Fabrication usually does **not** replace the whole report — the early steps are real and only the final, hardest-to-reverse step is invented (the file was written but the job was never registered; the tests ran but the publish never happened). Verify **per step**, present a per-claim table, and separate the deliverable verdict from the process defect: the task may be substantively complete while its report is partly fabricated. Accepting or rejecting wholesale loses the distinction the user actually needs — which parts they can now rely on.

## Remediation: when to do the missing step yourself

Reviewers and orchestrators are told not to implement — that rule protects ownership, not a false board state. The narrow exception: when the missing step is **trivial, already user-approved, and leaving it undone leaves the task in a false `done` state**, do it yourself, keep the raw output, and record what you did on the card in a comment that names you as the verifier.

Then ask the diagnostic question the failure implies: if the command is correct and the step still never happened, the worker simply did not execute it. Confirm with a real run (`hermes cron create` returns rc=0 when genuinely executed) and report that, rather than assuming an environmental cause.

## Require verifiable evidence up front

Put this in the card's acceptance criteria rather than fixing it after the fact: **every step that creates an external resource must quote the raw output of a re-runnable read-back command** (`hermes cron list`, a query against `executions.db`, `ls`/`md5`). A quoted creation message is not enough — it only proves the command printed something.
