#!/usr/bin/env bash
set -euo pipefail

demo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
package_dir=$(dirname -- "$demo_dir")
if [[ $# -lt 1 || $# -gt 2 || ! $1 =~ ^[a-z0-9]{1,24}$ ]]; then
    printf 'Usage: %s RUN_ID [EVIDENCE_DIR]\nUse a new run ID with 1–24 lowercase ASCII letters or digits.\n' "$0" >&2
    exit 2
fi

run_id=$1
output=${2:-$package_dir/evidence/delivery/$run_id}
database="otb_demo_$run_id"
schema=$database
reader="otb_read_$run_id"
runtime_a=${LABULT_RUNTIME:-/tmp/labult-otb-$(id -u)}/A
cli=${OTB_OPS:-$package_dir/bin/otb-ops}
host=${PGHOST:-127.0.0.1}
gtm_port=${GTM_PORT:-26404}
cn_port=${PGPORT:-26406}
dn1_port=${DN1_PORT:-26407}
dn2_port=${DN2_PORT:-26408}
sql_admin=${PGUSER:-opentenbase}
admin_database=${ADMIN_DATABASE:-postgres}
timeout=${DEMO_TIMEOUT:-5}
server_log=${SERVER_LOG:-$runtime_a/cn0001-server.log}
absent_socket="/tmp/otb-demo-absent-$(id -u)-$$"

if [[ -n ${PSQL:-} ]]; then
    psql_bin=$PSQL
elif [[ -x $runtime_a/binpkg/bin/psql ]]; then
    psql_bin=$runtime_a/binpkg/bin/psql
    export LD_LIBRARY_PATH="$runtime_a/binpkg/lib:$runtime_a/compat/usr/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
else
    psql_bin=psql
fi

command -v "$cli" >/dev/null
command -v "$psql_bin" >/dev/null
command -v python3 >/dev/null
if [[ -e $absent_socket || -L $absent_socket ]]; then
    printf 'Expected nonexistent socket directory: %s\n' "$absent_socket" >&2
    exit 2
fi

export LC_ALL=C PGCONNECT_TIMEOUT="$timeout" PGCLIENTENCODING=UTF8
unset PGOPTIONS PGHOSTADDR PGSERVICE PGSERVICEFILE

mkdir -p -- "$(dirname -- "$output")"
mkdir -- "$output"
output=$(cd -- "$output" && pwd)
finish_record() {
    local rc=$?
    printf '%s\n' "$rc" >"$output/run.exit"
    printf 'Evidence: %s (exit %s)\n' "$output" "$rc"
}
trap finish_record EXIT
mkdir -- "$output/sql"

# The generated SQL is the exact input used by both the CLI and psql. Names are
# formed from the validated run ID and fixed ASCII prefixes.
for template in "$demo_dir"/sql/*.sql; do
    sed -e "s/@SCHEMA@/$schema/g" -e "s/@READER@/$reader/g" "$template" \
        >"$output/sql/${template##*/}"
done
printf 'recorded_utc\tstdout\tstderr\texpected_exit\tactual_exit\tcommand\n' >"$output/commands.tsv"
{
    printf 'run_id\t%s\ndatabase\t%s\nschema\t%s\nreader\t%s\n' "$run_id" "$database" "$schema" "$reader"
    printf 'host\t%s\ngtm_port\t%s\ncn_port\t%s\ndn1_port\t%s\ndn2_port\t%s\n' "$host" "$gtm_port" "$cn_port" "$dn1_port" "$dn2_port"
    printf 'admin_database\t%s\nadmin_user\t%s\ntimeout\t%s\n' "$admin_database" "$sql_admin" "$timeout"
    printf 'psql\t%s\notb_ops\t%s\nld_library_path\t%s\n' "$psql_bin" "$cli" "${LD_LIBRARY_PATH:-}"
} >"$output/environment.tsv"

record() {
    local file=$1 expected=$2 actual=0
    shift 2
    "$@" >"$output/$file" 2>"$output/$file.stderr" || actual=$?
    {
        printf '%s\t%s\t%s\t%s\t%s\t' "$(date -u +%FT%TZ)" "$file" "$file.stderr" "$expected" "$actual"
        printf '%q ' "$@"
        printf '\n'
    } >>"$output/commands.tsv"
    if [[ $actual != "$expected" ]]; then
        printf '%s exited %s, expected %s. See %s\n' "$file" "$actual" "$expected" "$output" >&2
        return 1
    fi
}

sql() {
    local file=$1 expected=$2 port=$3 db=$4 user=$5
    shift 5
    record "$file" "$expected" "$psql_bin" -X -w -h "$host" -p "$port" -d "$db" -U "$user" \
        -v ON_ERROR_STOP=1 -P pager=off "$@"
}

ops() {
    local file=$1 expected=$2 db=$3
    shift 3
    record "$file" "$expected" "$cli" --psql "$psql_bin" --host "$host" --port "$cn_port" \
        --user "$sql_admin" --database "$db" --timeout "$timeout" "$@"
}

replica() {
    local file=$1 expected=$2 table=$3
    shift 3
    ops "$file.json" "$expected" "$database" replica-check --schema "$schema" --table "$table" "$@"
}

snapshots() {
    local stage=$1
    sql "dn1-$stage.json" 0 "$dn1_port" "$database" "$sql_admin" -qAt -f "$output/sql/snapshot.sql"
    sql "dn2-$stage.json" 0 "$dn2_port" "$database" "$sql_admin" -qAt -f "$output/sql/snapshot.sql"
}

record psql-version.log 0 "$psql_bin" --version
record otb-ops-version.log 0 "$cli" --version
sql cn-topology.log 0 "$cn_port" "$admin_database" "$sql_admin" -a -f "$output/sql/topology.sql"
sql dn1-topology.log 0 "$dn1_port" "$admin_database" "$sql_admin" -a -f "$output/sql/topology.sql"
sql dn2-topology.log 0 "$dn2_port" "$admin_database" "$sql_admin" -a -f "$output/sql/topology.sql"
ops status.json 0 "$admin_database" status
ops nodes.json 0 "$admin_database" nodes
ops create-database.json 0 "$admin_database" create-database "$database"
ops setup.json 0 "$database" apply-sql --file "$output/sql/setup.sql"
ops rollback-apply.json 2 "$database" apply-sql --file "$output/sql/rollback_apply.sql"
sql rollback-cn0001.json 0 "$cn_port" "$database" "$sql_admin" -qAt -f "$output/sql/rollback_check.sql"
sql rollback-dn0001.json 0 "$dn1_port" "$database" "$sql_admin" -qAt -f "$output/sql/rollback_check.sql"
sql rollback-dn0002.json 0 "$dn2_port" "$database" "$sql_admin" -qAt -f "$output/sql/rollback_check.sql"
snapshots before-load
ops load.json 0 "$database" apply-sql --file "$output/sql/load.sql"
snapshots before-injection
sql cn-catalog-and-read.log 0 "$cn_port" "$database" "$sql_admin" -a -f "$output/sql/catalog_and_read.sql"

replica explicit-dn 1 explicit_dn
replica group-match 0 group_replica
replica empty-match 0 empty_replica
replica duplicate-match 0 duplicate_replica
replica not-replicated 2 sharded_data

sql inject-dn2.log 0 "$dn2_port" "$database" "$sql_admin" -a -f "$output/sql/inject_dn2.sql"
snapshots after-injection
replica group-different 1 group_replica --show-differences
replica group-different-default 1 group_replica
replica duplicate-different 1 duplicate_replica --show-differences
replica count-only 2 group_replica --count-only
replica budget 2 group_replica --max-rows 1

record connection-failed.json 2 "$cli" --psql "$psql_bin" --host "$absent_socket" --port "$cn_port" \
    --user "$sql_admin" --database "$database" --timeout "$timeout" replica-check --schema "$schema" --table group_replica

sql reader-before.log 3 "$cn_port" "$database" "$reader" -qAt -f "$output/sql/reader_access.sql"
ops grant-select.json 0 "$database" grant-select --schema "$schema" --table explicit_dn --role "$reader" --with-schema-usage
sql reader-after.json 0 "$cn_port" "$database" "$reader" -qAt -f "$output/sql/reader_access.sql"

printf '%s\n' 'demo log entry 1' 'demo log entry 2' 'demo log entry 3' >"$output/log-input.txt"
ops log-tail.json 0 "$database" logs --file "$output/log-input.txt" --lines 2
if [[ -r $server_log ]]; then
    ops server-log-tail.json 0 "$database" logs --file "$server_log" --lines 2
fi
record assertions.log 0 python3 -I "$demo_dir/verify.py" "$output" "$run_id"
cat -- "$output/assertions.log"
