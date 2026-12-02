# DashScope China Endpoint Fix

## Problem

DashScope API key (format `sk-ws-H.xxxxx`) works perfectly with curl against `dashscope.aliyuncs.com` but Hermes `alibaba`/`dashscope` providers hit `dashscope-intl.aliyuncs.com` and return 401 "Incorrect API key provided."

## Root Cause

Hermes' built-in `alibaba` and `dashscope` providers hardcode the international endpoint. China-market DashScope keys only work against `dashscope.aliyuncs.com`.

## Diagnostic

```bash
# Test key against China endpoint directly
curl -s -w "\nHTTP_CODE:%{http_code}" \
  "https://dashscope.aliyuncs.com/compatible-mode/v1/models" \
  -H "Authorization: Bearer $DASHSCOPE_API_KEY"

# If this returns 200, the key is valid — it's an endpoint routing problem.
```

## Fix

```bash
# 1. Use 'alibaba' provider (not 'dashscope' or 'custom:dashscope-cn')
hermes config set model.provider alibaba --profile solution-strategist

# 2. Override base_url to China endpoint
hermes config set model.base_url "https://dashscope.aliyuncs.com/compatible-mode/v1" --profile solution-strategist

# 3. Set api_key directly (env var resolution may fail with alibaba provider)
#    Method A: hermes config set (may redact long values)
hermes config set model.api_key "sk-ws-H.xxxxx" --profile solution-strategist

#    Method B: execute_code to inject key without redaction
#    Read from .env and write to config.yaml programmatically
```

## What Does NOT Work

- `provider: dashscope` — hardcodes international endpoint, `base_url` override ignored
- `provider: custom:dashscope-cn` — unrecognized without `providers.*` config, and even with it, api_key resolution is unreliable
- `model.api_key: env:DASHSCOPE_API_KEY` — env var resolution broken in alibaba provider context
- Setting `DASHSCOPE_API_KEY` in shell before running hermes — provider ignores it

## `alibaba-coding-plan` IS usable（实测推翻旧结论）

本文件早前断言「`alibaba-coding-plan` 硬编码国际端点、不可用」——**已被实测推翻**：

- `provider: alibaba-coding-plan` + key 放 `~/.hermes/.env` 的 `ALIBABA_CODING_PLAN_API_KEY` **可用**。
- `~/.hermes/.env` 里的 `ALIBABA_CODING_PLAN_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1` **覆盖 provider 默认端点**，把请求导向国内站。
- **丢失这个 env 变量 → 请求落到国际端点 → 401**（key 是国内站的，国际端点不认）。所以排查 401 时第一件事是 `grep '^ALIBABA_CODING_PLAN_BASE_URL=' ~/.hermes/.env` 确认它在，而不是换 provider 名。
- 实测：`qwen3.8-flash` 走该国内端点 200 OK（18s），比旧的 `qwen3.7-plus`（37s）更快。

> 端点分叉是**配置问题不是 provider 问题**：换 provider 名去绕，会让 `model.provider` 与实际路由不一致，且掩盖真正的 env 缺失。

## Key Format Clue

## Arrears (Account Overdue)

If you get HTTP 400 "Access denied, please make sure your account is in good standing" with error code `Arrearage`, even for previously-working models like `qwen-plus`:

- **All DashScope models are blocked** — the entire account is in arrears
- Top up at https://dashscope.aliyun.com/ (阿里云百炼控制台)
- After topping up, `qwen3.7-max` should work immediately

## Model Name Quick Reference

| Model | Status | Notes |
|-------|--------|-------|
| `qwen3.8-flash` | ✅ current | 实测 18s；solution-strategist / MOA 席 / 兜底链在用 |
| `qwen3.8-max` | ✅ | 旗舰档，成本高 |
| `qwen3.7-plus` | ✅ | 旧版，仍可用但已被 3.8-flash 取代 |
| `qwen-plus` | ✅ Free tier | Works without payment as of 2026-06 |
| `qwen-plus-latest` | ⚠️ Needs payment | Aliased version needs active payment |
| `qwen-max` | ❌ Too small | ~32K context, below Hermes 64K minimum |
| `qwen-flash` | ✅ | Budget option |

**模型 ID 全小写**，大写/混合形式一律 400 或 404。

Diagnose available models directly:
```bash
curl -s "https://dashscope.aliyuncs.com/compatible-mode/v1/models" \
  -H "Authorization: Bearer $DASHSCOPE_API_KEY" | python3 -c "import sys,json; [print(m['id']) for m in json.load(sys.stdin)['data'] if 'qwen' in m['id'].lower()]"
```

## Key Format Clue

China-market keys have a `H.` segment: `sk-ws-H.REYRPEY.xxxxx`
International keys lack the `H`: `sk-xxxxxxxxxxxx`
