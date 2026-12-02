---
name: reviewer-eval-set
description: "Use when measuring whether a reviewer or checker works well."
version: 1.0.0
license: MIT
tags: [review, evaluation, eval-set, regression, quality, gate, llm-judge]
related_skills: [kanban-parallel-review, agent-claim-verification]
---

# Reviewer Eval Set

## When to use

- You are about to change a **review prompt / checklist / model** and need to know whether the change helped or hurt — without waiting for the next real incident.
- Nobody can say **what fraction of real defects your reviewer catches** (coverage unknown), so "the reviewer is fine" is a belief, not a measurement.
- Review keeps producing volume but not signal ("it reported 50 things, 3 were real"), or review rounds multiply.

Do NOT use for: reviewing a single artefact (just review it), or when you have no fixed reviewer to measure.

## The shape

An eval set for a reviewer is **a fixed set of cases, each with a machine-verifiable truth, scored by a judge you can re-run without the model.** Four parts, all required:

| Part | What it is | Failure if missing |
|:--|:--|:--|
| **cases** | real defects + must-be-clean cases, each with a command that re-verifies it today | the set rots and starts scoring fiction |
| **assert** | per case: does this defect still hold? (one command, one rc meaning) | stale cases silently inflate the score |
| **judge** | per case: did the reviewer report *this* defect / *this class* of false positive? | scoring by eyeball is not comparable across rounds |
| **metrics + gate** | recall / noise / empty-output, plus a gate that fires when the reviewer changes | improvements are unproven and regressions invisible |

## Procedure

**Step 0 — source the cases from your own history, not from imagination.**
Real incidents you already recorded (issue ledgers, incident write-ups, reverted PRs, bug trackers). A hand-written toy bug tells you nothing about your reviewer's behaviour on your code. Each case must be **re-verifiable today by a command** — that command is the assert.

**Step 0b — replenish a depleted set from a live scan, with rejections recorded.**
Retiring cases shrinks the live positive sample until the metric stops discriminating (R11). To refill: enumerate the production code actually on an execution path, collect candidate defects, then keep only those passing three filters — **live** (a scheduled job or import path really reaches it, and ideally an observable data effect exists today), **non-overlapping** (its code window shares no lines with an existing case, or judge rules cross-satisfy), and **distinct in defect class** from every case already present. Record each rejected candidate with its reason: a rejection is evidence the set was considered, and the reason stops the next round re-deriving it. → `references/gate-remediation-and-case-replenishment.md`

**Step 1 — write the assert and pin its rc polarity.**
Pick ONE convention and state it in the case file. ⚠️ Two subsystems in the same repo often use **opposite rc conventions** (e.g. a health ledger where rc=0 means "fixed/healthy" vs an eval set where rc=0 means "defect still present"). Mixing them silently inverts the meaning of every case — you will "verify" that the bug is absent by checking that it is present.

**Step 2 — give the reviewer the context it needs.**
Feed the **real file + a window around the location + verified environment facts** (schema types, row counts, date ranges, observed magnitudes), not a one-line snippet. A reviewer handed a fragment will reasonably answer "no findings" — that is a **harness** false negative, not a reviewer failure. Record the facts you supply; they must be observed values, never inferred ones.

**Step 3 — write judge rules per case.**
- **Positive cases** (a real defect exists → must be reported): match on **location + defect semantics** together. Either alone is too weak — a location with no complaint is not a finding, and a complaint with no location is not actionable.
- **Negative cases** (the code is already correct → must NOT be reported): match on **defect category**, not keywords. See rule R4.

**Step 4 — score three buckets, never two.**
`recall` (positive cases reported) / `noise` (negative cases falsely reported) / `empty_output` (the reviewer produced no usable text). Empty output is its own bucket — it is neither a hit nor a false positive.

**Step 5 — before claiming the reviewer improved, rescore offline.**
Re-run the judge over **stored outputs** of previous rounds. If the score moved, there are two possible causes — the reviewer changed, or the judge changed. Only the offline rescore separates them. Scoring freshly each time conflates the two and lets a loosened judge masquerade as a better reviewer.

