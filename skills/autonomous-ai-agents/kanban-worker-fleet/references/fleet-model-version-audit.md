# Fleet 模型版本审计与换版：探针配方与逐厂商实测表

适用于「换某厂商全线模型」「换版后重新确认还能跑」「审计各层模型选型」三类任务。
本文件只放**配方与对照表**；判断纪律见 SKILL.md「模型版本审计与换版」一节。

## 一、通用探针（唯一可信的可用性判据）

`hermes doctor` 只探 `/models` 可达性，**不发推理请求**——余额空/模型下线/key 失效它都报 ✓。
所以每个候选 ID 都要自己发一次真实 chat。

```python
# 通用探针骨架：把 URL / KEY_ENV / MODEL 换掉即可
import json, os, urllib.request, urllib.error, time

env = dict(l.strip().split("=", 1) for l in open(os.path.expanduser("~/.hermes/.env"))
           if "=" in l and not l.strip().startswith("#"))
env = {k.strip(): v.strip().strip('"').strip("'") for k, v in env.items()}

def probe(url, headers, model, label, max_tokens=64, timeout=180):
    body = json.dumps({"model": model, "max_tokens": max_tokens,
                       "messages": [{"role": "user", "content": "只回复两个字：收到"}]}).encode()
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode())
            u = d.get("usage", {})
            print(f"{label:24s} HTTP {r.status} {time.time()-t0:5.1f}s "
                  f"out={u.get('completion_tokens')} finish={d['choices'][0].get('finish_reason')}")
            return d
    except urllib.error.HTTPError as e:
        print(f"{label:24s} HTTP {e.code} {time.time()-t0:5.1f}s "
              f"{e.read().decode('utf-8','replace')[:200]}")
    except Exception as e:
        print(f"{label:24s} ERR {type(e).__name__}: {e}")
```

**读探针结果的三条规则**：

1. `max_tokens` 给小时，正文可能为空而 `finish_reason=length`——**空正文不等于模型坏**。用 512/1024/4096 各跑一次区分「预算截断」与「真故障」。
2. 同一个模型在**不同 max_tokens** 下会给出不同的 `usage.output_tokens`——它反映的是**思考 token 占比**，不是模型是否可用。
3. 探测文本必须**每次不同**（如带时间戳），不要用同一句重复上万次——服务端会做去重/压缩，测出来的是假的载荷量。

## 二、逐厂商端点与 ID 探针

| 厂商 | 端点 | key 环境变量 | ID 大小写 |
|:---|:---|:---|:---|
| DeepSeek | `https://api.deepseek.com/v1` | `DEEPSEEK_API_KEY` | 全小写 |
| Z.AI | `https://api.z.ai/api/paas/v4` | `ZAI_API_KEY` / `GLM_API_KEY` | 全小写 |
| Kimi CN | `https://api.moonshot.cn/v1` | `KIMI_CN_API_KEY` | **全小写** |
| MiniMax | `https://api.minimaxi.com/anthropic/v1/messages` | `MINIMAX_CN_API_KEY` | 区分大小写 |
| Xiaomi MiMo | `https://api.xiaomimimo.com/v1` | `XIAOMI_API_KEY` | **全小写** |
| Alibaba Qwen | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `ALIBABA_CODING_PLAN_API_KEY` | 全小写 |

**大小写是最常见的换版失败点**：厂商展示名（`MiMo-V2.6-Flash`、`Kimi K3.1 Pro`）不等于 API ID（`mimo-v2.6-flash`、`kimi-k3.1-pro`）。展示名写法会拿到 400 Unsupported / 404 Not found。
→ 写进配置前，先用 `/models` 列表或探针把**精确 ID** 确认下来。

**Alibaba 国际端点会 401**：`.env` 里的 `ALIBABA_CODING_PLAN_BASE_URL` 覆盖默认值指向国内端点，大陆 IP 下必须走国内端点。`/models` 列表**不完整**（可能缺你想要的模型），列表里没有不等于模型不存在。

## 三、返回码 → 含义对照

