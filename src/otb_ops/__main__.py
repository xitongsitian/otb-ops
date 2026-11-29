import argparse
import json
import subprocess

from . import __version__, operations
from .db import Database, DatabaseError
from .replica import replica_check


def positive_integer(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def port_number(value):
    number = positive_integer(value)
    if number > 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return number


def qualified_target(parser):
    parser.add_argument("--schema", required=True)
    parser.add_argument("--table", required=True)


def create_parser():
    parser = argparse.ArgumentParser(prog="otb-ops", description="OpenTenBase operations and replica checks")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--psql", default="psql", help="path to the psql client")
    parser.add_argument("--host", help="server hostname or Unix socket directory")
    parser.add_argument("--port", type=port_number)
    parser.add_argument("--user")
    parser.add_argument("--database", help="database name")
    parser.add_argument("--timeout", type=positive_integer, default=30, help="seconds per subprocess (default 30)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="show connection identity and version")
    commands.add_parser("nodes", help="list the registered OpenTenBase nodes")
    check = commands.add_parser("replica-check", help="compare declaration, placement and replica content")
    qualified_target(check)
    check.add_argument("--max-rows", type=positive_integer, default=10000, help="maximum full rows read per DN")
    check.add_argument("--count-only", action="store_true", help="collect counts without fetching row content")
    check.add_argument("--show-differences", action="store_true", help="include examples of rows that differ")

    create = commands.add_parser("create-database", help="create a database through the connected server")
    create.add_argument("name")
    apply = commands.add_parser("apply-sql", help="apply a reviewed SQL file in one transaction")
    apply.add_argument("--file", required=True)
    grant = commands.add_parser("grant-select", help="grant SELECT on a table to a role")
    qualified_target(grant)
    grant.add_argument("--role", required=True)
    grant.add_argument("--with-schema-usage", action="store_true")

    log = commands.add_parser("logs", help="read the last lines of a local log file")
    log.add_argument("--file", required=True)
    log.add_argument("--lines", type=positive_integer, default=30)
    control = commands.add_parser("cluster", help="start or stop through an existing executable control script")
    control.add_argument("action", choices=("start", "stop"))
    control.add_argument("--control-script", required=True)
    control.add_argument("--profile", required=True, help="first argument expected by the control script")
    return parser


def execute(args):
    db = Database(psql=args.psql, host=args.host, port=args.port, user=args.user,
                  database=args.database, timeout=args.timeout)
    match args.command:
        case "status":
            return operations.status(db), 0
        case "nodes":
            return operations.nodes(db), 0
        case "replica-check":
            return replica_check(db, args.schema, args.table, max_rows=args.max_rows,
                                 count_only=args.count_only, show_differences=args.show_differences)
        case "create-database":
            return operations.create_database(db, args.name), 0
        case "apply-sql":
            return operations.apply_sql(db, args.file), 0
        case "grant-select":
            return operations.grant_select(db, args.schema, args.table, args.role, args.with_schema_usage), 0
        case "logs":
            return operations.logs(args.file, args.lines), 0
        case "cluster":
            return operations.cluster(args.action, args.control_script, args.profile, args.timeout)


def main(argv=None):
    args = create_parser().parse_args(argv)
    try:
        result, exit_code = execute(args)
    except (DatabaseError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        result, exit_code = {"status": "error", "command": args.command, "error": str(error)}, 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
