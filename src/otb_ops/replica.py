import json
from collections import Counter

from .db import DatabaseError, sql_identifier, sql_literal


DIFFERENCE_LIMIT = 10
SNAPSHOT_BYTE_LIMIT = 16 * 1024 * 1024

_IDENTITY = """
    (
        SELECT json_build_object(
            'database', current_database(),
            'name', local.name,
            'node_id', n.node_id,
            'node_type', n.node_type,
            'port', COALESCE(inet_server_port(), current_setting('port')::integer),
            'version', version()
        )
        FROM (SELECT current_setting('pgxc_node_name') AS name) AS local
        LEFT JOIN pg_catalog.pgxc_node AS n ON n.node_name::text = local.name
            AND n.node_port = current_setting('port')::integer
            AND n.node_plane_name::text = current_setting('pgxc_cluster_name')
    )
"""

_ROW_FORMAT = """
SET LOCAL timezone = 'UTC';
SET LOCAL datestyle = 'ISO, YMD';
SET LOCAL intervalstyle = 'iso_8601';
SET LOCAL extra_float_digits = 3;
SET LOCAL bytea_output = 'hex';
SET LOCAL lc_monetary = 'C';
"""


def _query(db, sql, *, row_format=False, **connection):
    settings = _ROW_FORMAT if row_format else ""
    output = db.query(f"""
BEGIN READ ONLY;
SET LOCAL search_path = pg_catalog;
SET LOCAL row_security = off;
{settings}
{sql};
COMMIT;
""", **connection)
    try:
        record = json.loads(output)
    except (ValueError, RecursionError, TypeError) as error:
        raise DatabaseError("psql did not return a JSON record") from error
    if not isinstance(record, dict):
        raise DatabaseError("psql did not return a JSON object")
    return record


def _relation_lookup(schema, table):
    return f"""
        SELECT c.oid, c.relnamespace, (
            c.relkind = 'r' AND c.relpersistence IN ('p', 'u')
            AND NOT c.relispartition
            AND NOT EXISTS (
                SELECT 1 FROM pg_catalog.pg_inherits AS i
                WHERE i.inhrelid = c.oid OR i.inhparent = c.oid
            )
        ) AS ordinary
        FROM pg_catalog.pg_class AS c
        JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
        WHERE n.nspname::text = {sql_literal(schema)}
          AND c.relname::text = {sql_literal(table)}
    """


def _catalog_sql(relation_lookup):
    return f"""
WITH target AS ({relation_lookup})
SELECT json_build_object(
    'identity', {_IDENTITY},
    'relation', (
        SELECT json_build_object(
            'ordinary', t.ordinary,
            'locator_type', x.pclocatortype,
            'pgroup', x.pgroup::bigint,
            'group', g.group_name,
            'declared_node_oids', COALESCE(x.nodeoids::oid[]::bigint[], ARRAY[]::bigint[]),
            'group_node_oids', COALESCE(g.group_members::oid[]::bigint[], ARRAY[]::bigint[]),
            'primary_key', COALESCE((
                SELECT json_agg(a.attname ORDER BY k.position)
                FROM pg_catalog.pg_index AS i
                CROSS JOIN LATERAL unnest(i.indkey::smallint[])
                    WITH ORDINALITY AS k(attnum, position)
                JOIN pg_catalog.pg_attribute AS a ON a.attrelid = i.indrelid
                    AND a.attnum = k.attnum AND NOT a.attisdropped
                WHERE i.indrelid = t.oid AND i.indisprimary AND i.indisvalid
            ), '[]'::json)
        )
        FROM target AS t
        LEFT JOIN pg_catalog.pgxc_class AS x ON x.pcrelid = t.oid
        LEFT JOIN pg_catalog.pgxc_group AS g ON g.oid = x.pgroup
    ),
    'nodes', COALESCE((
        SELECT json_agg(json_build_object(
            'oid', n.oid::bigint, 'name', n.node_name, 'node_id', n.node_id,
            'host', n.node_host, 'port', n.node_port
        ) ORDER BY n.node_name::text COLLATE "C", n.oid)
        FROM pg_catalog.pgxc_node AS n
        WHERE n.node_type = 'D'
    ), '[]'::json)
)
"""


