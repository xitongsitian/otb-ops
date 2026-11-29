---
name: otb-ops
description: Use the otb-ops CLI for OpenTenBase administration and replica verification, including comparing declared placement with direct data-node evidence, checking replica contents, inspecting cluster status and logs, or performing requested database and cluster operations.
---

# OpenTenBase 运维

使用 `otb-ops` 采集证据。先用 `otb-ops --help` 或用户指定的安装路径确认入口。全局连接选项 `--psql`、`--host`、`--port`、`--user`、`--database`、`--timeout` 放在子命令之前，也可以沿用目标环境的 libpq 连接设置和免交互认证。缺少连接参数时先查当前项目的运行说明。保留凭据在本地认证配置中。

## 巡检和复制表核验

- 用 `status` 检查目标 CN 的连通性和服务端版本，用 `nodes` 查看注册节点。两项结果可用于确认核验目标与拓扑。
- 用 `replica-check --schema SCHEMA --table TABLE` 核对 CN 目录声明和各 DN 的直连结果。比较涉及多个独立节点快照，遇到并发写入时在业务允许的稳定窗口复核。保持默认的行值隐藏，只有用户要求查看差异样本时才加 `--show-differences`。
- 从 `declared_nodes`、`nodes` 和 `placement` 汇报声明、每个 DN 的实际行数及证据缺口。`outside_declared` 表明目录未列的 DN 上确实有行。对已测 OpenTenBase 5.21.8，应结合该版本的路由行为解读。数据库缺陷的判定需要适用于该版本的产品约定。
- 用 `content.status` 区分 `match`、`different` 和 `insufficient_evidence`。不同的准确行数已可确定内容不同。行数相同需有至少两个副本的完整行比较才能确定内容一致。仅有部分列权限时可能取得计数，但完整内容仍不可用。查看各 DN 的 `rows_status` 和错误来说明证据缺口。退出 0、1、2 分别对应 `ok`、`finding`、`incomplete`。退出 2 时仍应汇报已确认的发现及缺失证据。
- 用 `logs --file PATH [--lines N]` 读取目标实例的指定本地日志。按用户问题选取相关条目，避免转发无关敏感内容。

## 授权变更

依据用户对目标实例和具体动作的授权调用下列命令。核对变更对象和输入，执行后检查命令结果及相关状态。

| 操作 | 命令 |
| --- | --- |
| 建库 | `create-database NAME` |
| 执行用户指定的 SQL 文件 | `apply-sql --file PATH` |
| 授予表查询权限 | `grant-select --schema SCHEMA --table TABLE --role ROLE [--with-schema-usage]` |
| 用既有管理脚本启停 | `cluster start\|stop --control-script PATH --profile PROFILE` |

`apply-sql` 在事务中执行指定文件，先确认文件内容及目标数据库。启停脚本按 `PATH PROFILE ACTION` 接收参数。失败后先查执行结果和现态再决定是否重试。
