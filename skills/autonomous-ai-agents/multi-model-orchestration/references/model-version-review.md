# 模型版本复核 / 选型审计（fleet 多层）

复核「各层现在跑哪个模型、这些模型还活着吗、要不要换版本」的标准流程。适用于主模型、cron agent 任务、kanban worker、MOA 参考席与聚合器、delegation 子代理**任意组合**。

分层归属表（谁跟随主模型）在 SKILL.md 的「模型分层归属」一节 —— 先画那张图，再按本文件取证。

## 步骤 0：先答「要不要同步」——三层互不联动

**结论：不需要同步。** 各处模型是各自 pin 死的配置层，改主模型不会波及它们。但**这不等于不用复核**——复核要查的是各层自己的版本是否还可用、是否值得升级。

| 层 | 配置位置 | 是否跟随主模型 |
|---|---|---|
| 主会话 / 桌面端 / 微信 | `~/.hermes/config.yaml` → `model:` | ✅ 跟随 |
| cron（agent 模式任务） | `~/.hermes/cron/jobs.json` 每个 job 的 `model`/`provider` 字段 | ✅ 跟随（字段为空即跟随；`model_snapshot` 是历史遗留字段，**不是** pin） |
| Kanban 各 worker | `~/.hermes/profiles/<worker>/config.yaml` 的 `model:` | ❌ 不跟随（各 profile 独立） |
| MOA 参考席 + 聚合器 | `config.yaml` → `moa.presets.<name>.reference_models` / `.aggregator` | ❌ 不跟随（显式写死） |
| delegation（子代理） | `config.yaml` → `delegation.model` | ❌ 不跟随 |

**判据怎么拿**：Kanban dispatcher 给每个 worker 注入 `HERMES_PROFILE=<assignee>`，worker 在自己的 profile home 里读自己的 config → 与主会话 config 完全隔离；MOA 的 preset 是显式槽位，与 `model:` 段无引用关系。`hermes doctor` 会逐 profile 列出当前模型，可作回读确认。

## 二、

## 步骤 1：枚举所有被 pin 的模型 ID

```bash
# 主会话 + cron + MOA + delegation（顶层 config）
python3 - <<'PY'
import yaml, json, glob
d = yaml.safe_load(open("~/.hermes/config.yaml"))
out = {"model": d.get("model"), "delegation": d.get("delegation")}
moa = (d.get("moa") or {}).get("presets") or {}
for name, p in moa.items():
    out[f"moa.{name}.references"] = [f"{s.get('provider')}:{s.get('model')}" for s in (p.get("reference_models") or [])]
    out[f"moa.{name}.aggregator"] = f"{p.get('aggregator',{}).get('provider')}:{p.get('aggregator',{}).get('model')}"
print(json.dumps(out, ensure_ascii=False, indent=1))
PY

# kanban worker（每个 profile 各自 pin）
for p in ~/.hermes/profiles/*/config.yaml; do
  python3 -c "import yaml,json,sys;m=yaml.safe_load(open('$p')).get('model') or {};print('$p'.split('/profiles/')[1], m.get('provider'), m.get('default'))"
done

# cron 里真正 pin 住模型的 job（model 非空才算 pin；snapshot 只是历史快照）
python3 - <<'PY'
import json
jobs = json.load(open("~/.hermes/cron/jobs.json"))
jobs = jobs if isinstance(jobs, list) else (jobs.get("jobs") or list(jobs.values()))
if isinstance(jobs, dict): jobs = list(jobs.values())
for j in jobs:
    if isinstance(j, dict) and j.get("model"):
        print(j.get("id"), j.get("name"), j.get("provider"), j.get("model"))
print("total:", len(jobs), "| agent-mode:", sum(1 for j in jobs if isinstance(j,dict) and not j.get("no_agent")))
PY
```

**`model_snapshot` / `provider_snapshot` 不是 pin** —— 那是上次运行时用了哪个模型的记录。判定 pin 只看 `model` 字段是否非空。

