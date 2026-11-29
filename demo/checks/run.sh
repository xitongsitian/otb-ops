#!/usr/bin/env bash
set -euo pipefail
# Run once per fresh database created by demo/run.sh using the same run ID.
if [[ $# != 3 || ! $1 =~ ^[a-z0-9]{1,24}$ ]]; then
    echo 'Usage: bash run.sh DEMO_RUN_ID INSTALLED_CLI NEW_OUTPUT_DIRECTORY' >&2
    exit 2
fi
cases=$(cd -- "$(dirname -- "$0")" && pwd)
run_id=$1
cli=$(realpath "$2")
mkdir -- "$3"
output=$(cd -- "$3" && pwd)
runtime=${LABULT_RUNTIME:-/tmp/labult-otb-$(id -u)}/A
psql=${PSQL:-psql}
if [[ -z ${PSQL:-} && -x $runtime/binpkg/bin/psql ]]; then
    psql="$runtime/binpkg/bin/psql"
    export LD_LIBRARY_PATH="$runtime/binpkg/lib:$runtime/compat/usr/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
export LC_ALL=C PGCLIENTENCODING=UTF8 PGCONNECT_TIMEOUT=5
unset PGOPTIONS PGHOSTADDR PGSERVICE PGSERVICEFILE
host=${PGHOST:-127.0.0.1}
cn_port=${PGPORT:-26406}
dn1_port=${DN1_PORT:-26407}
dn2_port=${DN2_PORT:-26408}
admin=${PGUSER:-opentenbase}
database="otb_demo_$run_id"
reader="otb_read_$run_id"
record() {
    local name=$1 code=0
    shift
    "$@" >"$output/$name" 2>"$output/$name.stderr" || code=$?
    printf '%s\t%s\t%d\t' "$(date -u +%FT%TZ)" "$name" "$code" >>"$output/commands.tsv"
    printf '%q ' "$@" >>"$output/commands.tsv"
    printf '\n' >>"$output/commands.tsv"
    printf '%d\n' "$code" >"$output/$name.exit"
}
sql() {
    local name=$1 port=$2 file=$3
    record "$name" "$psql" -X -w -h "$host" -p "$port" -U "$admin" -d "$database" \
        -v ON_ERROR_STOP=1 -v reader="$reader" -P pager=off -a -f "$cases/$file"
    [[ $(<"$output/$name.exit") == 0 ]]
}
probe() {
    local name=$1 port=$2 actor=$3 table=$4
    shift 4
    record "$name" "$cli" --psql "$psql" --host "$host" --port "$port" --user "$actor" \
        --database "$database" replica-check --schema audit_values --table "$table" "$@"
}
printf 'utc\toutput\texit\tcommand\n' >"$output/commands.tsv"
sql create.log "$cn_port" create.sql
sql before-dn1.log "$dn1_port" inspect.sql
sql before-dn2.log "$dn2_port" inspect.sql
probe json-before.json "$cn_port" "$admin" json_value
probe array-before.json "$cn_port" "$admin" array_value
sql dn2-change.log "$dn2_port" alter_dn2.sql
sql after-dn1.log "$dn1_port" inspect.sql
sql after-dn2.log "$dn2_port" inspect.sql
sql acl-cn.log "$cn_port" access.sql
sql acl-dn1.log "$dn1_port" access.sql
sql acl-dn2.log "$dn2_port" access.sql
probe json-after.json "$cn_port" "$admin" json_value --show-differences
probe array-after.json "$cn_port" "$admin" array_value --show-differences
probe limited-columns.json "$cn_port" "$reader" json_value
probe dn-as-coordinator.json "$dn1_port" "$admin" json_value
record verdict.log python3 -I "$cases/verify.py" "$output"
cat "$output/verdict.log"
exit "$(<"$output/verdict.log.exit")"