**Step 6 — gate it.**
A gate that fires when the reviewer changed without a fresh score. Build it per `references/eval-set-construction.md` (§ gate mechanics): content fingerprint, not mtime; one fingerprint implementation; the gate never writes the state it compares against.

## Always-on rules

- **R1 — Positive and negative cases must coexist.** A positive-only eval set rewards "reports more"; it cannot detect a reviewer that reports everything.
- **R2 — Every case carries a machine-verifiable assert with a stated rc polarity.** Record the polarity in the case file, not just in your head.
- **R3 — A case whose assert now fails is retired, not deleted** — but **first prove the root cause changed**. Retirement is only right when the **defect itself** is gone. Split every assert into two legs: **root cause** (the code shape that makes the defect possible) and **consequence** (the observable damage). A case can fail because the *consequence* stopped reproducing while the *root cause* is untouched — e.g. a missing-fallback bug stops biting once the fallback table gets populated, so the assert's "the damage is visible today" leg dies while the code still has no fallback and still drops the row silently. Retiring there silently deletes a live guard. When the root cause is intact, **replace the data-dependent leg with a structural leg** (assert on the code shape that enables the damage) instead of retiring: the guard survives and stops depending on the world. Retiring and rewriting both need the reverse-check below: a rewritten assert that returns 0 in both states has silently disabled the case. Retire with its date; keep the page so the history stays traceable.
- **R4 — Judge negative cases by defect category, not keywords.** Keyword matching cannot tell "the unit conversion is wrong" from "this mapping is duplicated" when both appear in one finding about the same lines. Use **required features + exclusion words** per category; when in doubt prefer under-reporting, since a noisy negative set makes every score look bad and gets ignored.
- **R5 — Empty output is not a negative finding.** Reason-capable models spend their token budget on reasoning and can return an empty body. Count it separately and raise the budget; never score it as "no problems found".
- **R6 — Rescore offline before attributing a score change to the reviewer.** Judge changes and reviewer changes must be separable.
- **R7 — Gate on content, not on file mtime.** mtime fires on a typo fix or a doc paragraph and stays silent on a judgement change buried mid-file. Fingerprint the sections that define the behaviour.
- **R8 — The gate never writes the state it compares against.** A gate that refreshes the fingerprint it diffs against will, on the next run, compare itself to itself and report "changed" forever (or never). Only the **scoring action** may write the fingerprint.
- **R9 — One implementation of every derived value.** This applies to the fingerprint **and** to every derived number the system shows a human (recall/noise bucketing, denominators, silent counts). Duplicate that logic in the producer, in the gate, and in an offline tool and you now have three code paths that drift at the edges — one boundary handled differently and the hashes never match; one retired or silent case counted into the positive denominator and the *same data* reads as two different scores. **Every reader must call the producer's function**; the gate and the offline tool import it rather than re-deriving. Patching N copies to make them agree leaves N copies to keep in sync, so consolidate instead. The copy that gets missed is the one that reads *stored* output: it never runs in the producer's process, so nothing fails loudly when it diverges.
- **R10 — A gate must pass a four-state self-test** before it is trusted (see below).
- **R11 — An assert must not depend on today's volatile data.** A case whose assert compares "the newest row of table A" against "the newest row of table B" turns red on a schedule, not on a defect: whenever A and B are written by jobs at different times of day, there is a window each evening where the assert must fail. Such a case measures the clock, not the code. Pin the assert to a **fixed historical anchor** (a named date, a fixed row) or express it as an invariant that holds at any instant (the two tables must share at least one key; a table must be non-empty for the date its producer was scheduled). Verify it in **two** states: data as-is, and with the offending row removed. ⚠️ **A pinned date is only half a fix**: the *world* behind that date also moves. A case asserting "≥90% of sectors have zero members in table X on 20261029" dies the day someone populates table X — and the failure reads as "the defect was fixed" when the code is untouched. So a data-dependent leg must be re-derived on every rescore, and any leg that pins an observed *magnitude* (a count, a ratio, a percentage) should be checked for whether the world can still produce it. **Prefer invariants over magnitudes**: "the DC branch contains no fallback query" survives every data change; "97.7% of sectors are unmapped" does not survive the table being filled.
- **R12 — Fingerprint sets must partition the artifacts.** If two gate items hash the same file, the gate can contradict itself: one item reports "criteria unchanged, no rescore needed" while another reports "the reviewed code changed, baseline expired" — for a single edit. Every file belongs to exactly one fingerprint's input set. When a case's `probe_path` points at the very file another item fingerprints (a case that audits the checklist itself), that file has entered a second set → give that case a probe path outside the other set, or split the other set.
- **R13 — Retired cases must not contribute to fingerprints.** A retired case's file still moves the hash if the fingerprint walks every case, so the baseline invalidates itself the day a case is retired with no content change to explain it. Fingerprint over **live** cases only, and recompute when the case set changes.
- **R14 — A metric at its ceiling carries no information; a bigger denominator does not fix it.** Recall of 6/6 is not "perfect coverage" — it is a measurement that cannot tell a strong reviewer from a weak one, and adding more easy cases keeps it at 1.0. Retiring a case shrinks the positive denominator; when only a handful remain and every one hits, recall reads 1.0 for *any* reviewer. **Track the live positive-sample count as a first-class metric** — when it is small, recall is a smoke test, not a score: report "the metric cannot discriminate" as the finding rather than "recall = 1.0, all good". Discrimination comes from cases the reviewer can **miss**: defects needing cross-file reasoning, root causes behind an innocuous symptom, guards whose absence is silent. Before adding a case, ask what a reviewer that *missed* it would have had to get wrong — a case any competent reviewer catches by grep raises the denominator and raises nothing else.
- **R15 — Change content first, re-score once, last.** The scoring pass is what writes the version identifiers (criteria fingerprint, reviewed-code fingerprint, instructions hash). Order: make **every** content and case edit → then run one scoring pass → then check the gate. Score first and edit after, and the gate carries a permanent mismatch, because the edit invalidated an identifier only the next scoring pass can rewrite. One pass at the end aligns every identifier simultaneously; a pass in the middle forces a second.

