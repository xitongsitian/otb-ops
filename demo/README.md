# 双 DN 演示

演示连接独立 OpenTenBase 实验集群，创建本轮专属数据库、同名 schema 和角色。在 CN 写入合成数据后，脚本直连 DN2 构造两种同行数异值。实验对象保留供复查。连接角色需有建库和建角色权限，演示角色需能登录做权限对照。

## 运行

使用包含 `gtm0001`、`cn0001`、`dn0001` 和 `dn0002` 的实验集群，两台 DN 同属 `default_group`。已有兼容集群可直接使用，也可按使用说明初始化。 [本地集群引导](../docs/USAGE.md#可选的本地双-dn-环境)

从项目根目录执行，每次使用新的 1–24 位小写字母或数字运行 ID。

```bash
run_id="demo$(date +%s)"
out=$(mktemp -d)
bash demo/run.sh "$run_id" "$out/demo"
```

脚本用项目内的 `bin/otb-ops`，可通过 `OTB_OPS` 设置为已安装的入口。客户端优先由 `PSQL` 指定，其次取本地 A 实例自带的 `psql`，最后从 `PATH` 查找。默认 CN 连接为 `opentenbase@127.0.0.1:26406/postgres`。可用 `PGHOST`、`PGPORT`、`PGUSER`、`ADMIN_DATABASE`、`GTM_PORT`、`DN1_PORT`、`DN2_PORT` 和 `DEMO_TIMEOUT` 调整环境。若本机可读 CN 日志，脚本也会读取末两行，可用 `SERVER_LOG` 指定文件。

未指定输出位置时，脚本写入 `evidence/delivery/<运行 ID>/`。每次运行保留实际 SQL、拓扑、原始输出、命令和退出码。末尾的 `assertions.log` 和 `run.exit` 汇总核对结果。 [演示脚本](run.sh) · [双 DN 实测摘要](../evidence/RESULTS.md#双-dn-演示)

## 边界用例

下面的用例使用同一轮演示创建的新库和实验角色，核对 SQL NULL 与 JSONB `null`、数组下界、列权限、RLS、schema 权限和误连 DN 的行为。

```bash
cli="$PWD/bin/otb-ops"
bash demo/checks/run.sh "$run_id" "$cli" "$out/cases"
bash demo/checks/check-access.sh "$run_id" "$cli" "$out/access"
```

两条命令沿用 `PSQL`、`PGHOST`、`PGPORT`、`DN1_PORT`、`DN2_PORT`、`PGUSER`，各自在 `verdict.log` 留下通过或失败结果。 [独立复跑结果](../evidence/RESULTS.md#独立复跑)

## Codex 复跑

这一步需要可用的 Codex CLI 会话和可访问的实验端点。它会在新的临时项目安装 Skill 和 CLI，再对演示中的两张合成表发起只读核验。

```bash
demo_db="otb_demo_$run_id"
bash demo/run_agent.sh "$demo_db" "$demo_db" "$out/agent"
```

脚本使用 `PGHOST`、`PGPORT`、`PGUSER` 和参数给出的数据库，并优先使用本地 A 实例的客户端，随后使用 `PATH` 上的 `psql`。示例实测使用 Codex CLI 0.167.0。 [调用脚本](run_agent.sh) · [实测提示与结果](../evidence/AGENT.md)
