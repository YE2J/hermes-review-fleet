# Verifying a rewritten document

Trigger: a peer/worker hands back a revised document — a spec, rules book, SOP, policy, runbook — with the claim "all N of your points are fixed". The claim is about the text, so the store of record is **the new document on disk**, read line by line. The revision note at the top is marketing, not evidence: never relay it.

## Step 1 — map every claim to a line number in the new version

For each claimed fix, grep the **new wording** and record the hit line. One claim → one line number. If you cannot produce a line number for a claim, the fix is unverified — report it as such rather than as done. Keep the row format `claim | grep term | line(s) | verdict` so the author can jump straight to it.

## Step 2 — residual-scan the OLD phrasing

Collect the exact phrases the old version used for each defect (the contradictory sentence, the superseded term, the deleted rule) and grep them in the new version.

- **0 hits** = removal proven.
- **Hits only in the archived/backup copy** of the older version = pass; archives are not residue.
- **Hits in the new live body** = not fixed, regardless of what the revision note says.

## Step 3 — check what the rewrite itself broke (the part authors never self-check)

A rewrite is a bulk edit. Three defect classes are produced by the edit rather than by the original document, so the author's own re-read misses them every time.

1. **Worked example decoupled from the definition tables.** Examples are hand-computed once; when a rule table changes, the example keeps the old arithmetic. Recompute the example **from the tables** step by step and diff against what the example says. Measured case: an example of a hand that satisfies a higher tier ("6 in a row", top tier) still quoted the lower tier's damage (12 instead of 16) because the tier list had been renumbered around it. Any populated example whose numbers are not re-derived from the tables is a candidate.
2. **Cross-reference rot after renumbering.** Inserting/renumbering chapters leaves every "see Ch. N" / "§N.M" pointing at the wrong place — and at targets that no longer exist. `grep -n` every chapter and section token in the body, then confirm each target exists **and discusses that topic**. Cheap, and it is the defect most likely to survive several review rounds.
3. **Terms introduced but never defined.** A patch that plugs a hole often adds a new term in the same sentence ("you may move an unconfirmed card") while defining nothing about it, quietly converting one ambiguity into another. Grep the new term: a single occurrence with no definition is a finding.

Two more that recur and are worth a pass:

4. **Two clocks / two scopes for one mechanism.** The old rule said thing X happens at time T1; the patch adds a sentence implying T2. Both survive; nobody reconciles them. Look for the same event described in two places with different timing or different scope ("per player" vs "globally").
5. **Over-permissive quantifiers.** Rewrites that widen a rule ("contains", "at least", "any") while trying to close a gap can invert difficulty ordering (an easier-to-form pattern landing in a higher tier than a stricter one). Quote the qualifying word and ask what the cheapest input satisfying it is.

## Step 4 — recompute the counted claims

Any total (item counts, category sums, per-class multiplicities) gets recomputed from the primary definition, not copied from the document's own assertion. A total that was right before the patch and wrong after is exactly what a partial edit produces.

## Step 5 — verdict shape

Report in three verdict buckets, never one:

- **confirmed fixed** (with line numbers)
- **still open** (with line numbers and the old phrasing that survives)
- **newly introduced** (with the mechanism, so the author can check the same class elsewhere)

Separate "clear fixes" from "residual ambiguities" and rank the latter; end with a minimal re-fix list ("change these K spots and it is usable"). State explicitly which conclusions are derived from the document by reasoning versus observed by running the thing — a static read never licenses a claim of "verified in practice".