## Metrics

| Metric | Meaning | Read it as |
|:--|:--|:--|
| `recall` | positive cases the reviewer reported | higher is better; a low value means blind spots you do not know about |
| `noise` | negative cases the reviewer falsely reported | lower is better; the reviewer's credibility to its users |
| `empty_output` | no usable text produced | **not scored**; a budget or transport problem, not a quality verdict |
| `live_positives` | how many positive cases still count toward recall | **if this is small, recall cannot discriminate** — a 1.0 here is a smoke test, not a score (R11) |

Report recall and noise **together**. A change that lifts recall while lifting noise is not an improvement. And when noise is measured with a conservative judge, say so — the number is a lower bound, not an estimate.

## The four-state gate self-test

A gate is only trustworthy after it passes all four states. The state most often untested is the second one.

| State | Expected | Why it matters |
|:--|:--|:--|
| nothing changed | silent | the baseline case |
| **only documentation changed** | **silent** | the state most often missed — a gate keyed on the wrong thing is permanently red here |
| the behaviour-defining content changed | alarm | the gate's whole purpose |
| changed, then reverted | silent again | proves the gate compares, and that it does not self-update |

Run all four for real before trusting a gate; the "documentation-only" state is the one that separates a working gate from a noisy one.

**Run the four states per gate item, not just for the gate as a whole.** A fix that silences a false alarm in one item can silence a true alarm in another — that is the over-fix. For every item add a fifth probe: change the **reviewed code** (not the criteria, not the docs) and confirm that item still alarms. If it no longer alarms, the item has been weakened past its purpose. A gate is only as trustworthy as its weakest item.

