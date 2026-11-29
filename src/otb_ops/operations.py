from collections import deque
import json
from pathlib import Path
import subprocess

from .db import sql_identifier


def status(db):
    result = db.query("""
BEGIN READ ONLY;
SELECT json_build_object('node', current_setting('pgxc_node_name', true),
                         'database', current_database(), 'user', current_user,
                         'host', host(inet_server_addr()), 'port', inet_server_port(),
                         'version', version());
COMMIT;
""")
    return {"status": "ok", **json.loads(result)}


def nodes(db):
    result = db.query("""
BEGIN READ ONLY;
SELECT coalesce(json_agg(json_build_object(
    'name', node_name, 'type', node_type, 'host', node_host, 'port', node_port,
    'forward_port', node_forward_port, 'primary', nodeis_primary,
    'preferred', nodeis_preferred) ORDER BY node_name), '[]'::json)
FROM pg_catalog.pgxc_node;
COMMIT;
""")
    return {"status": "ok", "nodes": json.loads(result)}


def create_database(db, name):
    db.query(f"CREATE DATABASE {sql_identifier(name)};")
    return {"status": "ok", "database_created": name}


def apply_sql(db, filename):
    path = Path(filename).resolve(strict=True)
    if not path.is_file():
        raise ValueError(f"SQL input must be a regular file: {path}")
    output = db.apply(path)
    return {"status": "ok", "file": str(path), "output": output}


def grant_select(db, schema, table, role, with_schema_usage):
    target_schema = sql_identifier(schema)
    target_table = sql_identifier(table)
    target_role = sql_identifier(role)
    statements = ["BEGIN;"]
    if with_schema_usage:
        statements.append(f"GRANT USAGE ON SCHEMA {target_schema} TO {target_role};")
    statements.extend([f"GRANT SELECT ON TABLE {target_schema}.{target_table} TO {target_role};", "COMMIT;"])
    db.query("\n".join(statements))
    return {"status": "ok", "schema": schema, "table": table, "role": role, "schema_usage": with_schema_usage}


def logs(filename, lines):
    path = Path(filename).resolve(strict=True)
    if not path.is_file():
        raise ValueError(f"log input must be a regular file: {path}")
    with path.open(encoding="utf-8", errors="replace") as stream:
        tail = [line.rstrip("\r\n") for line in deque(stream, maxlen=lines)]
    return {"status": "ok", "file": str(path), "lines": tail}


def cluster(action, script, profile, timeout):
    path = Path(script).resolve(strict=True)
    if not path.is_file():
        raise ValueError(f"control script must be a regular executable file: {path}")
    result = subprocess.run(
        [str(path), profile, action], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout, check=False,
    )
    return {
        "status": "ok" if result.returncode == 0 else "error",
        "action": action, "profile": profile, "control_script": str(path),
        "control_exit_code": result.returncode, "stdout": result.stdout, "stderr": result.stderr,
    }, 0 if result.returncode == 0 else 2
