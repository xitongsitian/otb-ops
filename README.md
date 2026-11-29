# OpenTenBase 运维 CLI 与 Codex Skill

`otb-ops` 提供连接巡检、节点清单、建库、SQL 文件执行、读权限、日志和集群启停。复制表核验从 CN 读取目录声明，再直连已注册的 DN，分别报告物理落点和副本内容。遇到权限、连接或采集上限问题时，结果会列出具体证据缺口。

## 安装与使用

需要 Python 3.10+、Bash 和兼容 OpenTenBase 服务端的 `psql`。从本目录执行以下命令。

```bash
bash install.sh --prefix "$HOME/.local"
export PATH="$HOME/.local/bin:$PATH"
otb-ops --version
```

安装时加 `--skills-dir .agents/skills` 可同时把 Skill 放入当前项目。下例显式指定 CN，连接参数也可由 libpq 环境变量提供。

```bash
otb-ops --host 127.0.0.1 --port 26406 --user opentenbase --database postgres nodes
otb-ops --host 127.0.0.1 --port 26406 --user opentenbase --database postgres \
  replica-check --schema public --table inventory
```

复制表核验的 JSON 分别给出 `placement`、`content`。退出 0 表示核验通过，1 表示发现问题，2 表示证据不足或命令出错。 [使用说明](docs/USAGE.md)

## 验证

```bash
PYTHONPATH=src python3 -B -m unittest discover -s tests -v
```

双 DN 实测使用 OpenTenBase 5.21.8 安装包，服务端报告 `OpenTenBase_v5.0`（提交 `ac54d240f`）。演示记录含 39 条命令的核验结果，以及 Codex 从项目实际加载 Skill 后执行的只读核验。 [双 DN 演示](demo/README.md) · [设计与实测报告](docs/REPORT.md) · [实测摘要](evidence/RESULTS.md) · [Codex 调用记录](evidence/AGENT.md)
