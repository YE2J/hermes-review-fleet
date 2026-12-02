---
name: kanban-parallel-review
description: 5-worker + orchestrator parallel review via Kanban dispatch.
version: 1.6.0
license: MIT
author: Hermes
metadata:
  hermes:
    tags: [Kanban, CodeReview, MultiAgent, Quality]
---

# Kanban Multi-Model Parallel Review

Dispatch 5 specialized Worker profiles (different LLMs) through Kanban to review code or proposals in parallel, then have an orchestrator synthesize the results. Handles worker failures with automatic retry and fallback paths.

This is the audit-and-fix cycle pattern, distinct from the broader review-driven-execution loop: focused on the dispatch → collect → classify → fix → re-verify workflow.

**Does NOT cover**: initial Kanban profile setup (see `kanban-worker-fleet`), or the full RDE lifecycle (see `review-driven-execution`).

## ⚠️ 执行基准与偏差处理（2026-09-01 用户确认）

当 Kanban 用于执行 MOA 方案的落地时：

- **执行基准 = MOA 方案**：每张执行卡的目标/验收标准必须与 MOA 聚合输出逐条对应（卡上标注 MOA 条目引用）；不得擅自增加/改变关键路径。
- **关键偏差检测**：执行中发现影响验收标准 / 任务目标 / 方案关键路径 的差异（如数据源不可用、依赖缺失、MOA 假设不成立）→ **立即暂停整个任务所有卡**（不继续其他卡、不自行变通）。
- **上报流程**：如实汇报实际遇到的情况（事实+证据，无命令输出不声称）、与 MOA 方案的差异点、影响范围，并给出建议 → **停止执行，等待用户新指令**。
- **用户裁决后**：重新 MOA 讨论，或按建议执行并更新方案（更新 implementation-plan.md + 相关卡）→ 确认后才恢复执行。
- 纯实现细节差异（顺序/命名/格式）不触发暂停，但需在完成报告中记录。

## When to Use

- User says "安排4个agent" or "安排4个agent去评审"
- Code was drafted and needs quality review (architecture + logic + performance)
- A proposal/analysis needs multi-perspective evaluation
- A previous review cycle found issues and you want to verify fixes
- The task has 3+ independent evaluation dimensions

## ⚠️ 必须包含所有可用 Worker（重要）

当用户要求"安排4个agent评审"时，必须创建 **所有可用 worker profile 的卡**，包括：

| Profile | Model | 角色 |
|---------|-------|------|
| `architect` | MiniMax-M3.1-Flash | 架构/代码组织 |
| `qa-engineer` | MiniMax-M3.1-Flash | 逻辑/边界条件 + 用例与断言设计 |
| `security-ops` | MiniMax-M3.1-Flash | 性能/安全/运维 |
| `data-engineer` | MiniMax-M3.1-Flash | 数据完整性/漏检补充 |
| `solution-strategist` | MiniMax-M3.1-Flash | 方案论证/跨维度整合 |
| `research-analyst` | mimo-v2.6-flash | **阶段0 事实层**：广度搜索/多源交叉验证/官方取证 |
| `audit-scanner` | qwen3.8-flash | **阶段0 事实层**：全量扫描/逐行排查/批量枚举 |
| `orchestrator` | deepseek-v4-pro | 汇总仲裁（唯一跨族席） |

**然后**创建 orchestrator（DeepSeek V4 Flash）做汇总合成。

总计 = 7 worker + 1 orchestrator = **8张卡 / 7个不同模型**（7 worker 中 5 席共用 MiniMax-M3.1-Flash，2 席分别是 qwen3.8-flash / mimo-v2.6-flash）。

> **2026-11-18 更新：新增 2 个阶段0 事实层席位。** `research-analyst`（调研分析师，MiMo）与 `audit-scanner`（审计扫描员，Qwen）
> **不是第 6、7 个并行评审席**——它们在 5 席**之前**跑，只产出**事实清单/证据索引**，不下结论：
>
> ```
> research-analyst + audit-scanner   ← 阶段0：广度调研 / 全量扫描（MiMo / Qwen）
>            │  单一事实清单（schema 见两席 SOUL.md）
>            ▼
> architect / qa-engineer / security-ops / data-engineer / solution-strategist
>            │  5 席按各自 SOUL 维度给结论
>            ▼
> orchestrator（DeepSeek）            ← 仲裁收口
> ```
>
> 派卡时：事实层**只交事实与证据**，5 席消费同一份清单**各自下结论**；阶段0 不与 5 席并行。

> 这是用户反复强调的要求（跨多个对话），不能只派3个worker。忘记包含 `data-engineer` 是已被纠正过的错误，`solution-strategist` 于 2026-08-22 加入阵容。

## Prerequisites

- Kanban initialized: `hermes kanban list` works
- Gateway running: `hermes gateway status` shows PID
- Worker profiles exist (`architect`, `qa-engineer`, `security-ops` at minimum) with valid API keys
- orchestrator profile exists with `kanban` in its `platform_toolsets.cli`
- `~/.hermes/config.yaml` has `kanban.orchestrator_profile: orchestrator`, `kanban.auto_decompose: true`, `kanban.dispatch_in_gateway: true`

## How to Run

Use `kanban_create` from the default profile to dispatch 3 worker cards, then a synthesis card. Wait for gateway to pick them up (every 60s by default), then `kanban_show` to read completed results.

## Quick Reference