def _relation_access_sql(relation_lookup):
    return f"""
SELECT t.oid::bigint AS oid, t.ordinary, p.can_read_rows, row_to_json(p.*) AS evidence,
       (p.schema_usage AND NOT p.row_security_active AND p.can_count) AS count_allowed
FROM ({relation_lookup}) AS t
CROSS JOIN LATERAL (SELECT has_table_privilege(t.oid, 'SELECT') AS allowed) AS table_access
CROSS JOIN LATERAL (
    SELECT bool_or(has_column_privilege(t.oid, a.attnum, 'SELECT')) AS any_allowed,
           bool_and(has_column_privilege(t.oid, a.attnum, 'SELECT')) AS all_allowed
    FROM pg_catalog.pg_attribute AS a
    WHERE a.attrelid = t.oid AND a.attnum > 0 AND NOT a.attisdropped
) AS column_access
CROSS JOIN LATERAL (
    SELECT has_schema_privilege(t.relnamespace, 'USAGE') AS schema_usage,
           row_security_active(t.oid) AS row_security_active,
           table_access.allowed OR COALESCE(column_access.any_allowed, false) AS can_count,
           table_access.allowed OR COALESCE(column_access.all_allowed, false) AS can_read_rows
) AS p
"""


def _dn_metadata_sql(access_sql):
    return f"""
WITH relation_access AS ({access_sql})
SELECT json_build_object(
    'identity', {_IDENTITY},
    'relation', (
        SELECT json_build_object('oid', a.oid, 'ordinary', a.ordinary, 'access', a.evidence)
        FROM relation_access AS a
    )
)
"""


def _snapshot_sql(qualified, access_sql, max_rows, count_only):
    # The count and every serialized row share the local statement snapshot.
    # A LIMIT of zero avoids a second scan for tables above the row cap.
    identity = f"""
    'identity', {_IDENTITY},
    'relation_oid', total.oid,
    'row_count', total.row_count,
    'access', total.evidence
"""
    # Check ACLs in the read statement as well, in case they changed after metadata collection.
    totals = f"""
WITH relation_access AS ({access_sql}), total AS (
    SELECT a.*, CASE WHEN a.ordinary AND a.count_allowed
                     THEN (SELECT count(*) FROM ONLY {qualified}) END AS row_count
    FROM relation_access AS a
)
"""
    if count_only:
        return f"""
{totals}
SELECT json_build_object({identity}, 'rows_status', 'count_only') FROM total
"""
    # A top-level r.* expands to individual column references for the executor's ACL check.
    return f"""
{totals}, sample AS (
    SELECT row_to_json(t.*)::text AS row_json, (t.*)::text AS row_text
    FROM (SELECT r.* FROM ONLY {qualified} AS r) AS t
    LIMIT (SELECT CASE WHEN can_read_rows AND row_count <= {max_rows}
                       THEN row_count ELSE 0 END FROM total)
), sample_size AS (
    SELECT COALESCE(sum(
        octet_length(convert_to(row_json, 'UTF8'))::bigint +
        octet_length(convert_to(row_text, 'UTF8'))
    ), 0) AS bytes FROM sample
)
SELECT json_build_object(
    {identity},
    'rows_status', CASE WHEN NOT total.can_read_rows THEN 'unavailable'
                        WHEN total.row_count > {max_rows} THEN 'row_limit'
                        WHEN sample_size.bytes > {SNAPSHOT_BYTE_LIMIT} THEN 'byte_limit'
                        ELSE 'complete' END,
    'rows', CASE WHEN total.can_read_rows AND total.row_count <= {max_rows}
                     AND sample_size.bytes <= {SNAPSHOT_BYTE_LIMIT}
                 THEN COALESCE((SELECT json_agg(json_build_array(row_json, row_text)) FROM sample),
                               '[]'::json) END
)
FROM total CROSS JOIN sample_size
"""


def _same_dn(identity, node, database):
    return bool(identity) and all((
        identity.get("name") == node["name"],
        identity.get("node_type") == "D",
        identity.get("node_id") == node["node_id"],
        identity.get("port") == node["port"],
        identity.get("database") == database,
    ))


def _count_access_error(access):
    if not access["schema_usage"]:
        return "USAGE on the local schema is required"
    if access["row_security_active"]:
        return "row-level security applies to the current role"
    if not access["can_count"]:
        return "SELECT on the local table or a column is required to count rows"
    return None


