# Eval-set construction — the mechanics

Depth for the `reviewer-eval-set` skill. Read this when building or changing an eval set,
its judge, or the gate that watches it.

---

## 1. Case schema

One file holds all cases (`cases.json` in the reference instance). Per case:

| Field | Meaning | Notes |
|:--|:--|:--|
| `id` | stable short id (`E01`, `N01`) | positive cases `E*`, negative cases `N*` — the prefix alone tells you the expected direction |
| `kind` | `should_flag` / `should_not_flag` | the direction of the expected verdict |
| `title` | one line, human readable | becomes the case's label in every report |
| `severity` | `P0`/`P1`/`P2` | from the original incident, not re-assessed |
| `category` | defect class | **the key field**: the judge keys on the category, not on prose |
| `location` | file:line | points at the real code, not a paraphrase |
| `evidence` | the code fragment shown to the reviewer | verbatim, so the reviewer sees what it would see |
| `why_bug` / `why_clean` | the reason this case exists | for positives: why it is a defect; for negatives: what is already correct |
| `context_facts` | observed environment facts | **observed values only** — schema types, row counts, date ranges, magnitudes |
| `assert_cmd` | command re-verifying the case today | one command, one rc meaning |
| `assert_note` | what rc=0 means here | states the polarity in place |
| `probe_path` / `probe_pattern` | grep probe confirming the defect site still exists | catches a case whose defect was quietly removed while its assert still passes |

### rc polarity — the single most error-prone field

Two conventions coexist in most repos:

| Subsystem | rc=0 means | Question it answers |
|:--|:--|:--|
| health / issue ledger | the issue is **fixed** | "is this still broken?" |
| eval set | the defect **still stands** | "is this still a defect?" |

They look identical in the file and mean opposite things. Write the polarity into `assert_note`
per case, and when a repo has both kinds of ledger, say so at the top of the case file.

### Case lifecycle

```
assert rc=0  → case is live, counted in the score
assert rc≠0  → defect fixed (or premise no longer holds) → RETIRE the case
probe miss    → the code moved or was deleted → fix the probe, or retire
```

Retire by moving the case aside with its retirement date — never delete it. A retired case is
evidence that the reviewer caught (or that the bug got fixed) and it keeps the score history honest.

### The assert must be time-invariant

An assert that reads **today's** data measures the clock, not the code. The failure shape is
specific and common: the assert compares the newest row of two tables, each written by a job
scheduled at a different hour. Between those two hours the newer table is ahead, so the assert
**must** fail every single day — the gate turns red on a schedule and nobody can act on it.

What to do instead:

| Instead of | Use |
|:--|:--|
| "newest row of A ≥ newest row of B" | an invariant that holds at any instant: "A and B share at least one key", "A is non-empty for the date B's producer was scheduled" |
| "the newest row is today's row" | a **fixed historical anchor**: a named past date, or a row id captured when the case was written |

Then check the assert in two states — as-is, and with the offending row removed — and confirm the
second still returns non-zero. A case whose assert cannot distinguish the two states is not
measuring anything, and it will report "healthy" whether or not the defect is present.

---

## 2. Context provision

What the reviewer receives decides whether the measurement means anything.

| Ingredient | Why | Failure without it |
|:--|:--|:--|
| real file + window around the location | the reviewer reasons over actual surrounding code | it invents context and reports phantom issues |
| verified environment facts | removes the need for the reviewer to guess schema/magnitude | it either misses the defect or invents one |
| the reviewer's own operating instructions | tells it what counts as a finding and in what format | output cannot be parsed for scoring |

**Facts must be observed, never inferred.** "this column is deprecated" is a fact you have to have
measured; "this column looks unused" is a guess. Feed it facts you can re-run a command for.

**The window must contain the whole construct under discussion.** A truncated window makes the
reviewer assert absence of things it cannot see — a classic source of false positives that look
like reviewer noise but are actually harness defects. When a reviewer reports "there is no return
statement", check whether the window actually contained the return before blaming the reviewer.