```bash
hermes kanban create "<title>" --assignee architect --body "..."
hermes kanban create "<title>" --assignee qa-engineer --body "..."
hermes kanban create "<title>" --assignee security-ops --body "..."
hermes kanban create "<title>" --assignee data-engineer --body "..."
hermes kanban create "<title>" --assignee solution-strategist --body "..."
hermes kanban list                              # Wait for all 5 to reach 'done'

# 自动推送（注意: kanban_await.py 只支持 --timeout 和 --interval，不支持 --extra-ticks）
# 建议放到 terminal(background=true, notify_on_complete=true) 中运行
cd <PROJECT_DIR> && python3 scripts/kanban_await.py t1 t2 t3 t4 t5 --timeout 600

# orchestrator合成卡：不带--parent
hermes kanban create "<title>" --assignee orchestrator --body '请汇总以下评审结果：\n1) TASK_ID_GLM (architect: 架构)\n2) TASK_ID_KIMI (qa-engineer: 逻辑)\n3) TASK_ID_AUDITOR (security-ops: 性能安全)\n4) TASK_ID_XIAOMI (data-engineer: 数据完整)\n5) TASK_ID_QWEN (solution-strategist: 方案论证/综合分析)\n用 kanban show 读取各卡。对 done 卡汇总，对 failed/crashed/超时todo 标记【不可用】。\n输出分类(🔴/🟡/🟢)和矛盾仲裁。'
hermes kanban show <task_id>                    # Read handoff
hermes kanban archive <task_id>                 # Clean up
```

## ⚡ 派发频率

Gateway 默认 60s 派发一次。可改 config.yaml 的 `kanban.dispatch_interval_seconds: 15` 加速（需重启 gateway 生效）。
重启方式：从 gateway **外部的终端窗口**执行 `hermes gateway restart`（从当前 gateway 进程内无法重启，SIGTERM 传播问题）。

## 🧠 delegate_task vs Kanban：模型路由区别

这两种方式都支持「并行派发」，但模型路由机制完全不同：

| 维度 | delegate_task | Kanban (profile-based) |
|:-----|:-------------|:-----------------------|
| **模型分配** | **子agent继承父模型的配置**（当前profile的model/provider） | **每个profile有独立模型配置**（2026-11-18 起：5 评审席为 MiniMax-M3.1-Flash，2 阶段0 事实层席为 qwen3.8-flash / mimo-v2.6-flash，orchestrator=DeepSeek）|
| **实现多模型** | ❌ 不能，除非层层嵌套不同profile（不支持） | ✅ 天然支持，每个worker配不同LLM |
| **后台独立性** | ✅ 独立进程，各自在后台跑 | ✅ 独立进程，gateway调度 |
| **parents 门控** | ✅ 无 parents 概念 | ✅ 可用于**串行链**（父卡未 done 时子卡不派发）；父卡失败需 `reclaim`，但不是必然死锁 |
| **适合场景** | 需要混合操作、交互式试探的 fix 任务 | 纯评审/分析任务；**成批、需留痕、串行改同一文件**的执行任务（见下节） |

**因此：`delegate_task` 跑不出来不同模型的评审。** 用户要求4个不同模型评审时，只能用 Kanban。

## 用 Kanban 执行（改生产文件）— 串行卡纪律

Kanban worker 有 file/terminal 工具，**能执行生产代码改动**（不是只能评审）。选型与配套纪律：

| 判据 | 说明 |
|---|---|
| 什么时候用 Kanban 执行 | 改动可拆成 2–4 个明确步骤、每步能写清「改哪几处 + 期望前后 sha + DoD」、需要逐卡留痕与独立复核 |
| 什么时候用 `delegate_task` | 交互式试错、跑完才知道下一步、或只有一个文件的零散小修 |

**串行链（硬要求）**：多张卡改同一个文件时必须 `parents` 逐张串联（K1 → K2 → K3），否则同 profile 也会并行 → 后完工覆盖前一张。

1. **parent 必须是未归档的活卡**。归档卡不构成门控：实测把已归档的卡当 parent，子卡立刻被派发，与正在改同一文件的前一张卡并行。建完卡**立即核** `gated: true` 与 `gated_by`。
2. **sha 交接**：每张卡面写「开工先 `shasum -a 256 <file>`，期望 = 上一张卡 summary 里的新 sha；不符即 `kanban_block(kind='needs_input')`，不得改文件」，收工 summary 回报新 sha 前 16 位。这是唯一能防住「基于旧版本打补丁」的机制。
3. **卡面只放本卡那一节**：引用执行真源（runbook 路径 + 章节号），写死「只允许改哪个文件 / 禁止越界 / 需要越界就 block 上报」。越界改动是执行卡最大的风险面。
4. **每卡自带 DoD 与反例**（正例 + 反例各一），并要求「先 `kanban_attach` 报告，再 `kanban_complete`」。
5. **发起方收尾三件**：自己复跑 DoD（不采信自述）→ 派 1–2 张**只读独立验证卡**（不同 profile，交叉验「判定面零变化 / 消费方兼容 / 口径复算」）→ 全部归档后再进下一批。
6. **误并行的处置**：`hermes kanban block <child> --kind dependency "理由"` + `kill -TERM <pid>`（`ps -o args= -p <pid> | grep -o 'kanban task t_[a-f0-9]*'` 定位 pid）；判断该卡是否已污染文件，看它**有没有生成自己的 `.bak` 备份**——没生成说明还没进入编辑阶段。

## 📢 User Communication（重要，多次被纠正）

**Kanban 卡完成后不会自动通知当前对话。** 这是系统设计限制（no auto-notify）。

### 🔴 关键：kanban_await.py 后台输出不会自动推送到对话

`kanban_await.py` 在后台（`terminal(background=true)`）运行时，其 stdout 缓冲在进程日志中，
**不会自动推送到对话中**。即使使用 `notify_on_complete=true`，也只收到进程退出的通知（且输出较长时会被截断只显示最后一段），输出内容不会回到对话。

```bash
# 这个命令的输出不会回到对话！
python scripts/kanban_await.py t1 t2 t3 --timeout 600 &
```

**必须在同一回合立即设置主动轮询**：

```python
# 创建卡 + 启动 kanban_await 后，立即开始轮询
process(action='poll', session_id='proc_xxx')  # 每30秒检查一次
# 当 status=exited 时，process(action='log') 读取完整输出
# 输出中包含每个已完成卡的摘要
```

或者更直接地绕过 `kanban_await.py`，直接用 `hermes kanban list` 每30秒检查：

```python
# 方案A：使用 kanban_await.py（需配合主动poll）
result = terminal("cd <PROJECT_DIR> && python3 scripts/kanban_await.py t1 t2 t3 --timeout 600 &")
bg_id = extract_session_id(result)
# 立即设置监控
check = process(action='poll', session_id=bg_id)

# 方案B：手动轮询（更可靠）
sleep(30)
result = terminal("hermes kanban list | grep -E 'card1|card2|card3'")
# 解析状态...
```

