# 伪造遏制：代码层根因、判别脚本、处置清单

> 来源：2026-10-11 对 `~/.hermes/moa-traces/20261011_071348_625450b3.jsonl`（磁盘清理任务 4 轮 MOA 完整原文）的逐条取证 + Hermes 源码行号核对（`agent/moa_loop.py`，仓库 `~/.hermes/hermes-agent`，commit `38880bd2f1`）。

## 一、代码层根因（带行号，可直接复核）

| # | 事实 | 证据 | 后果 |
|:--|:-----|:-----|:-----|
| 1 | **伪造用的格式模板是 Hermes 自己渲染给参考席的** | `_render_tool_calls()`（`moa_loop.py:704-722`）输出 `[called tool: name(args)]`；`_reference_messages()`（`moa_loop.py:790-797`）输出 `[tool result: <head+tail 4000 字符预览>]`（预算常量 `_REFERENCE_TOOL_RESULT_BUDGET=4000`，行 179） | 参考席输入里全是「工具调用/结果」格式示范 → 执行轮里它**续写这个格式**，逐字复用 `[tool result: {"exit_code": …}]`。trace 实测：纯评审轮 0 席伪造；执行轮 2 席产出 9 条伪 `[called tool:]` + 34 条伪 `[tool result:]` |
| 2 | **纯文字禁令压不住格式示范** | system prompt 已明写 `CRITICAL: You must NEVER claim or imply that you have executed a command…`（`moa_loop.py:183-213`） | 禁令存在却仍爆发 → 必须在**本轮提示词正文**再加一次格式禁令（铁律③） |
| 3 | **参考席输出零消毒，逐字注入聚合器** | `_join_reference_outputs()`（`moa_loop.py:851-856`）只做 `Reference N — label:\n{text}` 编号拼接；注入点 `moa_loop.py:1390/1416` 拼 `[Mixture of Agents reference context]`。全仓无针对参考输出的 sanitize（`grep sanitiz/strip_fake/neutralize` 无命中） | 伪日志进入聚合器上下文的门槛 = 0；聚合器若不复跑就照抄 |
| 4 | **聚合器是 preset 里钉死的一档 LLM，不是独立裁判** | `moa_loop.py:1474`：`aggregator = preset.get("aggregator") or {}` → 取的是 **preset 配置的 aggregator 槽位**（本机 = `deepseek:deepseek-v4-flash`），**与当前会话模型无关**；`hermes moa list` 会直接打印 `Aggregator: <provider>:<model> (acting model — runs every step and carries almost all of the cost)` 与一行成本提示。⚠️ 但「验证后综合」仍然无人代做：`aggregator.input_messages[0]` 就是当前会话的 persona system prompt（`:1438-1439` 注释 `the acting agent's own temperature applies to the aggregator (the acting model)`），trace 实测聚合器输出仅 79/0/117 字符 | 伪内容进入聚合器上下文的门槛 = 0；改 `moa:` 段的 aggregator 只是**换一席 LLM**，它同样无工具、同样会照抄 → **独立仲裁仍只能用 Kanban worker** |
| 5 | **载荷裁剪无配置旋钮** | 预算 = `context_length × (1 − _REFERENCE_TRIM_SAFETY_FRACTION) − _REFERENCE_DEFAULT_OUTPUT_RESERVE`，两个常量硬编码为 `0.10` / `8192`（`moa_loop.py:454-457, 510`）；裁剪只丢**最老的**消息，保留尾部（`:530-548`）。窗口大的席根本不触发裁剪 | 「限流」不能靠配置达成 → 要么纪律不派发，要么改源码 |
| 6 | **fanout 没有 off/manual 开关，也无法区分「执行轮」** | `_fanout_cache_key()` 支持 `user_turn` / `per_iteration` / `every_n:<N>`（`moa_loop.py:1286-1320`）；无 off、无「是否已动工具」条件 | 铁律①（执行轮不派发）**只能靠流程纪律**，现状无法自动实现 |
| 7 | **但上游已有现成判据函数可做自动闸门** | `_tool_activity_since_last_user(messages)`（`moa_loop.py:744-754`）已存在，用于 stale 判断 | 做「本轮已动工具就不派发」的自动闸门，**复用现成函数即可，改动单点**（见三、候选补丁） |

