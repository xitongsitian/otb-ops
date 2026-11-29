# otb-ops 使用说明

## 安装 CLI 和 Skill

从项目根目录执行。默认安装目录为 `~/.local`，`--skills-dir` 指定 `otb-ops` Skill 的父目录。下例在临时目录中安装 CLI 和项目 Skill。

```bash
work_dir=$(mktemp -d)
bash install.sh --prefix "$work_dir/install" --skills-dir "$work_dir/.agents/skills"
export PATH="$work_dir/install/bin:$PATH"
otb-ops --help
```

也可直接运行 `./bin/otb-ops --help`。

## 连接现有集群

使用兼容客户端和可直连的 CN、DN 端点。根据实际连接修改下例。需要密码认证时，使用 libpq 的 `.pgpass` 或 `PGPASSFILE` 为 CN 和各 DN 配置免交互认证。

```bash
export PGHOST=127.0.0.1 PGPORT=26406 PGUSER=opentenbase PGDATABASE=postgres
otb-ops status
otb-ops nodes
```

全局选项写在子命令前，支持 `--psql PATH`、`--host`、`--port`、`--user`、`--database` 和 `--timeout SECONDS`。默认单个子进程的最长运行时间为 30 秒。`logs --file PATH --lines 30` 读取本地日志，返回文件路径及行数组，无需数据库连接。

## 复制表核验

将下例的 schema 和表名改为目标普通复制表。每个 DN 的完整比较需要对 schema 有 `USAGE`，并对表的所有列有 `SELECT`。只有部分列可读时，工具可保留计数并标记内容不可用。缺少 schema 权限、没有可读列或行级安全对当前角色生效时，该节点的计数和内容均不可用。各 DN 独立读取本地快照，可在无并发写入的窗口复核。

```bash
otb-ops replica-check --schema ops_demo --table inventory
otb-ops replica-check --schema ops_demo --table inventory --count-only
```

完整快照每个 DN 默认最多 10,000 行，复合记录文本和 JSON 行文本合计最多 16 MiB。`--max-rows N` 可调整行数上限。超限仍保留准确行数，`rows_status` 标为 `row_limit` 或 `byte_limit`。

比较使用 PostgreSQL 的复合记录文本和 JSON 行文本，保留 SQL NULL、JSON `null`、数组下界和重复行次数。扫描顺序不影响结果。`--show-differences` 最多附上 10 个差异样本，包括 `row_text`、`row_json`、该行在两节点的出现次数及可用主键值。

| 结果 | 读法 |
| --- | --- |
| `declared_nodes`、`nodes` | CN 声明名单与逐个 DN 的直连状态、行数和内容采集状态。 |
| `placement` | `outside_declared` 列出已证实有行的声明外节点，`missing_declared` 记录缺少表的声明节点，`unknown_nodes` 记录无法核实的节点。声明外空表列在 `nodes` 中。 |
| `content` | `compared_nodes` 列出取得完整快照的比较节点。准确行数不同可确定 `different`。`match` 需要至少两份完整副本且相关节点均已核实。行数相同且只能取得计数时给出 `insufficient_evidence`。 |
| 退出 0、1、2 | 核验的顶层 `status` 对应 `ok`、`finding`、`incomplete`。退出 2 时也可查看已确认的差异和采集失败的节点。命令错误同样退出 2。 |

在实测的 5.21.8 上，单节点复制声明的表也观察到声明外 DN 有行。 [版本行为与结果](REPORT.md)

## Codex 调用

安装 Skill 并配置连接后，从含有 `.agents/skills/otb-ops/SKILL.md` 的项目目录启动一个新的 Codex 会话。

```bash
(cd "$work_dir" && codex)
```

将数据库和表改为实际对象。示例提示如下。

```text
$otb-ops 使用已配置的 OpenTenBase 连接，核验 postgres 库中的 ops_demo.inventory 复制表。
先查 CN 状态和节点，再报告声明节点、各 DN 行数、落点状态、内容状态和退出码。保持行值隐藏。
```

双 DN 演示复跑、实际会话的提示和结果见 [演示说明](../demo/README.md) 和 [Codex 调用记录](../evidence/AGENT.md)。

## 变更命令

在实验集群中使用具备建库、建角色和查询权限的连接角色。下例建立独立库和只读角色。

```bash
demo_db="otbops_demo_$(date +%s)_$$"
demo_role="${demo_db}_reader"
otb-ops create-database "$demo_db"
cat >"$work_dir/setup.sql" <<SQL
CREATE SCHEMA ops_demo;
CREATE TABLE ops_demo.inventory (id integer PRIMARY KEY, label text)
    DISTRIBUTE BY REPLICATION TO GROUP default_group;
INSERT INTO ops_demo.inventory VALUES (1, 'demo');
CREATE ROLE $demo_role NOLOGIN;
SQL
otb-ops --database "$demo_db" apply-sql --file "$work_dir/setup.sql"
otb-ops --database "$demo_db" grant-select \
  --schema ops_demo --table inventory --role "$demo_role" --with-schema-usage
otb-ops --database "$demo_db" replica-check --schema ops_demo --table inventory
```

`grant-select` 授予该表的 `SELECT`，加 `--with-schema-usage` 时同时授予该 schema 的 `USAGE`。`cluster` 通过既有管理脚本启停，按 `PATH PROFILE ACTION` 传参。以下适用于本项目的 A 配置。

```bash
otb-ops --timeout 120 cluster stop --control-script "$PWD/cluster.sh" --profile A
otb-ops --timeout 120 cluster start --control-script "$PWD/cluster.sh" --profile A
otb-ops status
```

`cluster` 的 JSON 包含管理脚本的 `control_exit_code`、`stdout` 及 `stderr`。重启后可用 `status` 与 `nodes` 核对连通性和拓扑。

## 可选的本地双 DN 环境

使用 `cluster.sh A init` 在新的目录初始化实验集群。该入口需要 64 位 Linux 的普通用户、Bash、GNU tar、`sha256sum`、OpenTenBase 5.21.8 二进制归档及含指定兼容层的 CentOS 7 OCI 归档。从本目录执行，并将归档变量指向手头的文件。实测所用归档的摘要见 [实测环境](../evidence/RESULTS.md)。

```bash
export LABULT_OTB_PACKAGE=/path/to/opentenbase-5.21.8-i.x86_64.tar.gz
export LABULT_COMPAT_OCI=/path/to/centos-7.tar
export LABULT_RUNTIME=$(mktemp -d)
./cluster.sh A init
```

`init` 会启动绑定回环地址的独立实验实例，采用 trust 认证。A 配置的 GTM、CN、DN1、DN2 端口分别为 26404、26406、26407、26408。记录 `LABULT_RUNTIME` 供后续会话使用。若省略此变量，默认使用 `/tmp/labult-otb-$(id -u)`。已有实例用 `./cluster.sh A start` 启动，用 `./cluster.sh A stop` 停止。

在当前终端配置归档中的客户端和兼容库。

```bash
cluster_dir="${LABULT_RUNTIME:-/tmp/labult-otb-$(id -u)}/A"
export PATH="$cluster_dir/binpkg/bin:$PATH"
export LD_LIBRARY_PATH="$cluster_dir/binpkg/lib:$cluster_dir/compat/usr/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PGHOST=127.0.0.1 PGPORT=26406 PGUSER=opentenbase PGDATABASE=postgres
otb-ops status
```
