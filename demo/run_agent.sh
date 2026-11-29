#!/usr/bin/env bash
set -euo pipefail

if (( $# != 3 )); then
    printf 'Usage: %s DATABASE SCHEMA NEW_EVIDENCE_DIR\n' "$0" >&2
    exit 2
fi
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
database=$1
schema=$2
mkdir -- "$3"
evidence=$(cd -- "$3" && pwd)
work=$(mktemp -d /tmp/otb-ops-agent.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
bash "$root/install.sh" --prefix "$work/install" --skills-dir "$work/.agents/skills" >"$evidence/install.log"
runtime=${LABULT_RUNTIME:-/tmp/labult-otb-$(id -u)}/A
if [[ -x $runtime/binpkg/bin/psql ]]; then
    export PATH="$runtime/binpkg/bin:$PATH"
    export LD_LIBRARY_PATH="$runtime/binpkg/lib:$runtime/compat/usr/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
export PATH="$work/install/bin:$PATH"
unset PGHOSTADDR PGOPTIONS PGSERVICE PGSERVICEFILE
export PGHOST="${PGHOST:-127.0.0.1}" PGPORT="${PGPORT:-26406}" PGUSER="${PGUSER:-opentenbase}" PGDATABASE="$database"

{
    cat <<'PROMPT'
请用 $otb-ops Skill 检查 OpenTenBase 实验集群的复制表。先读取项目安装的 Skill，再用 CLI 执行只读检查。只查询指定实验表，报告声明节点、各 DN 行数、落点和内容分项及 CLI 退出状态。保留证据缺口，沿用默认的行值隐藏设置。
PROMPT
    printf '\n目标数据库 %s，schema %s，表为 explicit_dn 与 group_replica。连接参数已在 libpq PG 环境变量中设置。\n' "$database" "$schema"
} >"$evidence/prompt.md"

command=(timeout "${OTB_AGENT_TIMEOUT:-150s}" codex exec --ephemeral --ignore-user-config --skip-git-repo-check
    --approve-for-me -C "$work" --json -o "$evidence/response.md" -)
{
    printf 'PGHOST=%q PGPORT=%q PGUSER=%q PGDATABASE=%q\n' "$PGHOST" "$PGPORT" "$PGUSER" "$PGDATABASE"
    printf '%q ' "${command[@]}"
    printf '< %q\n' "$evidence/prompt.md"
} >"$evidence/command.txt"
codex --version >"$evidence/cli-version.txt"
status=0
"${command[@]}" <"$evidence/prompt.md" >"$evidence/events.jsonl" 2>"$evidence/stderr.log" || status=$?
printf 'exit_code=%s\n' "$status" >"$evidence/status.txt"
exit "$status"
