# Kimi CN & Xiaomi MiMo Provider Quirks

## Kimi CN (`kimi-coding-cn`)

**Endpoint:** `https://api.moonshot.cn/v1`  
**Env var:** `KIMI_CN_API_KEY`  
**Key format:** `sk-...`

### Available models (live `/v1/models` probe)
- `kimi-k3.1-pro` ★ recommended — ctx **1,048,576**；effort 仅 `low|high|max`（**无 medium**），厂商默认 = `max`
- `kimi-k3.1-pro-highspeed`
- `kimi-k3` — ctx 1M
- `kimi-k2.7-code` / `kimi-k2.7-code-highspeed`
- `kimi-k2.6` — ctx 262,144（已被 K3.1 取代）
- `moonshot-v1-auto` / `moonshot-v1-8k` / `moonshot-v1-32k` / `moonshot-v1-128k`
- `moonshot-v1-8k-vision-preview` / `moonshot-v1-32k-vision-preview` / `moonshot-v1-128k-vision-preview`

**显示名 ≠ API ID**：ID 全小写；`Kimi-K3.1-Pro` 之类的显示名形式一律 404。

### `hermes status` doesn't show it
The default `hermes status` checks for `KIMI_API_KEY` (international), not `KIMI_CN_API_KEY`. This does NOT mean the key is missing — the CN endpoint just uses a different env var name.

### Key 来源：走 env，不要写进 providers 节
`provider: kimi-coding-cn` **是可用名**（实测 qa-engineer 与 MOA 席均跑通）。把 key 写进 `providers.kimi-coding-cn.api_key`（inline）会解析不到 → 401。**修法：key 放 `~/.hermes/.env` 的 `KIMI_CN_API_KEY`，provider 名保持 `kimi-coding-cn`。** 改成别的 provider 名会让 `model.provider` 与实际路由不一致。

### effort 档位会拖过 MOA 席超时
`kimi-k3.1-pro` 不显式设档就走厂商默认 `max`，实测真实题 **149s** > MOA 参考席超时 120s → **静默掉席（无告警）**。显式 `high` → 48s。`effort=max` 还会产出空 content（思考 token 吃满预算）。

### 已知不稳定
Kimi K2.7-code 曾有较高 crash 率（protocol violation — 未调用 `kanban_complete` 就退出）。用 `fallback_providers` 缓解。

---

## Xiaomi MiMo (`xiaomi`)

**Endpoint:** `https://api.xiaomimimo.com/v1`  
**Env var:** `XIAOMI_API_KEY`
- `mimo-v2.6-flash` ★ current — `mimo-v2.5` 全系已下线（400 Unsupported）
- `mimo-v2.omni` (vision)

### `supports_health_check=False`
The plugin declares `supports_health_check=False` because `/v1/models` returns 401 even with a valid key. This means:
- `hermes status` → does NOT show Xiaomi in the provider list
- `hermes auth list` → does NOT show it
- **The key CAN still be valid** — test via direct curl to `/v1/chat/completions`

### 档位是空转的
MiMo 全系不收 reasoning 档位（设了也不改变行为），所以换版本时**不需要**设 effort——但模型版本本身仍要换（旧版已下线）。

### Fast inference
MiMo 明显快于其它 worker（实测 18s 级别 vs GLM 数十秒）。

### Use with Kanban
Create profile:
```bash
hermes profile create data-engineer --clone-from default
hermes config set model.provider xiaomi --profile data-engineer
hermes config set model.default mimo-v2.6-flash --profile data-engineer
hermes config set model.base_url '' --profile data-engineer
```

> ⚠️ 改完 `config.yaml` **不等于改完**：该 profile 的 `SOUL.md` 首行写着「运行于 <模型>」，机器人自报模型读的是那里。改版本必须同步改 SOUL.md，且**旧会话不会自动更新**（SOUL.md 每会话读一次）→ 改完要新建会话才生效。完整四层流程见 `multi-model-router` 的 `references/model-version-change-procedure.md`。