def _probe_dn(db, node, database, metadata_sql, snapshot_sql, count_sql, max_rows):
    if not node["host"] or not 1 <= node["port"] <= 65535:
        node["error"] = "invalid endpoint in the coordinator node directory"
        return None
    connection = {"host": node["host"], "port": node["port"], "database": database}
    try:
        metadata = _query(db, metadata_sql, **connection)
    except DatabaseError as error:
        node["error"] = str(error)
        return None

    node["identity"] = metadata.get("identity")
    if not _same_dn(node["identity"], node, database):
        node["error"] = "connected node identity does not match the coordinator directory"
        return None
    relation = metadata.get("relation")
    if relation is None:
        node["status"] = "missing_table"
        return None
    if not relation.get("ordinary"):
        node["error"] = "local relation is outside the supported table types"
        return None

    access = relation["access"]
    node["access"] = access
    if error := _count_access_error(access):
        node["error"] = error
        return None

    full_rows_requested = snapshot_sql != count_sql
    full_rows_allowed = full_rows_requested and access["can_read_rows"]
    query_sql = snapshot_sql if full_rows_allowed else count_sql
    try:
        snapshot = _query(db, query_sql, row_format=full_rows_allowed, **connection)
    except DatabaseError as error:
        if not full_rows_allowed:
            node["error"] = str(error)
            return None
        # A partial failure can leave the count available in a new read-only statement.
        try:
            snapshot = _query(db, count_sql, **connection)
        except DatabaseError as count_error:
            node["error"] = str(count_error)
            return None
        snapshot["rows_status"] = "unavailable"
        node["error"] = "full-row query failed; recovered the row count"

    node["identity"] = snapshot.get("identity")
    if not _same_dn(node["identity"], node, database):
        node["error"] = "connected node identity changed during the check"
        return None
    if snapshot.get("relation_oid") != relation.get("oid"):
        node["error"] = "local relation identity changed during the check"
        return None
    access = snapshot["access"]
    node["access"] = access
    if error := _count_access_error(access):
        node["error"] = error
        return None
    if full_rows_requested and not (full_rows_allowed and access["can_read_rows"]):
        snapshot["rows_status"] = "unavailable"
        node["error"] = "SELECT on every column is required to compare full rows"
    row_count = snapshot.get("row_count")
    if type(row_count) is not int or row_count < 0:
        node["error"] = "snapshot does not contain a valid row count"
        return None
    node.update(status="ok", row_count=row_count)
    rows_status = snapshot.get("rows_status")
    if rows_status in {"count_only", "row_limit", "byte_limit", "unavailable"}:
        node["rows_status"] = rows_status
        return None
    rows = snapshot.get("rows")
    if (rows_status != "complete" or not isinstance(rows, list)
            or len(rows) != row_count or row_count > max_rows
            or any(not isinstance(row, list) or len(row) != 2
                   or not all(isinstance(value, str) for value in row) for row in rows)):
        node["error"] = "snapshot does not contain a complete row set"
        return None
    node["rows_status"] = "complete"
    # The composite output preserves array bounds and SQL NULLs alongside JSON values.
    return Counter(tuple(row) for row in rows)


def _key_integer(value):
    # PostgreSQL numeric values can exceed Python's integer string conversion limit.
    return int(value) if len(value) <= 19 else value


def _record_differences(content, reference_node, reference, node, rows):
    samples = content["differences"]
    for row in sorted(reference.keys() | rows.keys()):
        if reference[row] == rows[row]:
            continue
        if len(samples) == DIFFERENCE_LIMIT:
            content["differences_truncated"] = True
            break
        row_json, row_text = row
        sample = {
            "reference_node": reference_node, "node": node, "row_json": row_json, "row_text": row_text,
            "reference_count": reference[row], "node_count": rows[row],
        }
        if content["primary_key"]:
            try:
                fields = json.loads(row_json, parse_float=str, parse_int=_key_integer)
                sample["primary_key"] = {key: fields[key] for key in content["primary_key"]}
            except (ValueError, RecursionError, KeyError, TypeError):
                # A schema change can leave a row without the coordinator's key columns.
                pass
        samples.append(sample)