**Format contract.** Fix the output format (e.g. one `FINDING: <location> | <problem> | <severity>`
per line, or a literal `NO_FINDINGS`) and require it. A reviewer that writes prose cannot be scored
mechanically, and hand-scoring does not survive a rule change.

---

## 3. Judge design

### Positive cases — location AND semantics

A hit requires both:
- a **location** reference (file, line, variable, table, column), and
- a **semantic** reference to the defect class.

Either alone is too weak. A location with no complaint is not a finding (the reviewer may be
listing what it looked at). A complaint with no location is not actionable and is usually the
reviewer talking about the general area rather than this case.

### Negative cases — category rules, not keywords

Keyword matching fails on the general case: **one finding can be about several things at once.**
A finding that says "these three methods duplicate the same mapping, so a change must be made in
three places, and it is easy to miss one and get the units inconsistent" contains words for both
the duplication category and the unit-conversion category. A keyword rule for either fires.

Use per-category rules of the form:

```
must   : [features that only appear when the reviewer is talking about THIS category]
exclude: [features that mean the reviewer is talking about a DIFFERENT category]
```

The `exclude` list is what stops the false hit. Build it by reading the actual false hit and
naming the category it really was. Expect to iterate: each false hit teaches one exclusion term.

**When in doubt, under-report.** A negative set that over-reports makes every score look bad and
gets ignored; a negative set that under-reports quietly flatters the reviewer. The asymmetry is
intentional — the positive cases are where the real risk lives.

### Empty output

Reason-capable models can spend the whole completion budget on reasoning and return an empty body.
Symptom: `finish_reason: length`, `reasoning_tokens` equal to the cap, `content` empty. That is a
**budget problem**, not a verdict. Count it in its own bucket, raise the cap, and re-run. Scoring
it as "no problems found" is a silent false negative that will make a broken reviewer look clean.

---

## 4. Metrics

```
recall        = positive cases reported / positive cases
noise         = negative cases falsely reported / negative cases
empty_output  = cases with no usable text        (reported, NOT scored)
```

- Report **recall and noise together**. A change that lifts both is not an improvement.
- With a conservative judge, `noise` is a **lower bound** — say so rather than presenting it as an
  estimate. A real false positive can hide in another case's window without being counted.
- Single-round numbers are noisy (sampling temperature). Quote a trend across rounds, not one
  number, unless the delta is large and repeated.
- **A recall of 1.0 is a saturated metric, not a good score.** It cannot separate an improved
  reviewer from an unchanged one, so the eval set's central use ("change it, rescore, keep it
  only if the score moves") goes dead. Adding more positive cases only helps if the added ones
  are genuinely hard for the reviewer — root-cause defects needing cross-function reasoning,
  not defects one grep exposes. Report the saturation alongside the number.
- Record the **version identifiers** with each baseline: model, criteria fingerprint, and the
  content hash of the reviewer instructions. Without them a later comparison is not interpretable.

---

## 5. Offline rescore — separating the two causes of a score move

The judge and the reviewer both change over time. If you rescore fresh each round, a score move
mixes both causes and you will happily report "the reviewer improved" when you merely loosened
the judge.

Procedure:
1. Every scoring run **persists the raw reviewer output** (not just the verdict).
2. After changing the judge, re-run the judge over the **stored outputs** of previous rounds.
3. Compare old-round outputs under the new judge with old-round outputs under the old judge.
   If the number moved, the judge moved — not the reviewer.
4. Only a fresh run of the **reviewer** can move the reviewer number.

Rescoring is cheap precisely because it needs no model call. Make it the default first move after
any judge edit.

---

## 6. Gate mechanics

The gate answers one question: **has the reviewer changed since the last score?**

### 6.1 Fingerprint the behaviour, not the file

File mtime is the wrong key: a typo fix or a doc paragraph changes it, and a judgement change
buried mid-file does not.

Fingerprint only the sections that define behaviour:
- the checklist / rule tables,
- the convergence-discipline clauses,
- the reviewer's output-format contract.