## 二、量化事实（同会话 4 轮，载荷 vs 伪造率）

| 轮次 | 单席输入 | 伪 `[called tool:]` | 伪 `[tool result:]` | 污染席位数 | 「✅/已完成/已移动」 |
|:--|--:|--:|--:|--:|--:|
| 轮0（纯评审） | 108 KB | 0 | 0 | 0/6 | 0 |
| 轮1（执行） | 191 KB | 9 | 34 | 2/6 | 16 |
| 轮2（执行） | 293 KB | 15 | 16 | 1/6 | 49 |
| 轮3（收尾） | 447 KB | 0 | 0 | 0/6 | 1（另有 3 席 400/空转） |

**污染闭环实测**：`ld.so.1`（Solaris 动态链接器报错，macOS 不可能出现）+ `fatal.hdr` 在**轮1 参考席输入里出现 0 次**（纯发明）→ 发起方在轮1 后连发十余条消息复述它 → **轮2 输入里出现 11 次** → 轮2 的 R1/R5 也开始输出 `ld.so.1`。**复述即固化。**

## 三、判别脚本（可复跑，改路径即可）

```bash
python3 - <<'PY'
import json,glob,re
f=sorted(glob.glob('<hermes_home>/moa-traces/*.jsonl'))[-1]
for i,line in enumerate(open(f)):
    r=json.loads(line); bad=[]
    for x in (r.get('references') or []):
        o=x.get('output') or ''
        a=len(re.findall(r'\[called tool:',o)); b=len(re.findall(r'\[tool result:',o))
        c=len(re.findall(r'✅|已完成|已移动|已删除|已执行',o))
        if a or b or c>3: bad.append(f"{x.get('model')}(ct={a},tr={b},done={c})")
    print(f"轮{i}: 污染席 {len(bad)}/6 -> {bad}")
PY
```

**判据**：任一席 `ct+tr > 0` 即判**该席本轮内容不可用**（参考席无工具，任何工具回声都是伪造）；整轮结论须由自己的命令输出重建；数有效席必须读内容。

## 四、可落地的补丁候选（均需用户批准 + 备份，属上游文件，更新会被覆盖）

| 候选 | 改动点 | 风险 | 可验证性 |
|:-----|:-------|:-----|:---------|
| **A. 执行轮自动闸门**（推荐） | `MoAChatCompletions.create()`（`moa_loop.py:1430-1453`）：`ref_messages` 之前加 `if _tool_activity_since_last_user(messages): reference_models = []` | 低（复用现成函数） | 高：执行轮 `agent.log` 应**无** `moa_reference: using`；纯评审轮仍应有 |
| B. 参考席输出消毒 | `_join_reference_outputs()`（`:851`）：剥掉/降级参考文本里的 `[called tool:` / `[tool result:` 片段 | 中（可能误删正当引用） | 高：trace 里聚合器输入不应再含伪格式 |
| C. 记忆块不进参考席 | `_reference_messages()`（`:757-798`）渲染时剥离 `<memory-context>…</memory-context>` | 中（参考席失去背景，可能变空洞） | 高：trace 参考席输入中 `memory-context` 计数应为 0 |
| D. 载荷硬闸门 | `create()` 里取 `estimate_messages_tokens_rough(ref_messages)`，超阈值（如 25K token）则 `reference_models = []` | 低-中 | 高：trace 中应有跳过记录 |

## 五、闸门已落地（候选 A）+ 本地实测（2026-10-11）

改动文件：`agent/moa_loop.py`（上游文件，已备份）。基线 sha256 `876b970e30faa114ad0d3da37d246bfc36e8ce6a0a155f7ebea6307e45f3a744`。

| 产物 | 路径 |
|:-----|:-----|
| 原始文件备份 | `~/.hermes/tasks/backups/moa_loop.py.bak-20261011` |
| 可重放补丁 | `~/.hermes/tasks/backups/moa_loop_fabrication_gate_20261011.patch`（已干跑 + 真重放验证：重放后 sha256 与生产文件逐字节一致） |
| 验证脚本 | `~/.hermes/tasks/verify_moa_advisory_gate.py`（`~/.hermes/hermes-agent/venv/bin/python3` 跑，输出 8/8 PASS） |