## 步骤 2：逐个 ID 做存活实测（doctor 不算数）

`hermes doctor` 的 API Connectivity 只探 `/models` 端点可达性、**不发推理请求**。余额空、模型已下线的 provider 照样报 ✓。**绿灯不是可用性证据。**

用「1 token 真实推理」逐个探测：成功=200；`429 Insufficient balance`=账户侧断供；`400 Unsupported model`=厂商已下线该 ID（换同厂商其它型号）；`401`=端点或 key 不匹配（先核对 base_url 覆盖，再怀疑 key）。

```python
import json, urllib.request, urllib.error

env = {}
for line in open("~/.hermes/.env"):
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")

PROVIDERS = {  # provider -> (key_vars, openai_chat_url, anthropic_url)
    "deepseek":       (["DEEPSEEK_API_KEY"], "https://api.deepseek.com/v1/chat/completions", None),
    "zai":            (["GLM_API_KEY", "ZAI_API_KEY"], "https://api.z.ai/api/paas/v4/chat/completions", None),
    "kimi-coding-cn": (["KIMI_CN_API_KEY"], "https://api.moonshot.cn/v1/chat/completions", None),
    "xiaomi":         (["XIAOMI_API_KEY"], "https://api.xiaomimimo.com/v1/chat/completions", None),
    "alibaba-coding-plan": (["ALIBABA_CODING_PLAN_API_KEY", "DASHSCOPE_API_KEY"],
                            env.get("ALIBABA_CODING_PLAN_BASE_URL", "https://coding-intl.dashscope.aliyuncs.com/v1") + "/chat/completions", None),
    "minimax-cn":     (["MINIMAX_CN_API_KEY"], None, env.get("MINIMAX_CN_BASE_URL", "https://api.minimaxi.com/anthropic") + "/v1/messages"),
}

def probe(provider, model):
    keys, oai, ant = PROVIDERS[provider]
    key = next((env[k] for k in keys if env.get(k)), None)
    if not key:
        return f"{provider:20s} {model:26s} NO KEY"
    if ant:
        url, hdrs, body = ant, {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}, \
            {"model": model, "max_tokens": 1, "messages": [{"role": "user", "content": "hi"}]}
    else:
        url, hdrs, body = oai, {"Authorization": "Bearer " + key, "content-type": "application/json"}, \
            {"model": model, "max_tokens": 1, "messages": [{"role": "user", "content": "hi"}]}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return f"{provider:20s} {model:26s} {r.status} OK"
    except urllib.error.HTTPError as e:
        return f"{provider:20s} {model:26s} {e.code} {e.read().decode('utf-8','replace')[:90]}"
    except Exception as e:
        return f"{provider:20s} {model:26s} ERR {str(e)[:70]}"
```

**端点形状按 provider 走，别全用 OpenAI 形状**：anthropic_messages 协议的 provider（如 `minimax-cn`）要用 `/v1/messages` + `x-api-key` 头，用 Bearer + `/chat/completions` 会失败。

**端点分叉陷阱**：`.env` 里的 `*_BASE_URL` **覆盖** provider 默认端点。同一个 key 在默认国际端点 401、在 `.env` 指向的国内端点 200 是常态 —— 探测前先 `grep '^<PREFIX>_BASE_URL=' ~/.hermes/.env` 确认实际用的哪个端点，否则会误判 key 失效。丢失该 env 覆盖会让整条 provider 链路立刻 401。


3. **ID 大小写**：厂商文档里的展示名（如 `MiMo-V2.6-Flash`）会 400，可用 ID 是全小写。配置前用完整 ID 探一次。


**同一把 key 可能覆盖多处**：`GLM_API_KEY` 与 `ZAI_API_KEY` 可能是同一把；全局 `.env` 与各 profile 的 `.env` 副本也可能同值 → 一次充值同时恢复该厂商的 worker 与 MOA 席。

