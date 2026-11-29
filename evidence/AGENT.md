# Codex Skill 实际调用

2026-11-29 使用 Codex CLI 0.167.0，在新的临时项目安装并加载 `otb-ops` Skill 和 CLI。检查对象为双 DN 演示产生的两张合成复制表。下方提示和结果为实际会话的节选，运行库名使用占位符。 [复跑命令](../demo/README.md#codex-复跑)

## 提示节选

> 请用 $otb-ops Skill 检查 OpenTenBase 实验集群的复制表。先确认你加载了项目安装的 Skill，执行 CLI 的只读检查。只查询本提示给出的实验表，输出每个表的声明节点、各 DN 行数、落点和内容分项、CLI 退出状态。沿用默认输出，不请求行值。
>
> 目标数据库和 schema 均为 `otb_demo_<run_id>`，表为 `explicit_dn` 与 `group_replica`。连接参数已在 libpq PG 环境变量中设置。

## 执行与结果节选

首次尝试 `status` 受会话的本机 socket 权限限制，退出 2。在获得实验回环端点访问权限后，Agent 执行 `otb-ops status`、`otb-ops nodes`，均退出 0。随后对两张表分别执行 `otb-ops replica-check --schema <schema> --table <table>`。

| 表 | 实际汇报的声明节点 | DN1 / DN2 行数 | 落点状态 | 内容状态 | CLI 退出码 |
| --- | --- | ---: | --- | --- | ---: |
| `explicit_dn` | `dn0001` | 3 / 3 | `finding`，声明外 DN2 实测有行 | `match` | 1 |
| `group_replica` | `dn0001`、`dn0002` | 2 / 2 | `ok` | `different`，DN2 与参考节点 DN1 内容不同 | 1 |

这两轮检查中，两台 DN 的 `rows_status` 均为 `complete`，`insufficient_nodes` 均为空。独立审查逐字段核对了 Agent 实际取得的两份 JSON 和双 DN 演示的对应输出，两份均完全一致。Codex 会话退出 0。 [声明外落点输出摘录](explicit-dn.json) · [内容差异输出摘录](group-replica.json)
