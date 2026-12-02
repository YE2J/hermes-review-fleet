# 依赖说明：仓内脚本 vs 外部脚本

本仓的 skill 文档里出现的命令分两类：

## 一、仓内自带脚本（开箱可用）

位于各 skill 的 `scripts/` 目录，随仓库分发：

| 脚本 | 所属 skill | 作用 |
|---|---|---|
| `kanban_await.py` | `kanban-parallel-review` | 轮询 Kanban 卡状态，全部 done 后打印 summary |
| `probe_model_liveness.py` | `multi-model-orchestration` | 用真实推理请求探活每个模型 ID（`hermes doctor` 只探 `/models` 可达性） |
| `fleet_model_audit.py` | `kanban-worker-fleet` | 审计每个 profile 实际在跑哪个模型（配置 vs 实际计费模型） |
| `sync_worker_skills.py` | `kanban-worker-fleet` | 按需精准同步缺失 skill 到各 worker profile |
| `assert_table_row.py` | `kanban-worker` | 断言表内行数/字段值，供 worker 自检 |

用法示例：

```bash
python3 skills/autonomous-ai-agents/kanban-parallel-review/scripts/kanban_await.py <card_id> --timeout 1800
python3 skills/autonomous-ai-agents/multi-model-orchestration/scripts/probe_model_liveness.py --list
```

## 二、依赖本机环境的脚本（需自备）

以下脚本名在 skill 文档中出现，但属于**用户自建的本地运维脚本**，不在本仓分发范围内。
它们的作用在文档中都有说明，你可以按自己的环境写等价实现：

| 脚本名 | 作用 | 出现在 |
|---|---|---|
| `skill_sync_monthly.py` | 月度 cron：按白名单把 skill 分发到 worker profile | `kanban-worker-fleet` |
| `req_gate_audit.py` | 需求门禁前置机检（写 runbook 前必跑） | `standard-task-lifecycle` |
| `skills_sha_baseline.py` | 记录/比对 skill 库文件的 sha256 基线 | `task-handoff` |
| `wiki_deposit_audit.py` | 知识库沉淀审计 | `task-handoff` |
| `kanban_watch_report.py` | 看板状态巡检 | `kanban-orchestrator` |

> 这些是**接口约定**而非打包依赖：skill 文档写的是"跑这个脚本拿到证据"，
> 具体实现可以换成任何等价的取证手段。核心纪律是「先取证再声明」，
> 而不是「必须用某个脚本」。

## 三、运行时依赖

| 依赖 | 版本 | 用途 |
|---|---|---|
| Hermes Agent | ≥ 3.x | `hermes kanban` / `hermes profile` / `hermes config` / `hermes moa` |
| Python | 3.11+ | 部分 scripts 用 `scipy` / `pandas` 做独立复算 |
| 模型 API key | ≥ 2 个不同厂商 | 跨厂商互证的硬前提（同厂商不构成独立复核） |

`probe_model_liveness.py` 与 `fleet_model_audit.py` 读 `~/.hermes/` 下的配置与
`state.db`，只读不写。它们在你的机器上跑才有意义，仓内分发是为了让方法可复用。