**缓存里的模型清单会骗人**：`~/.hermes/provider_models_cache.json` 与 `hermes status` 可能仍列着已下线的 ID。以实测返回码为准，清单只用来**发现候选**。

## 步骤 3：用外部基准给存活模型排位（可选，但换版本前必做）

公开编码基准（DeepSWE 等）的官网 HTML 只渲染部分行；**结构化数据在 artifacts 端点**：

| 数据 | 端点 |
|:--|:--|
| 当前版榜单（70 配置，含 effort 档位） | `https://deepswe.datacurve.ai/artifacts/v1.1/leaderboard-live.json` |
| 旧版榜单 | `https://deepswe.datacurve.ai/artifacts/v1/leaderboard-live.json` |
| 逐 trial 明细（可自算 pass@1） | `https://deepswe.datacurve.ai/artifacts/v1/trials.json` |

字段：`pass_at_1` / `ci_lo` / `ci_hi` / `median_cost_usd` / `median_output_tokens_to_pass` / `median_duration_seconds` / `median_peak_context_tokens` / `reasoning_effort`。取数时按 `model` + `reasoning_effort` 分组，别只按 `model` 聚合（同一型号不同 effort 分数差异大）。

**跨榜单版本不可比**：v1 与 v1.1 的任务集与校验管线不同（v1.1 换了隔离校验），同一型号两版分数可差一个数量级。**只在同一版本内横比**，跨版本引用一律标注版本号。

**基准没收录的型号没有数据** —— 别用「榜单上没有」推断能力差，只能说无据；此类型号的决策依据是实测 + 成本 + 上下文窗口，不是排名。

**基准是编码基准**：MOA 聚合席、评审席做的是观点综合与方案评审，编码 pass@1 与之弱相关；给聚合席选型时，优先看**稳定性与成本**，别照编码排名上 max 档。

## 步骤 4：给结论（交付形态）

按「实测可用性 × 基准数据 × 建议」三列给表，并**按对象分层**（断供修复 / 版本升级 / 明确不动），每条注明依据。

- 断供项（429/400）优先于版本升级项：断供是故障，升级是优化。
- 升级项要同时给出「旧型号分数 → 新型号分数」和成本/时延变化，且换型号必须**同厂商端点实测 200** 才算可换。
- 明确写「不建议动」的对象及其理由（例：聚合席留在最便宜的稳定档，不为编码排名上 max）。
- 修复与升级分开执行、一次只推进一个对象；每项改完即用步骤 2 的探测复验。


### 交付形状（用户偏好）

- **表格优先**：每层一张表，列 = 当前配置 / 实测可用性 / 基准数据 / 建议。
- **一次只推进一个对象**：多对象决策给编号选项 + 「我的倾向」列，推荐项排第一；用户回「按推荐执行」即授权默认组合。
- 每步执行后贴**真实输出**（diff、sha256、E2E 实跑结果），不写「已验证」而不给证据。
- 改配置前备份 + 记 sha256；改后回读 + diff 验证「只改了预期的行」。
- 改 worker 模型后必做 E2E：真 spawn 该 profile 跑一句，并确认回复落在**该 profile 自己的** state.db。
- 诚实标注：`⚠️ 未验证`、`n=1 样本`、`样本不足`。

## 判别清单

| 现象 | 真实含义 | 别做的事 |
|:--|:--|:--|
| doctor 全 ✓ | 只证明 `/models` 端点可达 + key 存在 | 别当「模型可用」结论 |
| 429 insufficient balance | 账户侧断供，需充值 | 别去查端点/模型名 |
| 400 Unsupported model | 厂商下线该 ID | 别以为 key 失效或余额不足 |
| 401 | 端点或 key 不匹配 | 别先怀疑模型名 |
| 缓存清单有、实测 400 | 清单过期 | 别信缓存 |
| 榜单无该型号 | 无基准数据 | 别当成能力差 |
