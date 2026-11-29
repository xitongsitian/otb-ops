# 双 DN 实测摘要

## 环境

2026-11-29 使用 `otb-ops 0.1.0` 和 OpenTenBase 5.21.8 x86_64 二进制归档运行。服务端与 `psql` 均报告 PostgreSQL 10.0 @ OpenTenBase_v5.0，提交 `ac54d240f`。

| 节点 | 名称 | 回环端口 |
| --- | --- | ---: |
| GTM | `gtm0001` | 26404 |
| CN | `cn0001` | 26406 |
| DN1 | `dn0001` | 26407 |
| DN2 | `dn0002` | 26408 |

两个 DN 同属 `default_group`。本次初始化使用的归档 SHA-256 如下。

| 归档 | SHA-256 |
| --- | --- |
| `opentenbase-5.21.8-i.x86_64.tar.gz` | `6b4fff1b092fa36ac22290b9be75dfa52367cef546f3c8a136d8cd95d76eb8df` |
| `centos-7.tar` | `6df87645b7a7df08a6c7ca79d34077af3a6e5daa2efdfe4e45f0a06aab30db69` |

## 双 DN 演示

从干净目录解包并安装 CLI 后，执行 `OTB_OPS=<已安装的 CLI> bash demo/run.sh <运行 ID>`。以下为本轮实测摘录，运行 ID 和库名省略。39 条命令包括读取 CN 日志，实际退出码全部符合预期，整轮演示退出 0。 [复跑步骤](../demo/README.md)

| 用例 | DN1 / DN2 行数 | 实际结果 | 退出码 |
| --- | ---: | --- | ---: |
| 单节点显式声明 `TO NODE (dn0001)`，经 CN 插入 3 行 | 3 / 3 | 内容 `match`，DN2 被列为声明外落点 | 1 |
| 组复制表、空表 | 2 / 2、0 / 0 | 两例均为 `match` | 0 |
| 无主键重复行表 | 3 / 3 | 完整比较 `match` | 0 |
| DN2 的组表主键 1 改为空字符串 | 2 / 2 | DN1 仍为 SQL NULL，比较为 `different` | 1 |
| DN2 的无主键表交换两种值的重复次数 | 3 / 3 | `different`，每个值的出现次数为 1 / 2 或 2 / 1 | 1 |
| 对组表加 `--count-only` 或 `--max-rows 1` | 2 / 2 | `insufficient_evidence`，分别标记 `count_only`、`row_limit` | 2 |
| 对分片表核验、通过不存在的本地端点连接 CN | — | 分别报告 `not_replicated` 和 `coordinator_query_failed` | 2 |
| 在 SQL 文件中建表后执行除以零 | — | CLI 报错，CN、DN1、DN2 均查不到事务内新建的表 | 2 |
| 用实验角色查询及授权 | — | 授权前读表失败，授予 schema `USAGE` 和表 `SELECT` 后查询到 3 行 | 查询 3 → 0，授权 0 |
| 状态、节点、建库、正常 SQL 文件、日志尾部 | — | 服务端身份和节点元数据符合预期，SQL 执行成功，日志返回末两行 | 0 |

两份 JSON 为 CLI 默认输出的字段摘录，保留本次实测值。完整输出可按演示步骤重建。 [声明外落点](explicit-dn.json) · [同行数异值](group-replica.json)

## 独立复跑

独立审查使用 GPT-6.2 Astra xhigh。从另一干净目录安装后，通过 23 项单元测试、39 条演示命令和 8 项额外实库断言。 [边界用例复跑](../demo/README.md#边界用例)

| 独立实库用例 | 实际结果 | 退出码 |
| --- | --- | ---: |
| 两张实验表修改前 | 相同初值均为 `match` | 0 |
| SQL NULL 与 JSONB 字面量 `null` | 两台 DN 各 1 行，复合记录文本可区分两值，结果为 `different` | 1 |
| 元素相同、下界不同的数组 | 两台 DN 各 1 行，差异样本保留下标范围，结果为 `different` | 1 |
| 只有 `SELECT(id)` | 每个 DN 可计得 1 行，完整内容不可用 | 2 |
| RLS 生效或缺少 schema `USAGE` | 两个用例的 DN 行数均不可用，内容证据不足 | 2 |
| 使用 DN 端口作为 CN | 报告 `not_coordinator` | 2 |

## 启停与恢复

用安装后的 CLI 执行 `cluster stop`、`cluster start` 和最终停机，三次启停均退出 0。两次停机后的 `status` 均退出 2。重启后的 `status` 和 `nodes` 均退出 0，两台 DN 恢复原有注册记录。 [启停命令](../docs/USAGE.md#变更命令)