**When you replace an assert, prove the failing direction still fails.** Run the new assert against a state where the defect is present and confirm a non-zero rc. A rewritten assert that returns 0 in both states has silently disabled the case: it now contributes a constant to the score and will report "healthy" forever. Reverse-check with an in-memory/temporary table, never by mutating the production store.

**A multi-leg assert needs one mutation per leg.** A rewritten assert with two independent legs must be shown to fail for *each* leg's own reason: mutate the code so leg 1 breaks (add the missing fallback) and mutate it so leg 2 breaks (add a warning that removes the silence) — each mutation must flip rc to non-zero, and each mutation must be asserted to have actually landed (compare the file hash) before you judge the object. One mutation that breaks both legs proves neither. ⚠️ **Anchor to the unique context, not to "the first match"**: a file often contains two blocks with the same head text (`if not members:` in two different functions). "Find the first one" silently binds the assert to the wrong function and the case then measures nothing. Anchor to the same function the other leg anchors to.

**When the gate reports both "a case's assert failed" and "the criteria fingerprint changed", treat them as two separate findings.** The second one is about the checklist/prompt being edited — the reviewed code may be untouched. Fingerprint drift and code drift must be diagnosed separately: one means "rescore", the other means "the reviewer changed"; conflating them sends you to edit the wrong thing.

## Pitfalls

- **Do not let the eval set's judge live only in the scorer's head.** Encode the rules as data the scorer loads, so a rerun is reproducible and a rule change is visible in a diff.
- **Do not use a freshly-scored number as a comparison against a previously-freshly-scored number.** Judge drift breaks the comparison silently. Rescore both sides offline.
- **Do not let a case's facts go stale.** Environment facts (row counts, magnitudes, date ranges) asserted in a case must be re-observed; when the world changes the fact, the case becomes a trap.
- **Do not put per-round history in the always-loaded part.** The procedure belongs in the skill body; per-case data, per-round baselines and the worked instance belong in files the skill points at.
- **Do not let the gate's alert land only in a log nobody reads.** If the gate can fail, the failure has to reach whoever acts on it (a report segment, a push) — a gate whose verdict is visible only in a file is not a gate. On a scheduled job this means the **failure lane** must name a real target; `failure_deliver: local` is a structural opt-out, not a default, and it makes a red watchdog invisible to the operator.
- **Do not let a gate's remedy be a manual command nobody runs.** A gate that correctly detects "the criteria changed but nobody re-scored" stays red indefinitely while the re-score remains an unowned manual step: the finding is right, the verdict is right, the system still sits red because the action the verdict implies has no trigger. Either make the remedy automatic, or route the red to whoever acts on it. A red gate with a documented-but-unowned remedy is worse than no gate — it trains the reader to ignore red.
- **Do not give two cases the same code window.** Cases whose `file_window` overlaps share the code the reviewer sees, so one finding can satisfy both judge rule sets at once — recall inflates and the two cases stop measuring different things. Check window overlap before adding a case.
- **Do not treat a discipline written in a skill as an executed discipline.** Text in a checklist
  or a review skill is documentation; the cards that get dispatched are what the workers actually
  read. Make the discipline a **required field of the dispatch template** and add a machine check
  that counts how many recent cards carry it — a discipline whose execution rate is 0% must be
  visible, not assumed.

## Support files

- `references/eval-set-construction.md` — case schema and field-by-field meaning, context provision, judge-rule design with worked misjudgements, metric definitions, offline rescore procedure, gate mechanics (content fingerprint, section extraction, single-source-of-truth, bash pitfalls), and a live installed instance to copy from.
- `references/gate-remediation-and-case-replenishment.md` — consolidating duplicated derived-value implementations into one producer function; the change-then-score ordering table; refilling a depleted eval set from a live code scan (candidate pipeline, the three selection filters, evidence hierarchy for "this is actually live"); what to do when recall stops discriminating; giving a gate a real owner via the failure lane.