Pure documentation (baselines, usage notes, "how to run") must be **outside** the fingerprint.

### 6.2 Extract by explicit section whitelist, not by a heading range

A range ("from heading A to heading B") silently includes whatever sits between them, so any new
doc section in between changes the fingerprint. And when B is the last heading in the file, the
range can miss a section that logically belongs to the criteria but sits outside it.

Instead: list the section headings that constitute the behaviour and extract exactly those.
⚠️ The headings must match the file **verbatim** (brackets, dates, book-title marks included).
A near-match silently drops that section from the fingerprint — the gate then stops noticing a
real change to it. After wiring it, **verify each whitelisted heading actually matched** and that
each one resolved to a line number.

### 6.2b A whitelist selects whole sections, so any edit inside one moves the fingerprint

The whitelist selects *sections* and the fingerprint hashes their raw bytes. So **any** edit inside a
whitelisted section changes the fingerprint — including edits that carry no behavioural meaning:
renumbering a table row, fixing a typo inside a criteria table, adding a note under an existing
heading. Only edits *outside* every whitelisted section are fingerprint-neutral.

Practical consequences:

- "I only changed a label" is **not** a reason to skip a re-score. Say so explicitly instead of
  assuming the change is cosmetic.
- When a change is expected to move the fingerprint, do not pin the old hash as an acceptance
  criterion — pin the *relation* instead. Two assertions in opposite directions:

  | step | edit | expected fingerprint |
  |---|---|---|
  | D-1 | add a brand-new section whose title is NOT in the whitelist | **unchanged** |
  | D-2 | edit inside a whitelisted section | **changed** |

  D-1 proves you did not touch a whitelisted section by accident; D-2 proves the whitelist really is
  wired to that section (a silently unmatched heading makes D-2 fail too). Measuring D-1 and D-2
  separately — edit, measure, edit, measure — is the only way to attribute the change. Editing both
  at once and comparing against a pinned old hash cannot distinguish "expected change" from
  "accidental extra change".
- A worker handed "the fingerprint must stay X" will either block on an unavoidable change or,
  worse, report a value it never measured. Write the expectation as a *relation* and require the
  worker to report the **measured** value in its summary.

### 6.3 One implementation

Two implementations of the same fingerprint — e.g. one in awk inside a shell gate and one in Python
inside the scorer — drift at the boundaries and produce different hashes for identical content.
The gate then reports "changed" on every run while the content is unchanged. **The gate must call
the scorer's function.**

### 6.4 The gate never writes the state it compares against

A gate that refreshes the fingerprint it diffs against will, on the next run, compare itself to
itself. Only the **scoring action** may write the fingerprint. Read-only in the gate; write in the
scorer, atomically with the baseline it belongs to.

### 6.5 Scores are read through the current judge

The baseline file stores the score **as computed at scoring time**. After a judge change those
stored numbers are stale. The gate must recompute the score from the **stored raw outputs** using
the **current** judge — otherwise it compares old-methodology numbers against new thresholds and
reports a phantom regression (or hides a real one).

### 6.7 The reviewed-code fingerprint can swallow the criteria file

The reviewed-code fingerprint is computed over the files the cases point at. When a case's `probe_path` points at the **criteria file itself** — legitimate for a regression guard that audits the criteria (e.g. "the checklist must still distinguish layer A from layer B") — the criteria file enters the reviewed-code fingerprint as well. Then **editing the criteria necessarily changes the reviewed-code fingerprint**, and the "only documentation changed" state of the four-state self-test can never be silent.

Decide deliberately which bucket the criteria belongs in, and record it:

- Put the criteria in the **criteria fingerprint only**, and exclude the criteria file from the reviewed-code set — then a criteria edit trips exactly one check.
- Or accept that a criteria edit trips both, and state in the gate's output that a criteria change is expected to change the reviewed-code fingerprint, so the operator knows a rescore is genuinely pending rather than chasing a phantom.

Either is defensible; silently having it in both makes the gate's own messages lie about why it went red.