**改动两处**：①新增常量 `_MOA_ADVISORY_SKIP_CHARS = 150_000` 与函数 `_advisory_skip_reason(messages, ref_messages)`；②`MoAChatCompletions.create()` 里在 `ref_messages` 算完后：命中则 `reference_models = []` 并打 `logger.info("MoA: reference fan-out skipped …")`。空席位列表走的是**既有 “preset disabled = 聚合器单干”路径**：`_run_references_parallel([])` 直接 `return []`（`:617-618`），`_guidance_inputs([])` → `all_failed=False`（`:893`）→ 不发参考块、也不打误导性 warning。

**`hermes update` 后重放（更新会覆盖上游文件，补丁丢失）**：

```bash
cd ~/.hermes/hermes-agent
patch -p0 agent/moa_loop.py < ~/.hermes/tasks/backups/moa_loop_fabrication_gate_20261011.patch
~/.hermes/hermes-agent/venv/bin/python3 -m py_compile agent/moa_loop.py   # 语法门
~/.hermes/hermes-agent/venv/bin/python3 ~/.hermes/tasks/verify_moa_advisory_gate.py  # 应 8/8 PASS
```

> 已应用过会报 `Reversed (or previously applied) patch detected`——那是正常的（说明补丁在）。重放后 sha256 应为 `3cc188cec3f71462cb088b0f502045862636b4af1dbfac1f0df82dac7ee5eaef`。
> ⚠️ **需重启 Hermes 才生效**：改动只在模块重新导入时生效。实测本机 gateway 进程启动于 00:58:54（补丁 14:08:36 落盘）→ 内存里仍是旧模块，必须先重启（桌面端退出重开）再做端到端验证。

**实测输出（真实 trace 输入，非构造）**：

```
gate budget = 150000 chars
round 0: view= 100818 chars -> PROCEED [PASS]
round 1: view= 177946 chars -> SKIP    [PASS]
round 2: view= 271780 chars -> SKIP    [PASS]
round 3: view= 412785 chars -> SKIP    [PASS]
small fresh review view          -> PROCEED [PASS]
mid-turn (tools already ran)     -> SKIP    [PASS]
_run_references_parallel([])     = []  [PASS]
_guidance_inputs([])             = [], '', all_failed=False  [PASS]
RESULT: ALL PASS
```

**被实测否掉的判据（重要）**：**不能用「渲染出的工具块数量」当闸门**。

| 轮 | 视图字符 | `[called tool:]` | `[tool result:]` | 实际伪 tool 块 | 污染席 |
|:--|--:|--:|--:|--:|--:|
| 0 | 100,818 | 33 | 33 | **0** | 0/6 |
| 1 | 177,946 | 57 | 57 | 43 | 2/6 |
| 2 | 271,780 | 93 | 93 | 31 | 1/6 |
| 3 | 412,785 | 126 | 126 | **0** | 0/6 |

干净那一轮的工具块数（33+33）并不比污染轮少多少 → **只有载荷能区分**。同理，原候选 A「本轮已动工具就不派发」在 `fanout: user_turn` 下**几乎不触发**（派发发生在回合开始、末条就是 user），它只对 `per_iteration`/`every_n` 模式有效；真正对应本次失误的是**载荷闸门**。轮3（412KB、0 伪造）是反例 → 该闸门只能当**爆炸半径上限**，不是已证定律。

### T1 端到端实测（2026-10-11 14:10，生产环境真跑，已通过）

前提：桌面端进程重启于 `14:09:51`（补丁 `14:08:36` 落盘）→ 新模块已加载。用户在长会话（provider=moa）发一句「测试」触发本轮。

```
2026-10-11 14:10:49,349 INFO [20261011_140026_bbc02e] agent.moa_loop: MoA: reference fan-out
skipped for this turn — advisory view is 186936 chars (> 150000 containment budget).
The acting aggregator runs alone (fabrication containment, local patch 2026-10-11).
```