### 禁止行为

- 创建 `kanban_await.py` 后台进程后不设轮询，等用户问"卡死了吗" — 这是被用户严厉纠正过的
- 全部完成但一直不创建orchestrator汇总，等用户催"为什么还没汇总"
- 完成的结果不主动呈现，等用户问"进度如何"

### 必须行为

1. **创建卡后立即启动 `kanban_await.py`** 自动轮询
2. **同时立即开始 `process(action='poll')` 监控** — 后台输出不会自动回来
3. **全部完成时立即创建orchestrator汇总** — 不等用户催
4. **结果回来后自动呈现摘要** — 不等用户问
5. **完事后主动问"要安排4个agent评审这个吗"** — 用户明确说过"做完一件任务就评审任务质量和排查bug"

### Communication模式

```
创建卡 → kanban_await.py启动 → 告知"完成后自动推送"
    → 完成时自动打印摘要 → 创建orchestrator
    → 自动打印汇总 → 呈现给用户 → 主动问"要评审吗"
```

**整个流程不需要用户参与轮询。一旦创建完卡，用户可以在对话中消失，结果会自己回来。**

### 创建卡后的通信规则

1. **创建卡后立即告知用户**卡ID、分配模型、预计等待时间
2. **主动轮询，不等用户催**：`hermes kanban list` 每30-60秒检查一次
3. **进度变化时主动汇报**：完成一个就告诉用户一个
4. **全部完成时才创建汇总卡**：不等用户问"为什么没汇总"

### 实测等待时间参考（15s dispatch interval）

| Worker | 模型 | 一般耗时 | 备注 |
|--------|------|:--------:|------|
| `architect` | MiniMax-M3.1-Flash | ~3-5min | 架构席，兼主力实现 |
| `qa-engineer` | MiniMax-M3.1-Flash | ~5-9min | 逻辑与测试设计席 |
| `security-ops` | MiniMax-M3.1-Flash | ~6-8min | 安全运维席，评审最详细 |
| `data-engineer` | MiniMax-M3.1-Flash | ~4-9min | 数据完整性席；接近 600s 超时需 `--timeout 900` |
| `solution-strategist` | MiniMax-M3.1-Flash | ~2-5min | 方案策略席 |
| `research-analyst` | mimo-v2.6-flash | 未实测 | 2026-11-18 新增。阶段0 事实层（广度调研）。1M 上下文，长文档实测 49.6s；**注意 MiMo 先耗 reasoning token，max_tokens 太小会出不了正文** |
| `audit-scanner` | qwen3.8-flash | 未实测 | 2026-11-18 新增。阶段0 事实层（全量扫描）。1M 上下文，长文档实测 19.4s；**并行耗时长留待真实任务实测** |
| `orchestrator` | deepseek-v4-pro | ~30-60s | 汇总卡极快 |

**典型总等待**: ~5-10分钟（5 评审席 + 1 orchestrator；**阶段0 两席串行在前，另加其耗时**）

> ⚠️ **时延预算说明（2026-11-18 席D P1-1）**：本表按**并行**计算总等待（取 max），
> 但阶段0 的 `research-analyst` + `audit-scanner` 是**串行在 5 席之前**的 →
> **实际总等待 = 阶段0 两席耗时之和 + 5 席并行耗时（max）+ orchestrator**。
> 8 卡全并行不可行（阶段0 必须先出清单才能派 5 席）。批次 2 修本表预算口径。

### ⚡ 卡住检测与降级决策

当大部分 worker 已完成但个别仍显示 running 超预期时间时：

**检测方法**：
```bash
hermes kanban show <task_id>   # 检查详细状态：实际是否在运行，还是挂着？
```

**降级决策触发条件**：
- 已过去时间 ≥ 该 worker 最大预期时间 × 1.5
- 且 已有 ≥ 4/5 的 worker 已完成 (done)
- 或 用户主动问"卡住了吗"

**降级操作**：
1. 跳过卡住的 worker，用已完成的结果创建 orchestrator 汇总卡
2. 告知用户：`{worker名} 超时未完成，已跳过，用其余3家结论汇总`
3. 不删除卡住的卡 — 它可能在后台自己完成，但不等了
4. 如果用户回复后它突然完成，可用 `kanban show` 补充读取

### 主动轮询模式

```python
# 创建后立即告知用户
print(f"已派出: {t1}(architect) {t2}(qa-engineer) {t3}(security-ops)，预计3-10分钟")

# 主动轮询而不是等用户问
sleep(90)
result = terminal("hermes kanban list")
# 解析状态并主动更新用户
for card in result:
    if card.done:     print(f"✅ {card.id} 完成")
    if card.running:  print(f"🔄 {card.id} 运行中")
    if card.blocked:  print(f"⛔ {card.id} 阻塞")

# 全部 done → 立即创建汇总卡（不等用户催）
print("三张卡全部完成，创建汇总...")
kanban_create(...)
```

### 用户问"卡死了吗"时的回复模式

当用户主动问进度时：
1. 立即检查 `hermes kanban list`
2. 如果全部 done → 立即创建汇总卡 + 告知用户
3. 如果有 running → 报进度 + 剩余时间
4. 如果有 failed → 说明原因 + 恢复方案
5. 长时间 todo → 检查 `hermes gateway status`

## Procedure

### 1. Draft and Read the Code

Read the file to review with `read_file`. Prepare the content to pass into Kanban card bodies.

### 2. Create 5 Worker Cards (Parallel, Include ALL Profiles)

**评审卡 body 必须包含断言声明段和验证命令段**（详见下文模板）。

**诚实硬条款（2026-08-29 用户要求，所有 agent 强制）**：禁止声称"已执行/已验证"——无命令输出=未验证，必须明确标注；无法验证的项标注「⚠️未验证」，不得冒充已通过；评审结论缺验证证据（命令输出/行号/数据点）→ 判定不合格，打回补验。