| 码 | 含义 | 下一步 |
|:---|:---|:---|
| 200 + 正文 | 可用 | 接着测**真实耗时**（见下） |
| 200 + `finish=length` + 正文空 | 预算截断 | 放大 max_tokens 重测，别当故障 |
| 400 `Unsupported model` | ID 写错/模型下线 | 拉 `/models` 重新确认 ID |
| 404 `Not found` | ID 拼写或大小写错 | 同上 |
| 400 `context window exceeds limit (N)` | **载荷超窗**（括号是超出量） | 换同厂更强/大窗变体，或缩载荷 |
| 401 | key/端点不匹配 | 查端点是不是国际站、key 是否该 provider |
| 429 `Insufficient balance` | 账户欠费 | 充值后重试；**与载荷无关** |

**余额类与载荷类必须切开**：前者找用户充值，后者找降载荷/换模型。把载荷类误报成「余额不足」会让用户为一个跟钱无关的问题去充值。

## 四、effort 阶梯与默认档（换版必查）

新一代模型的合法 effort 集合与默认档会变，且**默认档可能比旧模型慢数倍**。

| 模型 | 合法 effort | 默认档 | 实测耗时 | 结论 |
|:---|:---|:---|:---|:---|
| `glm-5.3` | low/high/max | — | — | **不接受 medium** |
| `kimi-k3.1-pro` | low/high/max | **max** | 默认 149s / high 48s / max 130s(空产出) | MOA 席**必须显式钉 high** |
| `qwen3.8-flash` | 无需设置 | — | 18s | 旧 `qwen3.7-plus` 37s，更快 |

**三条硬规则**：

1. **Hermes 的 effort clamp 取「最近更弱」**——你写 `medium` 而模型只认 low/high/max 时，它会静默落到 **low**（更弱，不是更强）。不要靠猜，直接显式写合法档位。
2. **MOA 参考席有 120s 超时**（`auxiliary.moa_reference.timeout`）。新模型默认档实测耗时超过它 → 该席**静默掉席**，整轮席位数变少。
3. **max 档可能产出空正文**——不是「档位越高越好」。

## 五、MOA 席换版清单

改 `moa.presets.<name>.reference_models` 里某席的模型时，逐项过：

| # | 检查 | 判据 |
|:--|:---|:---|
| 1 | 新 ID 探针 200 | 真实 chat，不是 doctor |
| 2 | **默认档**实测耗时 | ≤ 参考席超时（默认 120s）；超了就显式钉 `reasoning_effort` |
| 3 | 显式 `reasoning_effort` 的档位在该模型合法集内 | 否则静默降级到更弱档 |
| 4 | 新模型 context_length ≥ 典型载荷 | 席位收整个会话的裁剪视图，窗口小的席在长会话里是确定性失效 |
| 5 | 改完 `hermes moa list` 显示正确 | 配对检查：provider 名必须与认证池完全一致 |
| 6 | 真跑一轮 MOA，trace 里**逐席** out_len>0 且 err=None | 数有效席必须**读内容**，不能只数席位 |

**reference_models 里的 per-slot 写法**（`reasoning_effort` 放在席内，与 provider/model 同级）：

```yaml
reference_models:
  - provider: kimi-coding-cn
    model: kimi-k3.1-pro
    reasoning_effort: high
```

## 六、worker profile 换版清单

1. `hermes config set model.default <新ID> --profile <profile>` → 再 `hermes config get model.default --profile <profile>` 回读
2. **effort 单独改**：`agent.reasoning_effort`（worker 自己的档位）；`delegation.reasoning_effort` 是另一节，**别混**
3. 查看板卡有没有独立覆盖：`SELECT id, model_override, provider_override FROM tasks WHERE model_override IS NOT NULL OR provider_override IS NOT NULL` → 有就得一并处理
4. 端到端：`hermes --profile <p> chat -q '只回复OK'` → 在**该 profile 自己的 state.db** 里确认回复原文
5. 残留在别处：`grep -rn '<旧ID>' ~/.hermes/config.yaml ~/.hermes/profiles/*/config.yaml`

**兜底链（`fallback_providers`）与「主选型」是两回事**：兜底链的职责是「主模型挂了换一个可用模型」，只要那档实测可用就不必跟主选型同步。改主选型时**不要顺手改兜底链**，除非用户明确要求统一。

## 七、跨层一致性扫描

换完跑一遍，确认没留旧版残留：

```bash
grep -rn '<旧模型ID>' ~/.hermes/config.yaml ~/.hermes/profiles/*/config.yaml ~/.hermes/cron/jobs.json
```

`jobs.json` 里的 agent job 若 `model` 为空则**跟随主模型**——主模型一换，这批 cron 全部跟着换，这是**隐式副作用**而非显式配置，报结论时要说清楚。