def replica_check(db, schema, table, *, max_rows=10000, count_only=False, show_differences=False) -> tuple[dict, int]:
    """Compare a replicated table's catalog declaration and local DN snapshots."""
    if type(max_rows) is not int or not 1 <= max_rows <= (1 << 63) - 1:
        raise ValueError("max_rows must be a positive signed 64-bit integer")
    qualified = f"{sql_identifier(schema)}.{sql_identifier(table)}"
    relation_lookup = _relation_lookup(schema, table)
    placement = {
        "status": "incomplete", "outside_declared": [], "missing_declared": [], "unknown_nodes": [],
    }
    content = {
        "status": "insufficient_evidence", "primary_key": [], "compared_nodes": [],
        "count_mismatch": False, "different_nodes": [], "insufficient_nodes": [],
        "max_rows": max_rows, "max_snapshot_bytes": SNAPSHOT_BYTE_LIMIT,
    }
    if show_differences:
        content.update(differences=[], differences_truncated=False)
    result = {
        "status": "incomplete", "database": None, "schema": schema, "table": table,
        "coordinator": None, "distribution": None, "declared_nodes": [], "nodes": [],
        "placement": placement, "content": content,
    }
    try:
        catalog = _query(db, _catalog_sql(relation_lookup))
    except DatabaseError as error:
        result.update(reason="coordinator_query_failed", error=str(error))
        return result, 2

    coordinator = catalog["identity"]
    result.update(coordinator=coordinator, database=coordinator["database"])
    if coordinator["node_type"] != "C":
        result["reason"] = "not_coordinator"
        return result, 2
    relation = catalog["relation"]
    if relation is None:
        result["reason"] = "table_not_found"
        return result, 2
    distribution = {key: value for key, value in relation.items() if key not in {"ordinary", "primary_key"}}
    result["distribution"] = distribution
    content["primary_key"] = relation["primary_key"]
    if not relation["ordinary"]:
        result["reason"] = "unsupported_table"
        return result, 2
    if relation["locator_type"] != "R":
        result["reason"] = "not_replicated"
        return result, 2

    registered = catalog["nodes"]
    node_names = {node["oid"]: node["name"] for node in registered}
    declared_oids = set(distribution["declared_node_oids"])
    group_oids = set(distribution["group_node_oids"])
    distribution["group_nodes"] = sorted(node_names[oid] for oid in group_oids & node_names.keys())
    distribution["unresolved_node_oids"] = sorted((declared_oids | group_oids) - node_names.keys())
    result["declared_nodes"] = sorted(node_names[oid] for oid in declared_oids & node_names.keys())
    directory_incomplete = (not declared_oids or bool(distribution["unresolved_node_oids"])
                            or bool(distribution["pgroup"] and not group_oids))
    if directory_incomplete:
        result["reason"] = "incomplete_node_directory"

    access_sql = _relation_access_sql(relation_lookup)
    metadata_sql = _dn_metadata_sql(access_sql)
    count_sql = _snapshot_sql(qualified, access_sql, max_rows, True)
    snapshot_sql = count_sql if count_only else _snapshot_sql(qualified, access_sql, max_rows, False)
    counts = set()
    reference = None
    reference_node = None
    content_query_failed = False
    for registered_node in registered:
        node = dict(registered_node, declared=registered_node["oid"] in declared_oids,
                    status="incomplete", row_count=None, rows_status="unavailable")
        result["nodes"].append(node)
        rows = _probe_dn(db, node, coordinator["database"], metadata_sql, snapshot_sql, count_sql, max_rows)
        name = node["name"]
        if node["status"] == "incomplete":
            placement["unknown_nodes"].append(name)
        if node["declared"] and node["status"] == "missing_table":
            placement["missing_declared"].append(name)
        if not node["declared"] and node["row_count"]:
            placement["outside_declared"].append(name)
        if not (node["declared"] or node["row_count"]):
            continue

        if node["row_count"] is not None:
            counts.add(node["row_count"])
        if rows is None:
            content["insufficient_nodes"].append(name)
            content_query_failed |= node["rows_status"] == "unavailable"
            continue
        content["compared_nodes"].append(name)
        if reference is None:
            reference, reference_node = rows, name
        elif rows != reference:
            content["different_nodes"].append(name)
            if show_differences:
                _record_differences(content, reference_node, reference, name, rows)

    content["reference_node"] = reference_node
    placement_finding = bool(placement["outside_declared"] or placement["missing_declared"])
    placement_incomplete = directory_incomplete or bool(placement["unknown_nodes"])
    if placement_incomplete:
        placement["status"] = "incomplete"
    else:
        placement["status"] = "finding" if placement_finding else "ok"

    content["count_mismatch"] = len(counts) > 1
    content_finding = content["count_mismatch"] or bool(content["different_nodes"])
    if content_finding:
        content["status"] = "different"
    elif (not placement_incomplete and not content["insufficient_nodes"]
          and len(content["compared_nodes"]) >= 2):
        content["status"] = "match"

    if placement_incomplete or content_query_failed or content["status"] == "insufficient_evidence":
        return result, 2
    if placement_finding or content_finding:
        result["status"] = "finding"
        return result, 1
    result["status"] = "ok"
    return result, 0