**评审基准文件模式（方案/文档类评审首选）**：把评审对象写成**一个自包含 spec 文件**（背景 + 已实测事实含命令与 rc + 确切改动文本 + DoD + 待评审问题清单），5 张评审席卡 body **只引用该文件的绝对路径**，不重复粘贴对象。

- 好处：评审对象单一真源；卡面短、不踩 shell 转义；worker 想让对象变样也改不动基准（真源在文件里）
- **派卡写法**：用 `kanban_create` **工具**时 body 是 JSON 参数，长文本（含引号/换行/代码块）不会踩 shell 转义，直接内联即可；用 **CLI** 时改用 `--body-file <写好的 md>`，别用 `--body "长文本"`（会踩引号/换行转义，卡里存成畸形串）
- **spec 里标了「⚠️未验证」的项，必须给某个席位指派成明确考题**：在它卡面的视角问题里点名，要求给「可行 / 不可行 / 需先实测」三选一 + 理由。不指派就会集体略过——每席只在自己视角的确定区里评，未验证项谁都不认领，而它恰恰是方案里风险最高的一格。
- 每张卡给**视角专属问题清单**（架构／逻辑边界／运维只读／数据完整性／方案论证）+ 视角专属验证命令；5 张评审席卡问同一组通用问题只会得到 5 份同质答案
- 卡面必须写**只读约束**：「禁止修改任何文件；允许读文件、跑只读命令」——worker 有文件工具，不写就会顺手改生产
- 卡面必须写**交付两件套**：「报告用 `kanban_attach` 挂回本卡（md 全文）；`kanban_complete` 的 summary 只写结论摘要（含 P0 清单）」+「**先 attach，再 complete**」。只给 summary 不挂附件 = **报告不可恢复**：worker 的 scratch 工作区在归档时被清理，实测一个未挂附件的席位只剩 429 字符 run summary，全文永久丢失（`attachments/<task_id>/` 目录不存在即是这个信号）
- **只读条款是约定，不是保证 → 批次收尾必须做一次写入核查**：把 skill／脚本／生产路径的 mtime 与**卡片运行窗口**比对，任何落在窗口内的改动都要归属取证——先排卡片侧（各 profile `logs/agent.log` + 卡报告里搜该文件/关键词），再排**非卡片侧的自动写手**（技能库管家会把会话材料自动固化进 skill，台账 `~/.hermes/skills/.curator_ledger.jsonl`）。只查 worker 会漏：实测一次 5 席复核期间目标 skill 被加了章节 + 新建 references 文件，而 5 个 worker 的日志与报告全部 0 命中。发现后用同一批次的时间戳做窗口对齐，别凭直觉指派责任人。
  **发卡前先把批次起点落成参照文件**（`touch ~/.hermes/cache/scratch/batch_<批次名>_start`），轮末用 `-newer` 直接比 mtime：`find ~/.hermes/skills ~/.hermes/scripts ~/.hermes/config.yaml -newer ~/.hermes/cache/scratch/batch_<批次名>_start -type f ! -name '*.lock'`。⛔ **不要**用 `date -u … | tee` + `find -newermt "$(cat 起点文件)"` 这一组合：`-newermt` 按**本地时区**解析入参、而 `date -u` 写的是 UTC，在 CST(+8) 下窗口被静默放大 8 小时，会把窗口外的正常写入报成「窗口内改动」（实测虚报 5 个改动、真实为 0；同一次核查里我因此差点把 curator 早前的正常固化当成批次污染）。归属靠 `~/.hermes/skills/.curator_ledger.jsonl` 的 `actor`/`ts`/`session_id` 三字段判定；内容级 diff 与还原、以及「哪种开关真能挡住自动写入」见 skill `hermes-config-management` → `references/skill-library-write-governance.md`。
- **席位报出的「卡范围外风险」要当场处置，不许留到下一轮**：worker 常会顺手报出卡外的真风险（例：本轮交付物只落在 scratch 工作区，24h 剪枝会连同唯一证据一起消失）。收尾动作 = 立即把该产物复制到生产目录、记 sha256 与行数，再归档卡；写进「待办」等于让它丢。同理，席位间的**重复提案**（两条改同一锚点）必须在归档前合并成一条，否则先后批准会在同一 old_string 上冲突。
- spec 里的每条事实断言**发卡前自己跑过并记 rc**（见 Pitfalls 第 1 条）；未验证的写「⚠️未验证」，不得混进背景
- RECONCILE 阶段**发起方要自己复跑** worker 的验证命令：worker 结论是自述，不是已验证事实。两类最容易漏：
  - **数量类断言各席互不相同、且常全错**：样本只数、均摊天数、覆盖票数这类统计是 worker 的「尽力而为」（实测三席给出 61 vs 193、1,390 vs 873 两组互斥数字，实算为 193／873）。凡要写进产物的数字，一律发起方自己跑 SQL／脚本复算后再用。
  - **worker 的「必改」也可能错**：当它与**用户本人提供的一手证据**（用户原话、用户自己的交付物）冲突时，以用户一手证据为准。「本地磁盘 grep 无命中」不构成反证——外部经历、平台名、历史用法本来就不在盘上（实测 worker 判某平台名「无第二出处、应删」，实为用户本人原话提过）。

