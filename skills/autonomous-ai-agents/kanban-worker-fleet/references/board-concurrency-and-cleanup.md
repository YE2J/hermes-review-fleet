# 看板并发、排查与清理（operational depth）

聚合器视角的操作细节。SKILL.md 里是always-on 规则，这里是需要时才展开的深度。

---

## 一、解析真实并发上限（绝不只看 config 值）

`hermes config get kanban` 显示的 `max_in_progress: null` **不等于**「未知」，也**不等于**「无上限」——dispatcher 会把未设/非法值送进推导回退。看**生效值**：

```bash
~/.hermes/hermes-agent/venv/bin/python -c "
import sys; sys.path.insert(0,'~/.hermes/hermes-agent')
from hermes_cli.kanban_db_dispatch import resolve_max_in_progress, configured_max_in_progress, derive_default_max_in_progress, _memory_pressure_level
c = configured_max_in_progress()
print('configured =', c)
print('derived    =', derive_default_max_in_progress())
print('effective  =', resolve_max_in_progress(c))
print('pressure   =', _memory_pressure_level())
"
```

语义（源自 `hermes_cli/kanban_db_dispatch.py`）：

| 层 | 行为 |
|---|---|
| 显式正整数 | 直接用该值（`configured` 优先） |
| 未设/非法 | 推导：`clamp(MemTotal / 512MB, 2, 8)` — 下限 2（最小 VM 也要能推进），上限 8（更多 fan-out 必须显式写进 config） |
| 内存采样不可用 | **fail-open → 无上限** |

⚠️ 公式只给推导值。真正生效的全局上限是 `resolve_max_in_progress()`；在派生逻辑不适用的平台上它返回 `None`（= 无上限），因此**同样的 config 值在不同主机上可能一个是「封顶」、一个是「不限」，只能实测不能推断**。

两个独立上限，必须分别查：

- `kanban.max_in_progress` — 全局（host level，跨板计数）
- `kanban.max_in_progress_per_profile` — 每个 assignee；设了就把多余卡放进 `skipped_per_profile_capped` 桶

另有 tick 内的 `_memory_pressure_level()` 实时内存压力守卫，**静态上限看不见它**，可能单独让一趟 tick 被节流。

## 二、「我的卡怎么不跑」排查顺序

| 序 | 原因 | 判据 | 处置 |
|---|---|---|---|
| 1 | **父卡依赖**（最常见，且是正确行为） | `hermes kanban show <id>` 输出带 `parents: ...` | 等父卡 done；只有依赖确实错才动手 |
| 2 | 每 profile 上限 | 同一 assignee 已有 running 卡且 `max_in_progress_per_profile` 非空 | 等，或改上限 |
| 3 | 全局上限 / 内存压力 | 见上节探针 | 等下一 tick |
| 4 | assignee 不是 Hermes profile（控制面 lane） | 日志/结果桶 = `skipped_nonspawnable` | 预期稳态，不是故障 |
| 5 | 卡未分配 assignee | 桶 = `skipped_unassigned` | 补 assignee（或看 `kanban.default_assignee`） |
| 6 | 连续失败后的重派守卫 | 桶 = `respawn_guarded` | 查 `consecutive_failures` / `last_failure_error` |

**不要把「依赖等待」说成「没有空闲并发槽位」**——两者的修复方向相反（等 vs 解除 link），用户会按错的去操作。

**同理不要为了「让卡动起来」而解除真实门控**：验证/审计卡在产物尚不存在时跑起来，等于什么都没验（这正是「先在 create 里传 `--parent`、事后再 link」的代价——dispatcher 的 tick 只有几十秒，这个 race 你经常会输）。补救只有两步：`hermes kanban reclaim <child_id>` 停掉过早启动的 worker，再 `hermes kanban link <parent_id> <child_id>` 装回门控（会自动把子卡降回 `todo`）。顺带如实汇报浪费掉的 worker 时间。

## 三、板的真实占用（先量，再决定要不要清）

```bash
du -sh ~/.hermes/kanban ~/.hermes/kanban.db
for d in workspaces logs attachments; do printf '%-12s %s\n' "$d" "$(du -sh ~/.hermes/kanban/$d | cut -f1)"; done
ls -lt ~/.hermes/kanban/logs/ | tail -3      # 最老日志 → 判断 gc 是否删得到
find ~/.hermes/kanban/logs -name '*.log' -mtime +30 | wc -l
```

典型量级：整个看板个位数 MB（日志往往是大头，其次附件，`kanban.db` 1-2 MB）。**用「释放磁盘」当理由基本不成立**，用户真正想要的通常是清视图或让卡跑快一点。

## 四、附件：purge 前必须先证明有一份副本

交付物（评审报告/判决/导出的 CSV）经常**只存在于 `~/.hermes/kanban/attachments/<task_id>/`**，项目目录没有、git 没有。先算清「有多少份只在板里」，再谈任何 `--rm`：

```bash
# 逐个附件检查项目目录里有没有同名副本，列出「仅存于 kanban」的
P=<项目产物目录>
for f in $(find ~/.hermes/kanban/attachments -type f); do b=$(basename "$f"); [ -f "$P/$b" ] || echo "仅存于 kanban: $f"; done | wc -l
```

（上面这条**只用于计数**；真的要拷贝时用 `find -exec` 形式，见 SKILL.md —— 含换行符的文件名会被 `$(...)` 切碎。）

### 备份与校验

```bash
BK=~/.hermes/kanban_attachments_backup_$(date +%Y%m%d); mkdir -p "$BK"
cd ~/.hermes/kanban/attachments
find . -type f -exec sh -c 'cp "$1" "$2/$(echo "$1" | cut -d/ -f2)__$(basename "$1")"' _ {} "$BK" \;
# 字节级校验——只看文件数会因换行名漏拷而假绿
src=$(find ~/.hermes/kanban/attachments -type f -exec cat {} + | wc -c)
dst=$(find "$BK" -type f -exec cat {} + | wc -c)
[ "$src" = "$dst" ] && echo "✅ 字节一致 $src" || echo "⚠️ 不一致 src=$src dst=$dst"
```

落点必须在 kanban 目录之外，否则备份本身会成为下次清理的候选。

**归档 ≠ 删除**：`archive` 只把它移出默认视图，附件文件原地不动，随时 `--archived` 可查、也可 unarchive 回来。所以「已完成的内容能不能释放」的正确答法是分三层（视图 / 数据库行 / 附件文件），而不是一个「能」或「不能」。

## 五、复核「方案 / runbook」类交付物

一张卡如果交付的是 runbook 或修复步骤而不是**已执行的变更**，它就没有经过执行验证——worker 的零副作用纪律恰好让「不可执行的命令序列」也能过审并落成 done。花阶段 2 之前先验：

1. **每个命令都跑 `--help`**，逐个参数名核对是否存在（凭记忆或类比写的参数名会整段作废）。
2. **根因结论 vs 卡自己引用的证据**：若结论与它引用的成功案例/日志相矛盾，那是重新推导错了，不是发现。
3. **先搜本地 skill 库**：只有卡 body 的 worker 会把本地 skill 早已实测过的问题重新推导一遍，而且很可能推错——后续卡 body 里要写死相关 skill 的指针。

任一项不过：用 `kanban_comment` 写清「错在哪 + 证据 + 正解」，然后 **complete 这张卡并附修正后的结论**，不要把已经答完的卡留在 `blocked` 上过期。
