# hermes-review-fleet

> Multi-agent review & orchestration skills for [Hermes Agent](https://github.com/NousResearch/hermes-agent).

一套**多模型 / 多 Agent 评审流水线**的工程方法论：把「一次任务」拆成多个独立评审席并行执行，
用异族模型互证、机器化门禁、证据链取证和显式仲裁，把「看起来对」变成「可复核地对」。

面向的是**任何需要交叉评审的任务**——代码评审、架构评审、研究结论复核、方案审计，
不绑定某个具体业务领域。

---

## 为什么需要它

单个模型的自评有三个已知缺陷：

| 缺陷 | 表现 | 本仓的对策 |
|---|---|---|
| **同族偏差** | 同一个模型的两次输出高度相关，"复核"变成"复读" | 跨厂商分席（见 `multi-model-orchestration`） |
| **结论无证据** | 「已修复」「已验证」但没有可复核的取证 | `agent-claim-verification` 的独立复算门禁 |
| **无仲裁机制** | 多席分歧时靠"最后一个说话的人赢" | `merge-reconciler` + `deepseek-review-seat` 的异族仲裁 |

---

## 15 个 Skill

### 核心评审流水线

| Skill | 作用 |
|---|---|
| `kanban-parallel-review` | 5 席 + 聚合器并行评审的编排手册（阶段0 事实层 → 5 评审席 → 汇总席） |
| `kanban-worker-fleet` | 组建多 provider worker 舰队：SOUL 身份、模型档位、并发与看板配置 |
| `kanban-orchestrator` | 编排官视角：任务分解、派卡、失败重试、超时看门狗 |
| `kanban-worker` | worker 视角纪律：停止条件、发现严重问题立即停手上报 |
| `moa-multi-model-review` | MOA 原生多模型圆桌：判别器、成本结构、载荷档位 |
| `multi-model-orchestration` | **选型决策表**：什么问题该走 delegate / Kanban / MOA |
| `dynamic-model-routing` | 按任务复杂度动态路由模型档位，控制 token 成本 |
| `reviewer-eval-set` | 评审席的**基准集**：先证明这套 reviewer 本身有效 |
| `deepseek-review-seat` | 独立复核席（换厂商）：证据带行号、反向负例、只复核不实施 |
| `merge-reconciler` | 中立第三方解决 agent 之间的合并冲突 |
| `multi-agent-system-evaluation` | 4 角色并行评估系统/策略方案，附冲突解决与复核车道 |
| `doubt-driven-development` | 高风险决策前的对抗式审查：隔离上下文找错，不背书 |
| `task-handoff` | 复杂任务状态落盘，跨会话恢复不丢上下文 |
| `standard-task-lifecycle` | 五阶段任务管控：分诊 → 需求确认 → 方案 → 执行 → 归档 |
| `agent-claim-verification` | **验收铁律**：worker 自报 ≠ 已完成，独立取证才采信 |

---

## 核心设计原则

1. **诚实铁律** — 没有命令输出就是"未验证"，不声明"已执行"。发现无法验证项标 ⚠️。
2. **双源对账** — 结论须同时取权威来源交叉核对，「席自己说的」与「实测到的」分列。
3. **异族互证** — 复核席换厂商，避免同族互证；每席自建反例，汇总席仲裁。
4. **机器化门禁** — 判据写成可执行脚本，人工判断只留在无判据的开放域。
5. **失败可见** — 门禁不过就是不过，不降级「先用用看」，把裁决权交回用户。

---

## 安装

```bash
git clone https://github.com/<your-account>/hermes-review-fleet.git
cd hermes-review-fleet

# 安装全部 skill 到 Hermes 技能库
./scripts/install.sh ~/.hermes/skills
```

或者手动复制任意一个 skill 目录：

```bash
cp -r skills/autonomous-ai-agents/kanban-parallel-review ~/.hermes/skills/autonomous-ai-agents/
```

单个 skill 目录是自包含的：只需 `SKILL.md` + 同目录的 `references/` / `scripts/`。

---

## 目录结构

```
skills/
  autonomous-ai-agents/      # 评审编排、多模型协作
  devops/                    # worker / orchestrator 纪律、验收
  software-development/      # 对抗式审查、任务交接
scripts/
  install.sh                 # 安装脚本
docs/
  ARCHITECTURE.md            # 评审流水线架构图与时序
  DEPENDENCIES.md            # 仓内脚本 vs 外部脚本、运行时依赖
```

---

## 依赖

- **Hermes Agent** ≥ 3.x（`hermes` CLI；需要 `kanban` 子命令与多 profile 支持）
- Python 3.11+（部分 scripts 用到 `scipy` / `pandas` 做独立复算）
- 至少 2 个不同厂商的模型 API key 才能跑通跨厂商互证

## License

MIT — 见 [LICENSE](LICENSE)。

## 致谢

本仓使用 [Hermes Agent](https://github.com/NousResearch/hermes-agent)（MIT, Nous Research）的
技能格式与运行时。`references/` 中部分段落改编自该项目的官方技能文档，已在
[NOTICE](NOTICE) 中逐项标注。