```python
# Must create ALL available worker profiles
t1 = kanban_create(
    title="【代码评审-架构】文件名",
    assignee="architect",
    body=f"""请先加载检查清单：`skill_view(name='code-review-checklist')`

--- 本轮收敛纪律（必填，缺项视为未执行 C1–C3）---
- C1 轮次：第 [N] 轮 / 上限 3（超限 → 停止派卡并请用户裁决）
- C2 评审范围（只看新增 diff）：[行号区间 / 文件]
- C3 已报清单（不再上报）：[文件:行:问题类型]

--- 断言声明 ---
• 架构假设: [你对该代码的主要架构假设，例如"模块A只被模块B调用"]
• 依赖假设: [例如"函数X只在Y条件下执行"]
• 类型假设: [例如"trade_cal.is_open 列类型为 int"]

--- 验证命令（至少执行 2 条，覆盖不同维度，在报告中注明输出）---
- [ ] ls <path> 确认文件存在（路径）
- [ ] PRAGMA table_info(xxx) 确认列类型（类型）
- [ ] stat -f %A <file> 确认权限（权限）
- [ ] SELECT typeof(col) FROM xxx LIMIT 1 确认类型（类型）
- [ ] SELECT col FROM xxx LIMIT 1 确认数量级（单位）

--- 评审正文 ---
评审以下代码的架构/可维护性/命名/模块边界：

```python
{code_content}
```
"""
)["task_id"]

t2 = kanban_create(
    title="【代码评审-逻辑】文件名",
    assignee="qa-engineer",
    body=f"""请先加载检查清单：`skill_view(name='code-review-checklist')`

--- 本轮收敛纪律（必填，缺项视为未执行 C1–C3）---
- C1 轮次：第 [N] 轮 / 上限 3（超限 → 停止派卡并请用户裁决）
- C2 评审范围（只看新增 diff）：[行号区间 / 文件]
- C3 已报清单（不再上报）：[文件:行:问题类型]

--- 断言声明 ---
• 逻辑假设: [例如"循环内不产生副作用"]
• 边界假设: [例如"输入列表长度>0"]
• 类型假设: [例如"返回值类型为 float"]

--- 验证命令（至少执行 2 条，覆盖不同维度）---
- [ ] ls <path> 确认文件存在（路径）
- [ ] PRAGMA table_info(xxx) 确认列类型（类型）
- [ ] SELECT typeof(col) FROM xxx LIMIT 1（类型）

--- 评审正文 ---
评审以下代码的逻辑正确性/边界条件：

```python
{code_content}
```
"""
)["task_id"]

t3 = kanban_create(
    title="【代码评审-性能安全】文件名",
    assignee="security-ops",
    body=f"""请先加载检查清单：`skill_view(name='code-review-checklist')`

--- 本轮收敛纪律（必填，缺项视为未执行 C1–C3）---
- C1 轮次：第 [N] 轮 / 上限 3（超限 → 停止派卡并请用户裁决）
- C2 评审范围（只看新增 diff）：[行号区间 / 文件]
- C3 已报清单（不再上报）：[文件:行:问题类型]

--- 断言声明 ---
• 安全假设: [例如"输入已过滤SQL注入"]
• 性能假设: [例如"该查询命中索引"]
• 资源假设: [例如"连接在使用后关闭"]

--- 验证命令（至少执行 2 条，覆盖不同维度）---
- [ ] ls <path> 确认文件存在（路径）
- [ ] stat -f %A <file> 确认权限（权限）
- [ ] PRAGMA table_info(xxx) 确认列类型（类型）

--- 评审正文 ---
评审以下代码的SQL性能/内存/安全风险：

```python
{code_content}
```
"""
)["task_id"]

# ⚠️ 必须包含xiaomi（用户反复强调）
t4 = kanban_create(
    title="【代码评审-数据完整性】文件名",
    assignee="data-engineer",
    body=f"""请先加载检查清单：`skill_view(name='code-review-checklist')`

--- 本轮收敛纪律（必填，缺项视为未执行 C1–C3）---
- C1 轮次：第 [N] 轮 / 上限 3（超限 → 停止派卡并请用户裁决）
- C2 评审范围（只看新增 diff）：[行号区间 / 文件]
- C3 已报清单（不再上报）：[文件:行:问题类型]

--- 断言声明 ---
• 数据假设: [例如"该字段单位是亿元"]
• 格式假设: [例如"trade_date 格式为 YYYYMMDD"]
• 一致性假设: [例如"表A和表B的code字段可关联"]

--- 验证命令（至少执行 2 条，覆盖不同维度）---
- [ ] SELECT typeof(col) FROM xxx LIMIT 1 确认类型（类型）
- [ ] SELECT col FROM xxx LIMIT 1 确认数量级（单位）
- [ ] PRAGMA table_info(xxx) 确认列类型（类型）

--- 评审正文 ---
评审以下代码的数据完整性/漏检/边界情况：

```python
{code_content}
```
"""
)["task_id"]
```

# ⚠️ 必须包含qwen（2026-08-22加入阵容，用户要求）
t5 = kanban_create(
    title="【代码评审-方案论证】文件名",
    assignee="solution-strategist",
    body=f"""请先加载检查清单：`skill_view(name='code-review-checklist')`

--- 本轮收敛纪律（必填，缺项视为未执行 C1–C3）---
- C1 轮次：第 [N] 轮 / 上限 3（超限 → 停止派卡并请用户裁决）
- C2 评审范围（只看新增 diff）：[行号区间 / 文件]
- C3 已报清单（不再上报）：[文件:行:问题类型]

--- 断言声明 ---
• 方案假设: [例如"该设计满足当前需求且可扩展"]
• 论证假设: [例如"模块间依赖方向正确"]
• 一致性假设: [例如"方案与现有架构/数据流兼容"]

--- 验证命令（至少执行 2 条，覆盖不同维度）---
- [ ] ls <path> 确认文件存在（路径）
- [ ] PRAGMA table_info(xxx) 确认列类型（类型）
- [ ] SELECT typeof(col) FROM xxx LIMIT 1（类型）

--- 评审正文 ---
评审以下代码的整体方案论证：设计是否最优、跨维度整合是否有矛盾遗漏、是否有更优替代方案：

```python
{code_content}
```
"""
)["task_id"]
```

> ⚠️ **5 个评审席卡（不含 2 个阶段0 事实层席），一个不能少。** 忘记 `data-engineer` 是用户多次纠正过的；`solution-strategist` 于 2026-08-22 加入阵容；`research-analyst` + `audit-scanner` 是**阶段0**（先派、先 done），不算在这 5 张里。

### 3. 等待完成后直接输出原始 5 份报告（停止假汇总）

> ⛔ **已停掉"无矛盾检测的汇总"步骤。** 当前策略：所有 worker 完成后，直接输出 5 份原始评审报告，不做汇总拼接。等阶段二（③ Orchestrator 断言对齐）上线后再恢复有意义的汇总。
>
> ✅ **恢复条件（已达成）**：汇总卡具备**明确的交叉专项清单**（见下「多维度复核的卡片设计」）+ 读的是各席**完整报告**（而非 run summary）+ 能独立复跑关键事实。**拼接式汇总不算汇总**——没有交叉专项的汇总卡只会重复各席原话。


```python
# Step 3a: 等待所有 worker 完成
cd <PROJECT_DIR> && python3 scripts/kanban_await.py t1 t2 t3 t4 t5 --timeout 600

