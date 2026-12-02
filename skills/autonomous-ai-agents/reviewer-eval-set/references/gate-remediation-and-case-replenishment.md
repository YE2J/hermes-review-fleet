# Gate remediation & case replenishment

Depth for the `reviewer-eval-set` skill. Read this when an eval set has gone stale, a gate is
red for a reason nobody acted on, or the metric has stopped discriminating.

---

## 1. Consolidate duplicated derived-value implementations

A scoring system usually grows **three** readers of the same derived numbers:

| Reader | Runs when | Reads |
|:--|:--|:--|
| producer (scorer) | a scoring pass | fresh outputs |
| gate | on a schedule | the newest stored baseline |
| offline tool | on demand, by a human | **every** stored baseline |

Each one re-deriving the buckets/denominators is three code paths that drift. Symptom shape:
**the same data reads as two different scores** — the gate says one number, the offline tool
says a worse one, and neither is lying about the outputs; they disagree about which cases
count.

Why the offline tool is the one that drifts: it reads *stored* output, so it never runs in the
producer's process and no import/test failure surfaces when it diverges. The gate usually
gets fixed first (it is the visible red), the offline tool second, the third copy is forgotten.

**Fix = one function, three callers.** Extract the bucketing into a producer-owned function
and have every reader import it:

```python
# producer module owns the only implementation
def group_and_score(results, cases):
    """returns pos/neg/ph/nf/silent/silent_fp/empty/recall/noise/scored/n"""
    usable = [r for r in results if not r.get("judge", {}).get("no_rule")]
    silent = [r for r in usable if r.get("expect_silent")]
    pos    = [r for r in usable if r["case_kind"] == "should_flag" and not r.get("expect_silent")]
    neg    = [r for r in usable if r["case_kind"] == "should_not_flag"]
    ...
```

Buckets that must be separated, in one place, every time:

- **retired** cases → excluded from *all* denominators
- **`expect_silent`** cases → their own bucket (reporting a fixed defect is a false positive;
  staying silent is correct) — never mixed into the positive denominator
- **rules-less cases** (`no_rule`) → excluded from every denominator **and reported**, else a
  case whose judge rule is missing silently scores as "not found" and inflates the metric
- **empty output** → its own bucket, never scored as "no problems found"

**Do not patch N copies to make them agree** — that leaves N copies to keep in sync. Consolidate.

**Verification:** after consolidating, the offline tool's readout for a given baseline must
equal the gate's readout for that same baseline, field by field (recall / noise / silent).
Any residual difference is an un-consolidated copy.

**A fourth implementation is a common blind spot**: the gate script may embed its own copy of
the scoring logic inline (e.g. a heredoc python block) instead of calling the producer. When
you consolidate, grep the whole tree for the bucketing keywords — not just the known files.

---

## 2. Change content first, re-score once, last

The scoring pass is the only writer of the version identifiers. It writes, in one go:

- **criteria fingerprint** — hash of the behaviour-defining sections
- **reviewed-code fingerprint** — hash of the code/files the cases point at
- **instructions hash** — hash of the reviewer prompt/checklist
- the stored baseline itself

So the ordering is not stylistic, it is a dependency:

```
all content edits  ──┐
all case edits    ──┼─→  ONE scoring pass  ─→  gate check
judgment-rule edits ┘        (writes every identifier)
```

Score first, edit after → the gate reports a permanent mismatch even though nothing is
actually wrong, because the edit invalidated an identifier that only the next scoring pass
can rewrite. A pass in the middle forces a second pass.

**Corollary — edits that do NOT invalidate the identifiers**: adding a *new section* to a
criteria document, or editing a section that is outside the fingerprint's whitelist, changes
the document's whole-file hash but not the fingerprint. Confirm which you are hitting by
printing the fingerprint before and after the edit; if it changed, you edited inside the
whitelist.

**Corollary — a new case DOES invalidate the reviewed-code fingerprint**, because the code
fingerprint is derived from the set of files the cases point at. Adding a case pointing at a
new file changes it. This is correct behaviour: it is why "add cases then re-score" needs one
pass, not two.

**DoD for the pass itself:** the gate must end with the fingerprint comparison **matching**
and the version-comparison items **consistent**. A gate that is red on the fingerprint
comparison is the normal state after any criteria change — that red is the gate working, not
a bug to route around.

---

## 3. Refilling a depleted eval set from a live scan

When retirement has shrunk the live positive sample, new cases must come from **live**
defects, not from imagination or from re-reading the same files.

### 3.1 Candidate pipeline

1. **Enumerate the code actually on an execution path.** Walk the production tree, excluding
   vendored/bak/venv dirs. Scan for risk patterns rather than reading everything: f-string
   interpolation into SQL, `except: pass`, bare `fetchone()` under a composite key, `>`
   where `>=` is meant, unbounded batch caps, silent skips.
2. **Collect candidates with their evidence.** For each candidate, capture the concrete
   observable fact that proves it — a row count, a null ratio, a date range, a value that
   only one path can produce. A candidate whose evidence is "the code looks wrong" is not a
   case.
3. **Filter on three axes** (see below).
4. **Record every rejection with its reason.** The rejections are the audit trail: they show
   the set was considered, and their reasons stop the next round from re-deriving them.

### 3.2 The three filters

| Filter | Question | Reject when |
|:--|:--|:--|
| **live** | Does anything actually execute this code, and can I show an effect today? | no scheduled job or import path reaches it; the only writer is disabled; the effect is theoretical |
| **non-overlapping** | Does its code window share lines with an existing case? | yes — judge rules cross-satisfy, one finding counts twice, the two cases stop measuring different things |
| **distinct class** | Is this a defect class no existing case already covers? | no — a second instance of an existing class adds denominator without adding coverage |

