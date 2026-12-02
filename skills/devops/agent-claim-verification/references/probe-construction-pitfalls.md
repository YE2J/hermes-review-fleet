# Probe construction pitfalls

A probe that is wrong reports findings that do not exist and hides findings that do. Every trap below
was measured: each one produced a *confident wrong conclusion*, not a noisy failure.

**The meta-rule: a probe must self-check on a reference object before you trust its verdict.**
Run the probe first against a case whose correct outcome you already know ("this shape MUST be
masked", "this shape MUST NOT be masked"). If the probe does not give the known answer there, it is
broken — and everything it says about the unknown cases is void. A probe in the same pass as the
artifact it audits is structurally green.

---

## 1. Cross-module enum comparison is always unequal

Loading the same source file twice under two module names creates **two distinct enum classes**.
`before != after` is then `True` for every input, so every case reports "CHANGED" — including the
cases that did not change.

**Fix:** compare the enum's **name**, not the member.

```python
reason = getattr(verdict, "reason", None)
name = getattr(reason, "name", None) or str(reason)   # compare these
```

Symptom to recognise: a comparison table where *every* row shows a difference, including controls
that were never touched.

## 2. `spec_from_file_location` returns None for a non-`.py` suffix

Loading a `.bak` / `.orig` snapshot via `importlib.util.spec_from_file_location(path)` gives
`spec is None` → `AttributeError: 'NoneType' object has no attribute 'loader'`.

**Fix:** use `importlib.machinery.SourceFileLoader` and build the spec from the loader.

```python
from importlib.machinery import SourceFileLoader
loader = SourceFileLoader("mod_base", base_path)
spec = importlib.util.spec_from_loader("mod_base", loader)
mod = importlib.util.module_from_spec(spec)
sys.modules["mod_base"] = mod
loader.exec_module(mod)
```

## 3. Literal secrets in probe source are redacted before the probe runs

A credential written as a full literal in probe source reaches the interpreter **already masked**
(the variable prints as `'***'`), so the probe tests a string the real code never sees. Dynamic
concatenation does not help either — the masking is not source-text-specific.

**Fix:** generate the credential at runtime.

```python
import secrets, base64
secret = base64.b64encode(secrets.token_bytes(36)).decode()
```

Two extra rules for leak probes:
- **Cover the encodings you claim to cover** and assert the sample really has the property you are
  testing (e.g. "assert `'+' in cred or '/' in cred`" — otherwise that case is empty and proves
  nothing).
- **Keep a same-length control** (e.g. hex vs base64) so the report can show the failure is
  encoding-specific rather than length-specific.

## 4. A fake exception that stuffs the message into `str(error)` changes what is under test

Many SDK error classes omit the body from `str(error)` (the body is appended separately by the
classifier). A synthetic exception that puts the whole message into `str(error)` therefore feeds
text the real path never sees, so text-matching rules match on the baseline too — which silently
corrupts the "what did this batch change" comparison.

**Fix:** build the fake error the way the real SDK does (status/response/body carried as
attributes, message limited to what `str()` would actually show), and read the production source
that assembles the message before deciding what to put in it.

Symptom to recognise: the same input classifies differently on the pre-change snapshot than you
expect, and a worker who instrumented the real path disagrees with you.

## 5. A filler character can break the very matching rule you are testing

Filling a probe's prefix with a letter can push the token out of the pattern's word-boundary
anchor, so the rule under test never fires — the probe then reports a leak that does not exist
(and, worse, a *wider* leak than the one being hunted).

**Fix:** separate the token from the filler with a character that cannot be part of the token
(a space), and re-run the same probe with the other filler to confirm the two agree.

Symptom to recognise: the probe reports leaks at lengths where the rule demonstrably fires, i.e. the
"baseline is broken too" shape. Always include a **reference case** the rule is known to catch.

---

## Attributing a change to the right batch

In a sequence of batches touching the same file, "differs from baseline X" does **not** mean
"introduced by this batch" — X may already contain an earlier batch's change. Observed: a reviewer
attributed three behaviour changes to the newest rule when a baseline-diff showed them already
present before that rule existed.

**Fix:** layer the baselines and compare like-for-like.

| Comparison | Answers |
|:---|:---|
| `batch N-1 output` vs `batch N output` | what THIS batch changed |
| `batch 1 output` vs `batch N output` | the cumulative effect across the whole sequence |

When the two disagree, the per-batch comparison is the one that answers "did this batch introduce
it". Keep both columns in the report — the cumulative one is what the user cares about, the
per-batch one is what decides the next action.

**Corollary:** a reviewer's "this batch overstepped its scope" finding must be re-derived against the
*immediately preceding* baseline before it drives a fix. Scoping a fix to the cumulative diff
reverts an earlier batch's correct behaviour.

---

## Verifying a claim about behaviour, not about a proxy

When the claim is "shape X does not leak", the reference object is a case of shape X that **must**
leak under the unfixed code and must **not** leak under the fixed code. Assert both directions:

- the canary fragment is absent from the output, **and**
- the surrounding diagnostic text is still present (so absence means "removed", not "the whole
  message was dropped")

A probe that only asserts absence is satisfied by an implementation that discards the entire
message — which passes every leak test and destroys the feature the leak check was protecting.
Always assert the surviving text too.

---

## 6. Auditing a user-visible output surface: probe the real function, not a copy of its logic

Measured 2026-11-01 (裁决① fallback500). Three failures in one pass, each of which produced a
**confident verdict about the wrong thing**.

### 6a. Re-implementing the output assembly tests nothing

Writing the probe's own version of the production string assembly ("I'll just concatenate the
redacted text the same way the code does") measures the probe, not the code. When the production
code is later changed, the probe keeps exercising its own copy and keeps reporting the old shape.

**Fix:** call the real function and read the artefact it produced. When the surface is a chat
notice or a log line, capture it where the code hands it off (e.g. monkeypatch the buffer/sink
function, then read what was buffered) instead of reconstructing it.

### 6b. A function-local import overrides your monkeypatch of the module attribute

```python
# production
def try_activate_fallback(...):
    from agent.route_binding import bind_route_entry   # ← local import
    bound = bind_route_entry(agent, fb, prov, model)

# probe
import agent.chat_completion_helpers as H
H.bind_route_entry = lambda *a, **k: (...)          # ← never called: the name is rebound
```

The local import re-reads the module attribute at call time, so patching the *importing* module's
name has no effect. Patch the **defining** module instead:

```python
import agent.route_binding as RB
RB.bind_route_entry = lambda *a, **k: (...)
```

### 6c. A fake object missing one attribute returns early — and the probe reports "all clean"

The hand-made stub had `__getattr__` returning `None` for anything it did not define. The code
path then raised inside `None + 1`, the probe caught it, and the case was reported as
"no leak" because the captured output was empty.

This is the most dangerous shape of the five: **it returns the right answer for the wrong reason**.
Empty output contains no canary, so every leak assertion passes.

**Fix — make the probe prove it reached the code under test:**

- print an explicit reachability marker (`captured=True/False`, the object's type, the number of
  records) and **exit non-zero when the artefact was not captured**;
- print a sentinel like `<no-notice>` / `<err:...>` instead of an empty string, so a broken
  probe is visible in the output instead of looking like a pass;
- give the stub a `__getattr__` that raises `AttributeError` for unknown names (so the stub cannot
  silently answer `None` to a code path that expected a real value), and give it every attribute
  the path touches — count them by reading the function.

**Rule of thumb:** a probe that reports "0 leaks" must also report **how many cases it actually
executed**. A zero that comes from "nothing ran" and a zero that comes from "nothing leaked" look
identical in the output and mean opposite things.