# Step 3b: 读取 5 份原始报告
hermes kanban show t1
hermes kanban show t2
hermes kanban show t3
hermes kanban show t4
hermes kanban show t5
```

### 4. 自动推送结果（使用 kanban_await.py） ⭐ 默认路径

创建卡后**必须**启动自动推送脚本，替代手动轮询。这是默认行为，不是可选项：

```bash
# 注意：kanban_await.py 只支持 --timeout 和 --interval，不支持 --extra-ticks 或 --background
# 推荐做法：打开 terminal(background=true, notify_on_complete=true) 运行
cd <PROJECT_DIR> && python3 scripts/kanban_await.py t1 t2 t3 t4 t5 --timeout 600
```

**验证状态**: ✅ 已在 2026-07-11 的2轮评审中实测通过（GLM+Kimi+MiniMax 3张卡，458秒自动推送完成）

**原理**: `kanban_await.py` 使用 `hermes kanban show --json`（结构化API，非文本正则），每15秒轮询，卡完成时自动打印摘要到终端。支持 `--timeout`（默认600s）和 `--interval`（默认15s）。**注意：不含 --extra-ticks 参数**，超时后直接以 exit code 1 退出，请配合 `hermes kanban show <id>` 手动检查超时卡。

**超时兜底**: kanban_await.py 超时退出后，应立即用 `hermes kanban show <id>` 检查各卡状态。如果有已完成但仍未被读取的卡，手动读取结果。

**注意**: 如果 `kanban_await.py` 不可用（新环境/路径不存在），退回到 Step 4b 手动轮询。

### 4b. 传统模式：无自动推送时的手动轮询

如果 `kanban_await.py` 不可用，必须主动用 `hermes kanban list` 每30-60秒检查一次。
**不能等用户问进度。**

### 5. Read and Classify Results

```bash
hermes kanban show <synthesis_task_id>
```

Classify issues:
| Level | Meaning | Action |
|-------|---------|--------|
| 🔴 P0 | Blocking bug, data corruption, security hole | Must fix before proceeding |
| 🟡 P1 | Inefficiency, code smell, edge case missed | Fix unless high effort |
| 🟢 P2 | Style preference, future optimization | Log, don't block |

### 6. Fix and Re-verify

Fix all 🔴 issues. 通道按修复形状选：

- **零散/交互式修复 → `delegate_task`**：跑完一步才知道下一步，子 agent 直接试错。
- **成批、需留痕、多步串行改同一文件 → Kanban 执行卡**：按上文「用 Kanban 执行 — 串行卡纪律」建卡，每卡写死补丁与 DoD，再由只读验证卡复核。执行卡同样能跑脚本、改文件、查库。

`delegate_task` 的用法：

```python
delegate_task(
    tasks=[
        dict(goal="修复P0-1: ...", context="具体问题描述 + 文件路径 + 数据库路径"),
        dict(goal="修复P0-2: ...", context="..."),
    ]
)
```

修复验证通过后，跑一次再评审（同 Step 1-5）。

### Step 6.5: 收敛纪律（2026-10-26 加入，对标 Anthropic）

> 依据：Anthropic 实测「一个 CLI PR 隔夜走了 50+ 轮」；`git blame` 显示反复被报的代码里
> **59% 是第一轮就存在的旧代码**；收敛改造后一次过率 65%→78%、平均轮数 2.08→1.32。
> **噪音在 agent 作者身上更贵**：人 3 秒甩掉 nit，agent 会去修 → 多一次 commit + 多一轮。

| # | 纪律 | 在本 skill 的落法 |
|:-:|:--|:--|
| C1 | **轮次上限 3** | Step 6「跑一次再评审」最多执行 **3 轮**。第 3 轮后仍有 P0 → **停止派卡**，向用户报告「方案本身存疑」+ 给出建议选项，等裁决。禁止派第 4 轮卡 |
| C2 | **只看新增 diff** | 第 2 轮起，卡 body 只给「上一轮之后新增/修改的行」+ 相关上下文；不重发整份代码 |
| C3 | **不重复已报项** | 卡 body 附「已报清单」（文件:行:问题类型），评审时明确「以下已报过，不再上报」 |
| C4 | **按 bug 类别提** | 同一根因的多个实例合并成一条发现（卡 body 明示「同型问题合并上报，不要逐行列」） |
| C5 | **噪音按作者回应度量** | 汇总卡必须输出噪音统计段：N 条发现 → 修了 M / 判错 K / 有意保留 J / 无所谓 L；**缺此段视为 C5 未执行** |
| C6 | **Nit 限流 5 条/轮** | 超出合并为一条汇总，不逐条列 |

**C1 超限的正确处置**（不是继续加轮）：

```
第 3 轮仍有 P0
  → 停止派卡
  → 报告：已修 N 项、剩余 P0 清单、本轮新报 vs 重复报的占比
  → 判断依据：若重复报占比高 → 方案方向有问题，建议换方案（参考 review-driven-execution 的「停下来重新想」）
  → 等用户裁决（按编号选项），不自行扩大范围
