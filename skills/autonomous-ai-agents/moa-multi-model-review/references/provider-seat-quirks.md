# Provider 席位「运行期」怪癖（载荷/上限类）

与命名无关的席位故障：配置全对、密钥有效、席位照样不出结果。命名问题见 `provider-naming.md`。

## 新一代模型：默认 effort 慢过参考席超时 → 静默掉席

### 症状

换席模型后整轮**席数变少**，但日志里**没有** `MoA reference model ... failed` 行、没有错误码——该席就像不存在。最容易被误判成「模型下线了」或「改坏了配置」。

### 机制

参考席有单席超时（默认 120s，`auxiliary.moa_reference.timeout`）。新一代模型的**默认** effort 常常是 `max`（厂商默认），而 Hermes 参考席**不发** `reasoning_config` 时就走厂商默认 → 实测耗时可能远超超时。

实测：换 `kimi-k3.1-pro` 后默认档 149s（超 120s）→ 掉席；显式 `reasoning_effort: high` 后 48s → 正常出文。同一模型 `max` 档 130s 且产出为空。

### 诊断顺序

1. 先确认是**超时**而不是**报错**：查 `agent.log` 有无该席的 `failed` 行。**没有 failed 行 + 席数变少 = 超时**（有 failed 行 = 别的机制，见上文各节）。
2. 按**新模型的默认档**（不显式传 effort）实测端到端耗时，与 `auxiliary.moa_reference.timeout` 比。
3. 超时则给该席显式钉一个**合法且更快**的档位。

### per-slot 写法

`reasoning_effort` 放在席内，与 `provider`/`model` 同级：

```yaml
reference_models:
  - provider: kimi-coding-cn
    model: kimi-k3.1-pro
    reasoning_effort: high
```

### 两条硬规则

- **effort 档位写错会被静默降级，不会报错**：Hermes 的 clamp 取「最近更弱」——模型只认 `low/high/max` 而你写 `medium`，它会落到 **low**（更弱，不是更强）。**显式写合法档位**，不要靠猜。
- **max 档不等于最强**：实测 `max` 130s 且正文为空。高档位可能既慢又产出退化。

### 验收

换版后真跑一轮，读最新 `moa-traces/*.jsonl` 确认**逐席** `err=None` 且 out_len>0；数有效席必须**读内容**，不能只数席位。辅以 `agent.log` 的 `moa_reference: using` 计数增量（应 = 席数）与 `fan-out skipped` 计数（应不变）。

---

## MiniMax：`400 invalid params, context window exceeds limit (NNNN)`

### 症状

某席在长载荷轮次缺席，日志里是一行硬 400：

```
MoA reference model minimax-cn:minimax-m2.7 failed: Error code: 400 -
{'type':'invalid_request_error','message':'invalid params, context window exceeds limit (2013)'}
```

### 机制（为什么重跑不会自愈）

1. 括号里的数字是**超出量**，不是上限——可能只有几千 token，属于「刚擦线越过」。
2. MiniMax 这个报错**只报超出量、不报上限值**，Hermes 因此学不到真实窗口。
3. `agent/turn_overflow.py` 对 minimax provider 有专门分支，命中后**保持原 `context_length`、不压缩、不重试**（`Provider reported overflow amount only; keeping context_length at N tokens`）。

→ 该席呈现**确定性缺席**。反复重派消耗的是预算，不是运气。

### 诊断顺序（先证账户，再谈载荷）

**第一步永远是极小探测请求**，用返回码把「账户侧」和「载荷侧」切开：

```bash
python3 - <<'PY'
import json, os, urllib.request, urllib.error
env = dict(l.strip().split("=", 1) for l in open(os.path.expanduser("~/.hermes/.env"))
           if "=" in l and not l.strip().startswith("#"))
env = {k.strip(): v.strip().strip('"').strip("'") for k, v in env.items()}
key = env["MINIMAX_CN_API_KEY"]

def probe(url, headers, label):
    body = json.dumps({"model": "MiniMax-M2.7", "max_tokens": 16,
                       "messages": [{"role": "user", "content": "只回复两个字：收到"}]}).encode()
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            print(label, "HTTP", r.status, "OK")
    except urllib.error.HTTPError as e:
        print(label, "HTTP", e.code, e.read().decode("utf-8", "replace")[:200])

probe("https://api.minimaxi.com/anthropic/v1/messages",
      {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
      "[anthropic-compat]")
probe("https://api.minimaxi.com/v1/text/chatcompletion_v2",
      {"Authorization": "Bearer " + key, "content-type": "application/json"},
      "[native v1]")
PY
```

**读法**：两者都 `200` → 账户/密钥/端点/额度全部正常，故障**只在载荷规模**，不要再往账户方向查。
**注意**：`200` 只证明「极小载荷可用」，**不证明**大载荷可用。

### 窗口解析不是 bug

`agent/model_metadata.py` 的 `DEFAULT_CONTEXT_LENGTHS` 里有 `"minimax": 204800`（另有 `"minimax-m3": 1000000`）；`minimax-m2.7` 经 `_longest_key_match` 子串匹配命中 `minimax` → **204,800**，与厂商文档给的 M2.x 窗口一致。所以问题不是「窗口配错」，而是**实际载荷擦线越过了 204,800**。

### 缓解选项（均未实测，动前单独验证）

| # | 做法 | 依据 |
|:--|:-----|:-----|
| ① | 给该模型设更小窗口覆盖 `model.context_length` | 源码注释明示该键存在：`Set model.context_length in config.yaml to override`；窗口调小 → 裁剪预算留更多余量 |
| ② | 该席改走原生 v1 端点（OpenAI 兼容） | 报错形态不同，可能不触发「保持原值」分支；该端点实测同样 `200` |
| ③ | 接受该席缺席，按实际到场席位数记分母 | 零改动；但须在结论里写明有效席 ≤ N-1 |

### 通用规则

- **席位缺席要按机制归类，不要按单次运行判死**：同一席可能先后呈现「transport 超时后重试成功」「硬 400」「无告警的空产出」三种形态。
- **先换同厂商模型变体，再考虑删席**：删席是最后手段。
- **审计席位必须区分「额度类」与「载荷类」故障**：前者的返回码与文案与后者完全不同；把载荷类误判成额度类，会让用户去充值解决一个与钱无关的问题。
