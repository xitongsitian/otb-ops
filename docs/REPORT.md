# 复制表核验设计与实测报告

## 方法

使用 OpenTenBase 5.21.8 二进制发行包，服务端为 `OpenTenBase_v5.0`，提交 `ac54d240f`。实验集群包含一个 GTM、一个 CN 与同属 `default_group` 的两台 DN。 [版本与拓扑](../evidence/RESULTS.md#环境)

CLI 在 CN 读取复制表的 `pgxc_class.nodeoids`、`pgroup`、节点组与 `pgxc_node`。它同时保留表声明和组成员，直连每台注册 DN，核对节点名、类型、节点 ID、服务端端口及当前库。节点侧查询确认本地表和角色权限，在单条只读语句的本地快照内获取计数与行。 [核验实现](../src/otb_ops/replica.py)

在 CN 建立单 DN 声明表、组复制表、空表、无主键重复行表和分片对照表。先观察正常 CN 写入得到的物理布局，再在独立实验库的 DN2 直连会话中构造同数异值。 [建表 SQL](../demo/sql/setup.sql) · [装载 SQL](../demo/sql/load.sql) · [对照 SQL](../demo/sql/inject_dn2.sql)

## 结果

在单节点显式声明下，CN 插入 3 行后两台 DN 各有 3 行且内容相同，DN2 被列为声明外落点，CLI 退出 1。组复制表及空表的完整副本比较分别为 2 / 2 行、0 / 0 行，均退出 0。DN2 的人工对照涉及主键 1 从 SQL NULL 改为空字符串，以及无主键表中重复值次数变化。两种对照的准确行数保持相等，完整比较均报告内容不同，退出 1。两台 DN 均有 2 行的组表只计数或超限时，内容标为 `insufficient_evidence`，退出 2。 [实测用例、状态和退出码](../evidence/RESULTS.md#双-dn-演示)

在新库复跑的 39 条演示命令取得预期退出码，独立复核另通过 23 项单元测试和 8 项实库边界断言。只有列级权限时可取得计数，缺少 schema 权限或 RLS 对角色生效时计数不可用。Codex 在临时项目加载 Skill 后，准确汇报了声明外落点和内容差异。停机与重启也通过已安装 CLI 验证。 [独立复跑与启停](../evidence/RESULTS.md) · [Codex 调用记录](../evidence/AGENT.md)

## 计算过程

每个 DN 以 PostgreSQL 复合记录文本和 JSON 行文本组成行键，按键统计出现次数。复合记录文本保留 SQL NULL、JSONB `null` 与数组下界的区别，JSON 行文本提供列名。键的出现次数与扫描顺序无关。对于主键 1 的人工异值，NULL 行在 DN1 / DN2 的出现次数是 1 / 0，空字符串行是 0 / 1，两台节点总行数均为 2。

准确总行数不同可直接判定内容差异。同数时，`match` 需要至少两份完整副本并核实所有相关节点。每个 DN 默认最多采集 10,000 行、16 MiB 行文本，超限或仅计数时保留准确计数。默认输出隐藏行值，`--show-differences` 最多输出 10 个差异行样本。 [核验实现](../src/otb_ops/replica.py)

声明外 DN 直连至少发现一行才列入 `outside_declared`。声明节点及实际有行的节点参与内容比较，声明外空表保留独立节点状态。权限和可达性的缺口分别出现在节点、落点或内容字段中。 [输出说明](USAGE.md#复制表核验)

## 结论

复制表核验可独立标识声明外副本和同行数异值。5.21.8 的观测与同提交的目录和路由实现一致。`TO NODE` 写入显式节点清单，非分片表缺少有效 `pgroup` 时运行路由使用注册 DN。显式单节点复制的产品约定待上游确认。 [写入目录的源码](https://github.com/OpenTenBase/OpenTenBase/blob/ac54d240fb7f1ab22b849ced7a8460d20a8e849c/src/backend/catalog/heap.c#L1392-L1401) · [运行路由的源码](https://github.com/OpenTenBase/OpenTenBase/blob/ac54d240fb7f1ab22b849ced7a8460d20a8e849c/src/backend/pgxc/locator/locator.c#L685-L776)