```

**与本 skill 既有纪律的关系**：「Step 3 停掉汇总、直接输出 5 份原始报告」是**阶段性**决定，
不与 C1 冲突 —— C1 管的是**轮次**，不是席间汇总。C5 的噪音统计由 orchestrator 汇总卡承担。

**评测**：改本 skill / 检查清单 / 席模型后，必须重跑 `~/.hermes/skills/a-share/code-review-checklist/eval/score_api.py`
并与基线对比（recall ↑ / noise ↓ 才算改进）。评测集怎么建、判定器怎么写、门禁怎么防止「改了规则没重打分」→
skill `reviewer-eval-set`。

### 7. Archive Completed Cards

```bash
hermes kanban archive <task_id>    # Clean up
```

## Worker Failure Handling

Workers can crash or timeout at runtime. The system handles this in layers:

1. **Auto retry** — dispatcher retries up to `failure_limit` (default 2, meaning one retry)
2. **If retries exhausted (no-parents模式)** — orchestrator 自己通过 `kanban show` 读取各卡状态，对 failed 的卡跳过，继续合成已有结果。**不会死锁。**
3. **Legacy: If retries exhausted and card has parents** — the synthesis card stays `todo` forever (parents deadlock). Mitigations:
   - `kanban_reclaim <task_id>` to reset the failed card and retry
   - Create a new synthesis card *without* parents that only references the completed worker results

## 多维度复核的卡片设计（4+1 席：分维度复核 + 汇总仲裁）

当一次复核的对象**本身有多个互相制约的判据面**（判据一致性 / 逻辑边界 / 运维失败模式 / 数据完整性），不要让 5 张评审席卡问同一组问题——那会得到 5 份同质答案。改成**每席一个专属维度**，再由一张汇总席做仲裁。

### 席位分工

| 席 | 维度 | 关注 |
|:--|:--|:--|
| 复核1 | 架构 / **判据一致性** | 同一判据在两处实现（代码守卫 vs DB 触发器 vs 断言脚本）是否逐条对得上 |
| 复核2 | 逻辑 / 边界 / 假阴假阳 | 判据分支是否互斥完备、幂等、边界取值 |
| 复核3 | 运维 / 失败模式 / 爆炸半径 | 拒绝路径是否卡死依赖链、误伤、能否回滚 |
| 复核4 | 数据完整性 / 漏检 | 回填不多不少、历史数据全覆盖、既有数据未损 |
| 汇总 | 汇总+仲裁+**交叉专项** | 跨席矛盾、交叉遗漏 |

### 每张复核卡的 body 结构（四段，缺一不可）

1. **对象真源**（绝对路径 + 章节号）+ 已实测基线（行数/sha/版本）—— 报告正文太长时写成文件让席读路径，不粘进 body
2. **DoD 快照**：本次复核要对照的验收项清单（编号 + 一句话判据）。**席不看 runbook，它只看得到卡面**
3. **本席专属核查项**：10~12 条，编号、每条写清「查什么 + 怎么查（命令） + 期望发现什么」。**不要给通用问题清单**
4. **纪律**：只读（禁改任何文件、禁改生产）；**禁止修复**——发现问题只报告，修复归执行卡；交付用 `kanban_attach` 挂回 md 全文 + `kanban_complete` 只写摘要；**三态结论**（放行 / 要求修改 / 无法判定）——禁止「大致通过」这种无动作结论

### 汇总席的交叉专项（只有合并多席报告才能发现）

给汇总卡的 body **单列一节「交叉专项」**，每条写明"哪两席的结论交叉"：

- **C1 判据一致性跨席冲突**：席A 在查「实现A vs 实现B」，席B 在查「判据完备性」——两者是否指向同一根因？
- **C2 数据流闭环**：席C 确认"回填正确" + 席D 确认"生产未变"——两者能同时成立吗？
- **C3 防御层级冲突**：席A 要求"逐字一致" vs 席C 担心"误伤"——**这两个诉求可能互斥**，必须由仲裁方裁决哪条让步
- **C4 同时失效场景**：多层防御里哪层失效其余能兜住？有没有多层用了同一份错判据（则一起失效）

**C3 这类"席间诉求互斥"是汇总席存在的唯一理由**——单席看不出自己与别人的要求冲突。

### 依赖拓扑：执行 → 复核 → 汇总

```
执行卡 (单席)
   ├─→ 复核1 ─┐
   ├─→ 复核2 ─┤
   ├─→ 复核3 ─┼─→ 汇总仲裁卡
   └─→ 复核4 ─┘