| 验收项 | 实测 | 判据 |
|:-------|:-----|:-----|
| gateway 进程已重启（前提） | 桌面端 PID 15793 启动 `14:09:51` > 补丁 `14:08:36` | ✅ |
| 闸门拦截日志 | `fan-out skipped` 1 条（全日志计数 1） | ✅ |
| 6 席是否派发 | `moa_reference: using` 全日志仍 = **18，最后一次 `13:54:29`（旧进程）**，本轮 0 新增 | ✅ 未派发 |
| trace 参考席数 | `20261011_140026_bbc02e.jsonl` 两条记录，`references` 均为 **0 席** | ✅ |
| 是否仍注入参考块 | 聚合器输入**尾部**为 tool result、无 guidance；`_attach_reference_guidance` 只在尾部 append | ✅ |
| 是否打误导性 warning | 仅 INFO，无 `all references failed` warning | ✅ |
| 聚合器是否正常工作 | 输出正常回复（68 / 59 字符的正文），会话未受阻断 | ✅ |
| **是否误用旧缓存绕过闸门** | `cache_key = _fanout_cache_key(preset, ref_messages, reference_models)`；`reference_models=[]` 使 key 变化 → 不走 HIT 分支（若走了 HIT，references 会重现 6 席） | ✅ 已排除 |

**逐条闸门后需验「尾部」而非全串搜索**：该轮聚合器输入里 `[Mixture of Agents reference context]` 仍命中 **8 次**，逐条定位后全为**自指涉噪音**，与是否注入无关 —— `[5]` 是 `skill_view(moa-multi-model-review)` 的正文（本 skill 自己写着这个词组）、`[21]` 是用户消息的 memory-context（记忆条目引用了它）、`[38]`/`[49]` 是我自己 grep／读源码的回显。**印证「别用 grep 短语证明参考块到没到」**：判据只能看**尾部有无 guidance**。

**本轮另发现的新失效模式（与载荷无关）**：qwen 席在生产会话里被内容审查拦下 ——

```
MoA reference model alibaba-coding-plan:qwen3.7-plus failed: Error code: 400 -
{'error': {'message': '<400> InternalError.Algo.DataInspectionFailed:
Input text data may contain inappropriate content.', 'code': 'data_inspection_failed'}}
```

13:14 与 13:54 两轮均出现 → 这解释了旧 trace 里 qwen 席 `output=343 字符 / err=True` 的占位形态。会话含事故、删除、数据损坏等叙述时，该席会**确定性被平台拦** → 数有效席时按失败计，不要归因于载荷或密钥。

**待做的反向验证（需用户开新会话）**：`/new` 短会话发一段待评审方案 → 应仍派发 6 席（`moa_reference: using` +6、出现新 trace 且 `references`=6）。‍

### T1 反向验证（不误杀短会话）：已通过（2026-10-11 14:13）

新会话 `20261011_141314_7b9558`（`session.create … model=default provider=moa`），用户发 2 字符「测试」：

| 验收项 | 实测 | 判定 |
|:-------|:-----|:-----|
| 是否派发 | `14:13:17` 连发 6 条 `moa_reference: using`（xiaomi/kimi/deepseek/zai/qwen/minimax） | ✅ 未误杀 |
| 全局计数 | `moa_reference: using` 18 → **24（+6）** | ✅ |
| 是否被拦 | 该 session **无任何** `fan-out skipped` | ✅ |
| 席位成功率 | **6/6 全成功**（无 `MoA reference model … failed`） | ✅ |
| trace | `20261011_141314_7b9558.jsonl`，1 条记录，**6 席**，每席 `in_msgs=2`、4,129~4,968 token | ✅ |
| 污染率 | **0/6 污染席，0 伪 tool 块** | ✅ |
| 参考块注入 | 聚合器 `in_msgs=3`（system+user+guidance）→ 正常运行 | ✅ |

**同一套判别脚本下的载荷—污染对照（本次最强的机制证据）**：

