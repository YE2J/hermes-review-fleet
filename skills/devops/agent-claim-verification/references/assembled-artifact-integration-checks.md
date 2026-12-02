# Integration checks for an assembled artifact

Use when a parent agent merges N worker-produced pieces into one deliverable (a document, PDF, report, dataset, bundle) and every worker reported its own check green. Unit-level green is not compositional — run this list in order.

## 1. Gate sequence (parent side, per wave)

| # | Check | Command / method | Pass criterion |
|---|---|---|---|
| 1 | Unit artifacts exist and are complete (all expected files per unit) | enumerate expected ids vs files on disk | count == expected N |
| 2 | **Re-run the unit checker yourself** on each unit artifact, compiled against the **assembly's own prologue/config** — not the worker's scaffolding | unit checker over each file; build each unit inside the assembly prologue | 100% pass, independent of the child's quoted verdict |
| 3 | Classify each unit's layout need — **from the unit's source, not from a measured width** | source probe: does the unit lay itself out with a row-fill macro (e.g. `\hfill`) or ≥2 sibling picture environments? | multi-row / multi-picture units get their own full-width slot; single-block units keep the narrow slot |
| 4 | Assemble | merge script (place each unit by slot rules) | merge completes; prints unit count |
| 5 | Build/compile the assembly | real build with **logging enabled** | exit 0 |
| 6 | Presence + order of all units in the output | extract unit titles/anchors from the output text, compare to expected sequence | N present, order 1..N |
| 7 | Cross-boundary intrusion | text-vs-stroke overlap detector (below) + a dedicated "unit title is crossed by a stroke" count | 0 (title-crossing count especially) |
| 8 | Overflow / clipping | element bboxes vs page/canvas bounds, 6 mm margin | 0 |
| 9 | Silent-glyph / warning sweep | `grep -c "Missing character" <build>.log` (build must have been run with the log flag) | 0 |
| 10 | Expected embedded-content counts | e.g. assembly intended to carry N bitmaps vs a pure-vector variant that must carry 0 | matches intent |
| 11 | **Output freshness** | hash the output before and after the build (and read the fresh log's `^!` lines) | hash changed. Unchanged ⇒ the build failed and the old artifact is still in place: every number you would measure now belongs to the previous version |
| 12 | **Unit completeness** (presence ≠ completeness) | per unit: content-block count in the assembled source vs the unit's source; for multi-part units: rendered area vs a first-part-only render | counts equal; area ratio ≫ 1 (use ~1.3× as the floor) |

## 2. Probes worth keeping

**Text × stroke overlap (Liang-Barsky).** For each text span bbox and each stroked segment, compute the length of the segment inside the bbox; flag `> 2.5pt`. Scale/tick labels sit near their own tick line legitimately, so a small threshold keeps the signal clean. Report the crossing segment's two endpoints — that tells you instantly whether it is an axis, a curve, or an arrow, i.e. whose content it is.

```python
# for each stroked drawing item, a,b = consecutive points; skip near-white strokes
for dr in page.get_drawings():
    if "s" not in (dr.get("type") or ""): continue
    if dr.get("color") and max(dr["color"]) > 0.93: continue
```

**White-fill forensics (detect a label halo / white patch).** Scan filled paths for near-white fill; allow only tiny marks (hollow-dot markers, a few tens of pt²).

```python
if "f" in (dr.get("type") or "") and dr.get("fill") and min(dr["fill"]) > 0.97 and r.width*r.height > 30: report
```

**Natural size of a unit — and why a measured width misleads.** Union of all drawn rects and text bboxes on the unit's own single page. That number is trustworthy **only for a unit that lays out as one rigid block**. A unit whose internal rows are joined by fill macros (`\hfill`, stretchy spacers, justified rows) is **stretched to whatever width the measuring page offers**, so the measured value is a property of the measuring harness rather than of the content (measured: ~306pt of content reported as 509pt). Decide the slot from the **unit's source** instead — a row-fill macro or ≥2 sibling pictures means "give this unit its own full-width row" — never from the measured number. Fix the **layout**, not the content.

**Scale-to-fit must be shrink-only.** A resize-to-target box (`\resizebox{\linewidth}{!}{…}` and equivalents) scales **up** whenever the content's intrinsic width is below the target. Combined with a row-fill layout that enlarges the whole unit, glyphs included (measured: 10.9pt labels rendered at 60pt, one figure spilling across two pages). Use a max-width/shrink-only box (e.g. `\adjustbox{max width=\linewidth}`) and wrap **every** unit in it, so a wrong slot decision degrades the layout instead of wrecking the output.

**Layered failure triage.** A defect present in the assembly and absent in isolation is layout/environment. Reproduce deliberately at the assembly's *real* slot width before touching the unit — reproducing at full width proves nothing.

**Unit completeness, when every cheap gate is already green.** The merge step re-extracts each unit's body from its file, and a **non-greedy block match** (`\begin{X}.*?\end{X}` over repeated blocks) keeps only the **first** block. Multi-part units then render one part only, while title/ordering/overlap/overflow/warning gates all pass — measured: 106 blocks present across the unit sources, 96 in the assembly, and the loss stayed invisible across several waves. Two gates catch it:

1. **Count blocks per unit** in the assembled source and compare with the unit's own file (`grep -c` on the block-open marker, summed over units). Totals must match; totals of 1-per-unit when the sources have more is the truncation signature.
2. **Area ratio for multi-part units**: compile the unit's full body and its first block alone (same prologue), and require `area(full) / area(first) > 1.3`. A unit with ≥2 blocks whose two renders are the same size lost everything after the first.

## 2b. Merging worker-supplied text/metadata into the assembled document

Worker-written labels, captions and notes are free text, so they arrive half-escaped and half-Unicode. Fix the **order** or you inject faults the unit check cannot see:

1. **Strip the worker's markup first** (`\command`, braces, stray math delimiters) — it sprinkles full formula syntax into prose fields.
2. **Then map Unicode math to markup** (arrows, relations, Greek, operators). Anything still unmapped must be **dropped**, never allowed through into a math context.
3. **Last, split by script**: CJK runs (including CJK punctuation) go out as plain text with `^ _ % &` escaped; non-CJK runs get wrapped in math delimiters. Punctuation pushed into a math context fails as a missing-glyph warning, not an error — CJK comma subscripts are the classic miss.
4. **Template placeholders must be unique tokens.** Replacing a bare parameter marker (`#1`-style) also rewrites the parameter markers inside macro/template *definitions* in the same file, silently hardcoding them (the visible symptom: a per-unit title replaced by the document subtitle). Use a sentinel like `@@SUB@@`.

## 3. Stale-evidence traps

- Build logs are written only when the build is invoked with the logging flag. A log read from a previous run is stale: it can report a warning that was already fixed, or omit one introduced since.
- After a fix, re-run the build **and** the checker; report the fresh counts, not the earlier ones.
- **A failed build leaves the previous output in place.** Hash the output artifact before and after: an unchanged hash means this run produced nothing, and any acceptance numbers measured from it describe the *previous* version (a full "all gates green" table can be reported this way — the tell is an output hash identical to the last run plus `^!` errors in the fresh log). Keep the hash in the build script's own tail output so it is impossible to read the numbers without seeing it.
- When a container/assembly check reports OK, verify the check itself is not vacuous: rerun it against a fixture where the violated element exists. A check that inspects only a parent object never sees a violated child.

## 4. Wave fan-out hygiene that made this cheap

- Chunk by **source locality** (things from the same source page/section go in one chunk) so a worker can judge cross-references inside its chunk.
- Cap concurrency (≤6 for a worker fleet on a 10-core machine); dispatch waves, re-verify between waves.
- Give every worker a written work order plus a runnable hard checker and the absolute rules; require it to reach all-green itself before delivering.
- Harvest every integration-layer finding back into the unit checker as a new gate, so later waves cannot reintroduce it.
- **Do not touch a worker's output while its wave is still running.** Artifacts hit disk well before the wave finishes and keep changing under you (a label coordinate moved twice within seconds mid-wave). Treat "files present" and "wave complete" as different facts: wait for the wave's completion notice before editing or assembling, then re-verify counts — a hand-fix written early is either clobbered by the worker or clobbers it.
- Keep derived/variant outputs in separate paths from sources; never write a transformed result back over the source.

## 5. When the single-document build hits a fixed capacity ceiling

Inlining every unit into one document eventually dies on the tool's fixed memory/state ceiling (`TeX capacity exceeded [main memory size=5000000]` via `\pgfplotslistpushbackglobal`) even though each unit built alone, and the engine may expose no knob to raise it (and no alternative engine is installed). Do not shrink scope or split the deliverable to work around it:

1. **Precompile each unit** into its own tight single-page output using the **assembly's own prologue** (so fonts/macros match) plus a tight-bounding-box package (e.g. `\usepackage[active,tightpage]{preview}` + `\setlength\PreviewBorder{2pt}`), one process per unit. State no longer accumulates, and rebuilds become incremental.
2. **Embed the precompiled units** in the assembly instead of inlining their source. Re-assert the deliverable's contract on the result: still vector (embedded rasters == 0), text still extractable, unit count unchanged.
3. **Split the prologue at the document-start marker before injecting anything.** Extracted prologues usually already contain `\begin{document}`; appending a package directive to that string puts it in the body and every unit fails with `! LaTeX Error: Can be used only in preamble.` — cut at the marker, inject before it, and let the caller add the marker once.
4. Keep the per-unit sources authoritative: the embed step is an output path, not the unit's source of truth.