```

- **复核卡 gated 在执行卡后**（`parents=[执行卡]`）：先有产物才有得评
- **汇总卡 gated 在所有复核卡后**（`parents=[复核1..4]`）：保证不读到 `todo` 的空报告
- **汇总卡用 parents 的代价是父卡失败则永久死锁**——所以**必须同时准备一条无 parents 的 fallback 汇总卡**（或预先写好 `kanban_reclaim` 路径）。这是"正确性 vs 活性"的权衡：**读到空报告是正确性问题**，父卡失败是活性问题；后者有恢复路径，前者没有 → 默认选 gated
- 汇总卡**自己不参与"验证执行产物"**（那是复核席的活），它的职责是汇总+去重+分级+矛盾仲裁+交叉遗漏 → **厂商隔离规则不适用它**

### 执行席单卡、复核席多卡

目标文件都在同一个 checkout（`scratch` 只隔离 cwd，**不隔离 body 里写的绝对路径**）时，执行层必须单卡串行，扇出留给复核层。**判据分叉是复核席数量的问题，不是执行席数量的问题**——拆多个执行席只会产出两份不一致的判据。详见 `kanban-orchestrator` → 「Seat roles」。

## Pitfalls

- **任务 body 里的事实断言必须先自验（含 exit code）**：写进评审卡背景的「消费侧=0 / 无引用 / 从未执行」类判据，若没核 rc 就发卡，会被 worker 集体证伪，一轮评审的时间全花在校正前提上。实测教训（2026-09-12）：发起方用 `timeout 60 grep -rl … 2>/dev/null` 得到「0 引用」，实际 macOS 无 `timeout` 命令 → rc=127、stderr 被吞 → 命令根本没跑；4/5 worker 实测打回。**发卡前对每条判据命令跑一遍并记录 rc + 输出**，rc≠0 的结论不得写入背景；判据性 grep 禁用 `2>/dev/null`。
- **评审对象里的未验证断言会被下游固化，不只是「被证伪」**：spec 是下游写手的唯一真源，自动写手会把它抽成 skill 章节／references 文件（见上条核查），于是**你没验证的写法会变成库里的长期规则**。所以发卡前逐条自验，**没验的一律标「⚠️ 未验证／已证伪」，且不要用「配方／规则」的规范口吻写**——口吻决定了它被当成可引用规范还是待验假设。实测：一份含已证伪正则的 spec 被原样固化成 skill 配方，靠事后人工才发现并修正。
- **卡完成后默认自动归档**：worker 产出的 md 在 `~/.hermes/kanban/attachments/<task_id>/`（归档保留），摘要仍在 `hermes kanban show <id>` 的 Latest summary；**orchestrator 汇总卡可直接引用 attachments 路径**（无需 parent 依赖）——这是无 parents 模式下最稳的汇总入参方式。

- **kanban_await.py timeout near-miss**: 当运行缓慢的 worker（如 xiaomi 耗时 545s）接近 600s 超时时，可能恰好在上次轮询后、超时检查前完成。kanban_await.py **不含 --extra-ticks 参数**（该参数不存在），超时后直接 exit code 1 退出。**兜底措施**：超时后立即用 `hermes kanban show <id>` 手动检查各卡状态——部分卡可能已在超时边缘完成。如果有多张卡同时等，先检查所有卡再决定是否重跑。对于预估超时的场景，直接使用 `--timeout 900`。 |
- **parents deadlock (已在新流程中规避)**: 如果仍使用 `parents=[...]` 且 worker 失败，synthesis 卡永久死锁。解决办法：创建不带 parents 的 fallback 卡，或手动 `kanban show` 读结果。
- **Orchestrator 自崩溃**: orchestrator 被派发后它的模型调用可能失败。此时 worker 已完成但无人合成。恢复：`kanban show t1/t2/t3` 手动读取各 worker 结果自行总结。
- **Gateway 故障**: 创建卡后长时间（>2分钟）所有卡状态为 `todo`，先运行 `hermes gateway status` 检查 gateway 是否存活。如果挂了，`hermes gateway run --replace` 重启。
- **时序竞态**: 无 parents 模式后，orchestrator 被立即派发。如果此时 worker 还没完成，orchestrator 读到的是 todo。**必须在 orchestrator body 中写明轮询逻辑**：`读取t1/t2/t3，如有任一为todo/blocked，等120秒后重读，最长等5分钟。超过的标记为[worker不可用]。`
- **某席连续失败**: MiniMax-M3.1-Flash 曾出现 `Iteration budget exhausted (150/150)`（推理链过长）与 `Auxiliary compression`（上下文超限）。重试 2 次后仍失败：建议切换为其他 worker 代审该维度，或收紧卡面/拆分附件；评审卡 `max_turns` 建议 60–80，先 attach 摘要再 complete（否则大报告可能永久丢失）。
- **Kimi 卡在 running 状态（不 crash 也不完成）**: 与 crash 不同，Kimi 可能显示 "running" 长达 10+ 分钟而无任何输出。这比 crash 更难检测——因为系统不会自动重试（未到 failure_limit）。**处理方式**：如果已有 ≥4/5 的 worker done 且 Kimi 超预期时间仍 running，直接跳过它，用其余 4 家结论汇总。不等了。
- **多 worker 同时失败**: 如果 3 个 worker 中 ≥2 个失败，orchestrator 只有 1 份结果，合成质量严重下降。建议告知用户后重试整个周期。
- **任一评审席 "needs_input" blocking**: 该席完成时可能状态为 `blocked(needs_input)` 而非 `done`。修复：`kanban complete <task_id> --summary "Reviewed, accepted"`
- **no auto-notify**: `kanban_complete` 的摘要不会自动推送到默认 profile 的会话。必须手动 `kanban_show`。
- **不要用过期轮询结果给席位定性**：汇总卡里写「worker-X 超时不可用」前，必须直接查卡的**当前**状态（`hermes kanban list` 或 `sqlite3 ~/.hermes/kanban.db "select task_id,status from task_runs where task_id='t_…'"`）——实测有 worker 在汇总卡落笔前 **2 分钟**就已 done，终裁因此把 5 席写成「4 席 + 发起方核准绳」，次日才被用户发现。迟到席位处置：把它的 run summary 原样补录进汇总卡 comment（`kanban_comment`）并注明「终裁时该席状态为 running，事后补录」，**既不谎报 5 席一致，也不丢它的结论**。
- **汇总卡可能产出两份同名报告，先比对再采用**：实测两份 `…终裁报告.md` / `…终裁报告_1.md`，一份出现乱码截断（中文夹半损坏字符），另一份干净。采用前比行数/字节/md5，**乱码那份是生成中途被截断的产物，逐字引用会污染下游**。
- **附件读不出来 ≠ 该席没结论**：实测某席附件只有 706 B 且整篇乱码，同一张卡的 run summary 却完整可用。此时记「**结论可用、证据不可查**」：依 summary 转述其结论，但**不得计入「独立验证已通过」**——独立验证的价值在证据，不在断言。
- **长跑席位可能偏题（≠ 卡死）**：「日志停更 + 附件空 + CPU 近 0」是**卡死**体征；「日志持续更新但内容与卡无关」是**偏题**体征（实测某 worker 因工具集含任务无关的能力，跑去调无关接口烧掉 20+ 分钟）。对偏题按降级流程走（≥4/5 done 即用其余席位汇总），并在最终报告里如实标注该席为「迟到席位」。
- **归档即清理**: worker 的工作区文件在归档后被清理。`kanban_show` 读到结果后记得保存，再 `kanban archive`。

## Verification

```bash
# Create a quick 2-card test
t1=$(hermes kanban create "【测试】验证GLM可达" --assignee architect --body "只回复OK")
sleep 90 && hermes kanban show $(echo "$t1" | grep -o 't_[a-f0-9]*')
```

## Support Files

- `references/kanban-timing-benchmarks.md` — 实测等待时间基准（15s dispatch），用于制定通信节奏
- `references/kanban-await-tool.md` — kanban_await.py 自动推送工具的用法和JSON格式说明
- `scripts/kanban_await.py` — 自动轮询脚本入口，skill目录内的副本