The **non-overlapping** filter is the one that gets skipped and the one that quietly
corrupts the metric. Two cases with the same window share what the reviewer sees; if both
judge rules can fire on one finding, recall inflates and neither case measures what it
claims.

The **distinct class** filter matters because a set can reach "N cases" while covering only
2-3 defect classes. Class ≠ file: two bugs in the same file but different classes are worth
having; the same class twice is not.

### 3.3 Evidence hierarchy for "is this actually live"

Strongest first — quote the strongest available:

1. **Observable effect today** — a query against production data shows the defect's
   fingerprint (e.g. a null-value ratio that is 100% consistent with one code path, a row
   that only one branch could have produced).
2. **Scheduled execution** — a job's script/prompt references the file, and that job is
   enabled.
3. **Import reachability** — the module is imported by something on an execution path.
4. **Weakest: the file exists and looks wrong.** Not sufficient on its own — a file can be
   dead code with a perfectly correct implementation.

Use the strongest tier available and **label the tier in the case** — a case whose evidence
is "on a live path but the effect is not observable today" is a legitimate case, but it must
say so, or the next round will read it as a stronger signal than it is.

### 3.4 Label latent versus firing

Distinguish sharply and record which one the case is:

- **firing now** — the defect's observable effect is present in production data today.
- **latent** — the mechanism is real and reachable, but current data ordering/timing happens
  to avoid it. A latent case is still valid, but its title and `why_bug` must say so
  ("the value depends on write order, and today's ordering happens to be safe"), and its
  severity should reflect that it is not currently causing harm.

Never present a latent case as a firing one. Overstating turns the next round's
"did it get worse?" into a comparison against a baseline that was never true.

### 3.5 Judge rules must land with the case

A new case whose judge rule is missing lands in the rules-less bucket: excluded from every
denominator **and** reported as such. It looks like the metric is fine while the new case
measures nothing. Order the edits so the rule exists with the case, and verify the case
individually — run the scorer for that one case and confirm it actually reports a hit.
A case that can never be hit is worse than no case: it occupies a slot in the denominator
while contributing no signal.

---

## 4. When recall stops discriminating

Read the recall number together with the live positive count:

| live positives | reading |
|:-:|:--|
| ≥ 8 | the number discriminates; a change of one case is meaningful |
| 4-7 | a 1.0 is weak evidence; a drop of one case is the first sign of trouble |
| ≤ 3 | **no signal.** Recall is a smoke test. Report it as "metric cannot discriminate" |

When the count falls this low, the honest report is:

> Under the authoritative judge, recall is 1.0 over 4 live positive cases. The denominator is
> too small to distinguish a good reviewer from a broken one — every historical baseline
> also reads 1.0, so cross-round comparison is not available either.

...and the actionable conclusion is **add live cases**, not "the reviewer is perfect".

Two more traps in this state:

- **Cross-round comparison dies with the denominator.** Baselines taken when the set had 8
  positives and baselines taken with 4 are not comparable even if both print 1.0.
- **A near-1.0 score with a shrunken denominator looks like success in a report.** State the
  denominator every time the score is quoted, in the same sentence.

---

## 5. Give the gate a real owner

A gate is a message to a person. Two structural requirements:

### 5.1 The failure must have a delivery lane

On a scheduled job, the **failure lane** is separate from the success lane:

- the success lane (where a passing run's output goes) is controlled by `deliver`
- the **failure lane** is controlled by `failure_deliver`, and it takes priority when set
- `failure_deliver: local` is a **structural opt-out**: the failure notice is written to the
  job's output directory and pushed nowhere
- with `failure_deliver` absent, failures follow `deliver`

So a monitoring job with `deliver=local` and `failure_deliver=local` looks healthy in the job
list while its red verdicts are invisible. Setting the failure lane to a real target is the
minimum for a gate to be a gate:

```bash
hermes cron edit <JOB_ID> --failure-deliver origin   # failures reach the user's channel
hermes cron list | grep -A3 <JOB_ID>                 # read back
```

Keep the success lane quiet (`deliver=local`) and push only failures — a gate that pushes
every passing run gets muted, and a muted gate is the same as no gate.

**Verify the failure lane actually fires.** Produce a real failure (a copy of the script
that exits non-zero, or a temporary failing branch reverted immediately afterwards) and
confirm the notice arrives. "The config says origin" is not evidence that the push happened.

### 5.2 The remedy must have an owner

A gate that detects "the criteria changed but nobody re-scored" is right, and it will stay
red forever if re-scoring is a manual step with no trigger and no owner. Two acceptable
shapes:

- **automatic** — the remedy is part of the gate's own action, or a scheduled job performs
  it and the gate checks that it happened.
- **owned** — the red is routed to whoever acts on it, and that person has a standing
  instruction to run the remedy.

Unacceptable: a documented remedy nobody is responsible for. A permanently-red gate whose
cause is understood teaches everyone to ignore red — which destroys the value of every other
gate you own.

### 5.3 When the gate gets a new check, start it as advisory

Adding a new check to a mature gate usually means the new check starts red (the condition it
measures was never true before — e.g. "do dispatched cards carry the discipline fields?" is
0% until the templates change). Ship it as **advisory/warning**, not FAIL, until the
underlying condition is actually satisfiable — otherwise you add a permanent red that hides
real failures. Once the rate is non-zero and stable, promote it to FAIL.
