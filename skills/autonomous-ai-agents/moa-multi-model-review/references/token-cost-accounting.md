# MOA 成本量化（什么进载荷、怎么量、怎么省）

用于回答「这次 MOA 到底花了什么」以及「改 X 能不能省钱」。**先量再改**，不要凭感觉归因。

## 载荷里有什么（决定谁能省钱）

参考席视图由 `_reference_messages()` 构造（`agent/moa_loop.py`）：

| 进参考席 | 不进参考席 |
|:---------|:-----------|
| 用户/助手纯文本轮 | **system prompt 整段**（含 MEMORY.md / USER PROFILE 记忆文件、工具 schema） |
| 工具调用渲染成 `[called tool: name(args)]` 行 | tool-role 消息与 tool_calls 数组 |
| 工具结果折叠为头尾各 2,000 字符预览 | — |
| 用户消息上挂的注入块（如 `<memory-context>` 记忆召回） | — |

推论：**改记忆文件不影响 MOA 成本**（它在 system prompt 里，被丢弃）；**记忆召回块影响成本**（它在用户消息里，×N 席）。

`/moa` 一次性路径的聚合器另算：它的提示词是「指令 + 原始用户提问 + 参考输出」，没有 transcript、没有 system prompt → 聚合器不是成本大头，N 席 fan-out 才是。

## 量化命令

### 1. 单席 fan-out 载荷（粗估，来自日志）

```bash
grep -E "MoA reference .*: estimated .* tokens exceeds budget" ~/.hermes/logs/agent.log | tail -5
```

输出形如 `estimated 183366 tokens exceeds budget 176128 (window 204800, output reserve 8192); dropped 19 oldest message(s)`。

**陷阱**：这行只在载荷**超出预算**时才打印——grep 无输出 **不等于** 载荷小，只说明没触发裁剪。要判断正常轮次的量级，看 `usage.input_tokens`，不看这行。

### 2. 记忆召回块的真实占量（来自实际发送字节）

Hermes 把「线上真实发送的字节」存在 state.db 的 `messages.api_content`（`build_api_messages` 用 `api_content` 替换 `content` 上线）。直接按会话统计：

```python
import sqlite3, re
sess = '<session_id>'  # 见下方查询
db = sqlite3.connect('~/.hermes/state.db')
mem = re.compile(r'<memory-context>[\s\S]*?</memory-context>')
rows = db.execute("SELECT id, role, api_content FROM messages WHERE session_id=? ORDER BY id", (sess,))
total = sum(sum(len(b) for b in mem.findall(api or '')) for _, _, api in rows)
print('injected recall chars on the wire:', total, '| ~tokens:', int(total / 1.6))
```

取会话 id（最近 5 个）：

```bash
sqlite3 ~/.hermes/state.db "SELECT session_id, COUNT(*), MAX(timestamp) FROM messages GROUP BY session_id ORDER BY MAX(timestamp) DESC LIMIT 5;"
```

**CJK 换算 ~1.6 字符/token 是粗估**，报数时必须标注「估算」，不要当成计费值。

### 3. 换算成一轮 MOA 的成本

```
一轮 MOA 输入 ≈ (累积召回块 + 会话历史 + 粘贴材料) × 参考席数   （+ 聚合器 1 份）
```

分母只计**实际作答**的席位；席位数与可用性用 `grep -E "moa_reference: using|MoA reference model .* failed" ~/.hermes/logs/agent.log` 确认。

## 归因纪律

用户说「某条记忆/某个配置在 MOA 里很费 token」时：

1. 先定位该项住在哪一层——system prompt（MEMORY/USER、工具 schema）还是用户消息（召回块、粘贴文本）；
2. system prompt 层的东西在 MOA 里为 **0**，改它对成本无意义，直接说清并别改；
3. 真正的杠杆是**会话长度**：短会话跑 MOA，或先 `/compress`；
4. 报数时区分「实测」（日志行、DB 字节、`usage.input_tokens`）与「估算」（字符数 ÷ 系数、rough 估算器），估算一律标 ⚠️。
