#!/usr/bin/env bash
set -euo pipefail
# Both fixtures are empty. This negative control requests only CLI status.
if [[ $# != 3 || ! $1 =~ ^[a-z0-9]{1,24}$ ]]; then
    echo 'Usage: bash check-access.sh DEMO_RUN_ID INSTALLED_CLI NEW_OUTPUT_DIRECTORY' >&2
    exit 2
fi
cases=$(cd -- "$(dirname -- "$0")" && pwd)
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
database="otb_demo_$1"
reader="otb_read_$1"
record() {
    local name=$1 expected=$2 actual=0
    shift 2
    "$@" >"$output/$name" 2>"$output/$name.stderr" || actual=$?
    printf '%s\t%s\t%d\t%d\t' "$(date -u +%FT%TZ)" "$name" "$expected" "$actual" >>"$output/commands.tsv"
    printf '%q ' "$@" >>"$output/commands.tsv"
    printf '\n' >>"$output/commands.tsv"
    [[ $actual == "$expected" ]]
}
printf 'utc\toutput\texpected_exit\tactual_exit\tcommand\n' >"$output/commands.tsv"
sql=( "$psql" -X -w -h "$host" -U "$admin" -d "$database" -v ON_ERROR_STOP=1 -v reader="$reader" -P pager=off -a )
record create.log 0 "${sql[@]}" -p "$cn_port" -f "$cases/access_boundaries.sql"
for port in "$cn_port" "$dn1_port" "$dn2_port"; do
    record acl-"$port".log 0 "${sql[@]}" -p "$port" -f "$cases/check_boundaries.sql"
done
check=( "$cli" --psql "$psql" --host "$host" --port "$cn_port" --user "$reader" --database "$database" replica-check )
failed=0
record rls.json 2 "${check[@]}" --schema audit_values --table rls_empty || failed=1
record schema.json 2 "${check[@]}" --schema audit_no_usage --table empty_table || failed=1
record verdict.log 0 python3 -I "$cases/verify_access.py" "$output" || failed=1
cat "$output/verdict.log"
exit "$failed"
