# Provider reasoning-effort support (measured 2026-09)

Hermes' internal ladder is wider than any provider wire. `agent/reasoning_effort.py`
clamps per provider: verbatim if supported, else the nearest WEAKER level. A provider
with no mapping ignores the setting entirely — the config key still reads as a real
knob but changes nothing. Probe before writing.

## Matrix

| Provider / model | Accepted levels | Notes |
|---|---|---|
| deepseek (v4-flash / v4-pro) | low, medium, high, max | `DEEPSEEK_V4_EFFORTS`; plugin maps effort → top-level `reasoning_effort` + explicit `thinking`. Verified live: reasoning_tokens scale with the level. |
| zai / glm-5.3, glm-5.3-flash | **low, high, max** | `medium` is REJECTED: HTTP 400 `This model always engages in thinking and cannot be disabled; please use low, high, or max`. `GLM53_EFFORTS` in `agent/reasoning_effort.py` still lists `medium` — Hermes does not pre-clamp it, so a bad level reaches the wire. |
| zai / glm-5.2 | high, max | `GLM52_EFFORTS`; floor is `high`, lower requests clamp up. |
| zai / glm-5.1 and older | none (thinking on/off only) | `_glm_5_2_reasoning_effort` gates on 5.2/5.3 tokens; anything earlier only gets `extra_body.thinking`. Measured: low=960 / high=665 reasoning tokens — no monotonic relation, i.e. the level is inert. |
| kimi-coding-cn / kimi-k2.6 | low, medium, high | `KIMI_K2_EFFORTS`. Moonshot treats `thinking` and `reasoning_effort` as mutually exclusive (400 on both). |
| kimi / k3 | low, high, max | `KIMI_K3_EFFORTS`; `medium→high`, `xhigh→max`. |
| minimax / M2.x | none | Plugin only maps `reasoning_split` + thinking adaptive/disabled, and only on the global OpenAI base URL for M3. M2.x effort is decorative. |
| minimax / M3 | thinking control only | Same plugin path; no level grading. |
| xiaomi / mimo-* | none | No reasoning mapping in the provider plugin; responses report `reasoning_tokens=0`. |
| alibaba-coding-plan / qwen* | none | No mapping in the plugin; the model's own thinking depth applies. |

## Probing method (do this, don't trust the table)

```bash
python3 - <<'EOF'
import json, urllib.request, yaml, os
key = yaml.safe_load(open(os.path.expanduser('~/.hermes/profiles/architect/config.yaml')))['providers']['z.ai']['api_key']
for effort in ('low', 'medium', 'high'):
    body = json.dumps({'model':'glm-5.3-flash','messages':[{'role':'user','content':'简述快排，200字内'}],
                       'max_tokens':1500,'reasoning_effort':effort}).encode()
    req = urllib.request.Request('https://api.z.ai/api/paas/v4/chat/completions', data=body,
        headers={'Authorization': f'Bearer {key}','Content-Type':'application/json'})
    try:
        u = json.load(urllib.request.urlopen(req, timeout=120)).get('usage', {})
        print(effort, 'OK reasoning=', (u.get('completion_tokens_details') or {}).get('reasoning_tokens'))
    except Exception as e:
        body = getattr(e, 'read', lambda: b'')()[:120]
        print(effort, 'FAIL', body)
EOF
```

A single call per level is noisy — treat 400s as decisive and token counts as a hint.

## Context windows that matter here

| Model | Hermes-resolved window | Measured |
|---|---|---|
| minimax-m2.7 | 204,800 | **400** on a real MoA advisor payload (see below). |
| minimax-m3 / MiniMax-M3 | 1,048,576 | 212,173 input tokens on a real call. |
| mimo-v2.5 / mimo-v2.5-pro | 1,048,576 (both) | — |

⚠️ **Probe-design warning (corrected 2026-09-14).** The boundary probe behind the numbers
above built its payload by repeating ONE 20-char sentence ~20,000× — pathological filler,
nothing like a real advisor payload. Same payload, same endpoint, same headers:

| Probe | Sent | Reported `input_tokens` |
|---|---|---|
| A m2.7 | 375,000 chars | 196,471 (matches ~0.5267 tok/char) |
| **B m2.7** | 405,000 chars | **15,960** (~7.5% of the expected ~213K) |
| C M3 | 405,000 chars | 212,173 (matches) |

B is unexplained: either the provider silently truncated the over-window request, or it
collapsed the repeated text server-side. Either way, two rules follow:

1. **HTTP 200 from this endpoint is NOT proof the payload was accepted.** Compare
   `usage.input_tokens` against the expected size before claiming acceptance.
2. Do not cite A/B/C as window-acceptance evidence at all — use varied text, and treat
   the real-load MoA logs (the m2.7 400s) as the authoritative evidence.

The `minimax-m2.7` 400 class is **NOT** avoided by sizing the seat's window honestly —
measured 2026-09-13 the trim FIRED and the call still 400'd:

```
MoA reference minimax:minimax-m2.7: estimated 183366 tokens exceeds budget 176128
(window 204800, output reserve 8192); dropped 19 oldest message(s).
→ 400 invalid params, context window exceeds limit (2013)
```

So `estimate_messages_tokens_rough` **under**-estimates on tool-log/JSON-shaped
payloads (it over-estimates on repeated/plain Chinese prose — a single synthetic
filler sample measured 1.90×), while `_trim_messages_for_reference` trusts it. The budgets
(`_REFERENCE_TOOL_RESULT_BUDGET = 4000`, `_REFERENCE_DEFAULT_OUTPUT_RESERVE = 8192`,
`_REFERENCE_TRIM_SAFETY_FRACTION = 0.10`) are hardcoded — there is NO config knob to
fix this. On a long conversation the m2.7 seat is therefore a **deterministic**
failure, not an occasional one; use a 1M-window model for that seat, or drop it.

## Platform-side rejections (not a Hermes bug)

`xiaomi/mimo-v2.5` returned `The request was rejected because it was considered high
risk` on 2/2 MoA advisor calls with the real payload, while direct API calls with
clean, credential-shaped, and long Chinese payloads all succeeded — so the trigger is
platform-side and could not be reproduced locally. The same seat on `mimo-v2.5-pro`
succeeded on its first real MoA call. Do not conclude "delete the seat" from one model
variant; swap the variant first (cheap) and only delete after the replacement also fails.

## A seat can fail WITHOUT logging a failure

`MiniMax-M3` (1M window, so no trim, no 400) returned empty/no usable content on a real
MoA round, yet `grep 'MoA reference model.*failed'` found nothing — the seat rendered as
a placeholder in the aggregated context. The same model answered normally on 5/5 direct
calls AND 3/3 calls through `_run_reference` on the real code path (2K–500K char
payloads, with system + multi-turn). Verdict: **`insights`/failure-grep are not enough;
also read the reference block in the turn's MoA context** — an empty seat is silent.
Root cause undetermined; re-test on a small-context session before concluding anything
permanent (that round ran at ~260K conversation tokens, an extreme payload).