**Corollary for the self-test:** the mutation in the "documentation-only" state must land **outside** every fingerprinted section. A command that appends to the end of the file lands in whatever section is last — if that is a fingerprinted one, the self-test measures the wrong thing and reports a false red. Anchor the mutation on a named, explicitly non-fingerprinted section.

### 6.8 Fingerprint the whole instructions when the reviewer is a prompt

For a prompt-based reviewer there is no "sections" structure — fingerprint the whole instruction
text. If the prompt is assembled from parts, fingerprint the parts that are the reviewer's rules
rather than the whole payload (context, facts and code vary per case and would make every case
look like a change).

### 6.9 Retired cases leave the fingerprint

A fingerprint that walks **every** case keeps hashing the files of cases that were retired. The
day a case is retired, the baseline's stored fingerprint no longer matches the recomputed one —
with no content change anywhere to explain it, and no defect to fix. Symptom: the gate reports a
change right after a retirement, and re-scoring does not settle it.

Fingerprint over **live** cases only. When the case set changes (a case added, retired, or
re-pointed), recompute the fingerprint and re-score once, so the stored identifiers describe the
same set the gate will compare against next time.

### 6.10 Changing the fingerprint口径 invalidates every baseline

Any change to what the fingerprint covers — adding a segment, excluding retired cases, moving a
case's probe — changes the value of every stored baseline. Historical baselines then compare
against a different thing and are not comparable to the new ones.

Keep the transition cheap by adding the new computation **alongside** the old one first (a helper
that returns both segments) and leaving the existing function's output byte-identical. Only switch
the gate to the new definition once the switch itself is the thing under test.

---

## 7. Bash pitfalls in gate scripts

- **A variable followed by a multi-byte character is a different variable name.**
  `$fp）` in a Chinese string: bash takes the first byte of `）` as part of the name →
  `set -u` aborts with `fp?: unbound variable`. Always write `${fp}`.
- **Do not build a combined value from a brace-group piped through `tr`** — it can inject stray
  bytes. Take each part separately, then combine with one `printf`.
- **Extract sections with the same helper the scorer uses.** Two `awk`/`sed` variants of the same
  boundary rule will disagree at the edges.
- Prefer `printf '%s'` over `echo` for values that may contain backslashes or start with `-`.

---

## 8. Visibility

A gate whose verdict only lands in a log file is not a gate. Route the failure to whoever acts on
it — a report segment or a push — and keep the same severity vocabulary used elsewhere so the
reader does not have to learn a second scale.

When the consuming report already has sibling sections, add the new section through the **same
call site** as its siblings, so there is one place to look and one shared failure branch. Give the
new section its own alert branch: a section that silently returns empty when it cannot read its
input is indistinguishable from "nothing to report".

---

## 9. Live instance

A working instance is installed at `~/.hermes/skills/a-share/code-review-checklist/eval/`:

| File | Role |
|:--|:--|
| `cases.json` | 12 cases (8 positive / 4 negative), each with assert, probe, context facts |
| `score_eval.py` | case validity (`verify`) + full-agent scoring channel |
| `score_api.py` | direct-API scoring channel (fast, for frequent re-scoring) + the criteria fingerprint function |
| `rescore_offline.py` | offline rescore of stored outputs under the current judge |
| `baseline_*.json` | per-round raw outputs + score + version identifiers |

The gate script that watches it (`review_eval_gate.sh`) and its cron job are the reference
implementation of §6. Its own detail worth copying: it runs the case-validity check first, then
the fingerprint comparison, then the thresholds, and it re-derives the score from stored outputs
rather than trusting the stored number.

Two cases in that instance are worth studying as negative-case design:
- one asserts a **review rule that is itself a false-positive source** (the rule as written would
  fire on correct code) — i.e. the eval set audits the checklist, not only the code;
- one asserts a construct that is **already handled correctly** but that a reviewer plausibly
  misreads (a partial-success path that looks like a missing guard), which is exactly where
  keyword-based noise rules misfire.