| 会话 | 单席输入 | 污染席 | 伪 tool 块 |
|:-----|--:|--:|--:|
| `…141314_7b9558`（新会话，history=0） | **4.1~5.0 K token** | **0/6** | **0** |
| `…071348_625450b3`（长会话，执行轮） | 45~224 K token | 2/6、1/6 | 43、31 |

### 修正：第二条闸门（本轮已动工具）在生产里**确实频繁生效**

先前按源码推断「`fanout: user_turn` 下该分支几乎不触发（派发发生在回合开始、末条是 user）」——**实测不成立**：同一回合内**每次迭代**都会重新进入 `create()`，此时 messages 尾部已有 tool role → 分支命中。当日实测日志：

```
14:10:49 [20261011_140026_bbc02e] skipped — advisory view is 186936 chars (> 150000 …)
14:10:54 [20261011_140026_bbc02e] skipped — tool activity already happened in this turn
14:10:59 [20261011_140026_bbc02e] skipped — tool activity already happened in this turn
14:11:05 [20261011_140026_bbc02e] skipped — tool activity already happened in this turn
14:11:15 [20261011_140026_bbc02e] skipped — tool activity already happened in this turn
```

→ 两条条件互补：**载荷条件**拦住「回合开始、史史很长的执行轮」；**工具活动条件**拦住「回合内已动工具后的每次迭代」。二者合计才是完整闸门，不可只留其一。

### 仍未解决：记忆召回块仍然进参考席（候选 C 的证据再添一例）

新会话（每条消息仅 2 条、无任何工具历史）里，3/6 席开口即引用记忆：R2 glm「结合记忆上下文」、R3 kimi「memory context 已完整加载（11 条常驻记忆…磁盘 119G/228G）」、R5 xiaomi「基于记忆上下文可识别」。
→ 与旧会话的「引用只存在于记忆里的卡号 `t_b11edf4f`」同一机制，只是这次它们**坦白说了来源**（属诚实引用，不算伪造）。风险在于：读了记忆的席会把记忆里的旧断言当成本轮事实 → 候选 C（渲染时剥离 `<memory-context>`）仍有价值。

## 五·之二、MOA 里有三处独立的模型位置（换一处≠换全部）

| 位置 | 配置字段 | 换它影响什么 | 怎么验 |
|:--|:--|:--|:--|
| 会话模型 | `model:` 段（主 profile） | 普通对话轮；**MOA 轮不受它影响** | 会话侧行为 |
| 参考席 | `moa.presets.*.reference_models` | fan-out 某一席 | trace 该席 `output` 长度>0 且切题；伪 tool 块=0 |
| 聚合器 | `moa.presets.*.aggregator` | 读参考块做综合；**整个工具循环计费在它身上** | trace `aggregator.output` |

→ 「换成 X 之后 MOA 还正常吗」**必须先定位 X 换的是哪一处**（`hermes moa list` 一眼可读）再给判据。典型误解：以为「把会话模型切成 minimax」= 「MOA 换成 minimax」——实际上 **MOA 的聚合器仍跑 preset 钉死的那一档**；真正要验的是「minimax 作为**参考席**是否正常出文」。

## 六、未验证项（如实标注）

- ✅ 候选 A 已落地并**双向端到端实测通过**：拦截方向（载荷 186,936 字符 + 工具活动 ×4）+ 不误杀方向（新会话 6/6 席、0 污染）；⚠️ 候选 B/C/D 未实施。
- ⚠️ 阈值 150 KB 由**单会话 4 轮**标定（N=1）；但新会话实测边界值 = 4.1~5.0 K token（远低于阈值） → 误杀风险低。
- ⚠️ 150 KB 阈值由**单个会话 4 轮**标定（N=1），非统计结论。
- ⚠️ 载荷→伪造率的单调关系样本量 = **1 个会话 4 轮**（另有 10-09 一场长会话 trace 与记忆中的历史观察一致）；机制是结构性的，但「所有会话都如此」未验证。
- ⚠️ Hermes venv 未装 pytest，`tests/agent/test_moa_trace_streamed_capture.py` 本机跑不了 → 不得声称「跑过测试」。
- ⚠️ MOA 无法由 agent 自行触发，任何端到端验证都必须由用户在对话里发起。
