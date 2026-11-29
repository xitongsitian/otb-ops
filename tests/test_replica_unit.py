import json
import unittest

from otb_ops.db import DatabaseError
from otb_ops.replica import replica_check


class ReplicaDatabase:
    def __init__(self, *, declared=(1, 2), rows=None, node_count=2):
        self.database = "managed database=demo"
        self.nodes = [
            {"name": f"dn{index}", "oid": index, "node_id": -index,
             "host": "127.0.0.1", "port": 26000 + index}
            for index in range(1, node_count + 1)
        ]
        self.relation = {
            "ordinary": True, "locator_type": "R", "pgroup": 17, "group": "default_group",
            "declared_node_oids": list(declared), "group_node_oids": list(declared), "primary_key": ["id"],
        }
        self.rows = rows or {node["oid"]: ['{"id":1,"payload":"测试"}'] for node in self.nodes}
        self.metadata_failures = {}
        self.snapshot_failures = {}
        self.bad_identity = {}
        self.missing_tables = set()
        self.rows_statuses = {}
        self.access = {}
        self.snapshot_access = {}
        self.calls = []
        self.coordinator_error = None

    def query(self, sql, *, host=None, port=None, database=None):
        self.calls.append((sql, host, port, database))
        if host is None:
            if self.coordinator_error:
                raise DatabaseError(self.coordinator_error)
            return json.dumps({
                "identity": {"database": self.database, "name": "cn1", "node_type": "C"},
                "relation": self.relation, "nodes": self.nodes,
            })

        if database != self.database:
            raise AssertionError(f"requested database {database!r}")
        index = port - 26000
        node = self.nodes[index - 1]
        identity = {"database": self.database, "name": node["name"], "node_type": "D",
                    "node_id": node["node_id"], "port": port}
        identity.update(self.bad_identity.get(index, {}))
        access = dict(schema_usage=True, row_security_active=False, can_count=True, can_read_rows=True)
        access.update(self.access.get(index, {}))
        if "FROM total" not in sql:
            if index in self.metadata_failures:
                raise DatabaseError(self.metadata_failures[index])
            local_relation = None
            if index not in self.missing_tables:
                local_relation = {"oid": index + 100, "ordinary": True, "access": access}
            return json.dumps({"identity": identity, "relation": local_relation})

        full_rows = "row_to_json(t.*)" in sql
        if full_rows and index in self.snapshot_failures:
            raise DatabaseError(self.snapshot_failures[index])
        access.update(self.snapshot_access.get(index, {}))
        rows = self.rows[index]
        record = {
            "identity": identity, "relation_oid": index + 100, "row_count": len(rows), "access": access,
            "rows_status": self.rows_statuses.get(index, "complete") if full_rows else "count_only",
        }
        if not (access["schema_usage"] and access["can_count"] and not access["row_security_active"]):
            record["row_count"] = None
        if full_rows and not access["can_read_rows"]:
            record["rows_status"] = "unavailable"
        if record["rows_status"] == "complete":
            record["rows"] = [[row, row] if isinstance(row, str) else row for row in rows]
        return json.dumps(record, ensure_ascii=False)


class ReplicaCheckTests(unittest.TestCase):
    def test_declared_nodes_and_actual_placements_are_independent(self):
        rows = ['{"id":1,"payload":null}', '{"id":2,"payload":""}']
        db = ReplicaDatabase(declared=(1,), node_count=3, rows={1: rows, 2: rows[::-1], 3: []})
        db.relation.update(pgroup=0, group=None, group_node_oids=[])
        result, exit_code = replica_check(db, "public", "sample")
        self.assertEqual(exit_code, 1)
        self.assertEqual(result["declared_nodes"], ["dn1"])
        self.assertEqual(result["placement"]["outside_declared"], ["dn2"])
        self.assertEqual(result["content"]["status"], "match")
        self.assertEqual(result["content"]["compared_nodes"], ["dn1", "dn2"])
        self.assertEqual([node["row_count"] for node in result["nodes"]], [2, 2, 0])

    def test_null_and_empty_string_difference_with_key_and_opt_in(self):
        db = ReplicaDatabase(rows={1: ['{"id":1,"payload":null}'], 2: ['{"id":1,"payload":""}']})
        hidden, exit_code = replica_check(db, "public", "sample")
        self.assertEqual(exit_code, 1)
        self.assertEqual(hidden["content"]["status"], "different")
        self.assertFalse(hidden["content"]["count_mismatch"])
        self.assertNotIn("differences", hidden["content"])
        self.assertNotIn("payload", json.dumps(hidden))

        visible, exit_code = replica_check(db, "public", "sample", show_differences=True)
        self.assertEqual(exit_code, 1)
        samples = visible["content"]["differences"]
        self.assertEqual({json.loads(row["row_json"])["payload"] for row in samples}, {None, ""})
        self.assertTrue(all(sample["primary_key"] == {"id": 1} for sample in samples))

    def test_no_primary_key_compares_duplicate_row_multiplicities(self):
        one, two = '{"text":"one"}', '{"text":"two"}'
        db = ReplicaDatabase(rows={1: [one, two, one], 2: [one, two, two]})
        db.relation["primary_key"] = []
        result, exit_code = replica_check(db, "public", "sample", show_differences=True)
        self.assertEqual(exit_code, 1)
        self.assertEqual(result["content"]["status"], "different")
        samples = result["content"]["differences"]
        self.assertEqual([(row["reference_count"], row["node_count"]) for row in samples], [(2, 1), (1, 2)])
        self.assertFalse(any("primary_key" in row for row in samples))

    def test_composite_rows_distinguish_values_with_identical_json_output(self):
        cases = [
            ('{"id":1,"doc":null}', '(1,)', '(1,null)'),
            ('{"id":1,"items":[7,8]}', '(1,"{7,8}")', '(1,"[0:1]={7,8}")'),
        ]
        for row_json, reference, changed in cases:
            with self.subTest(row_json=row_json):
                db = ReplicaDatabase(rows={1: [[row_json, reference]], 2: [[row_json, changed]]})
                result, exit_code = replica_check(db, "public", "sample", show_differences=True)
                self.assertEqual(exit_code, 1)
                self.assertEqual(result["content"]["status"], "different")
                self.assertFalse(result["content"]["count_mismatch"])
                samples = result["content"]["differences"]
                self.assertEqual({sample["row_json"] for sample in samples}, {row_json})
                self.assertEqual({sample["row_text"] for sample in samples}, {reference, changed})
                self.assertTrue(all(sample["primary_key"] == {"id": 1} for sample in samples))

    def test_absent_table_empty_table_and_failed_connection_have_distinct_evidence(self):
        db = ReplicaDatabase(declared=(1, 2, 3), node_count=3, rows={1: [], 2: [], 3: []})
        db.missing_tables.add(2)
        db.metadata_failures[3] = "connection refused"
        result, exit_code = replica_check(db, "public", "sample")
        self.assertEqual(exit_code, 2)
        self.assertEqual(result["placement"]["missing_declared"], ["dn2"])
        self.assertEqual(result["placement"]["unknown_nodes"], ["dn3"])
        self.assertEqual([node["status"] for node in result["nodes"]], ["ok", "missing_table", "incomplete"])
        self.assertEqual([node["row_count"] for node in result["nodes"]], [0, None, None])

    def test_connection_failure_preserves_other_node_findings(self):
        db = ReplicaDatabase(declared=(1,), node_count=3, rows={1: [], 2: ['{"id":1}'], 3: []})
        db.metadata_failures[3] = "connection refused"
        result, exit_code = replica_check(db, "public", "sample")
        self.assertEqual(exit_code, 2)
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["placement"]["outside_declared"], ["dn2"])
        self.assertEqual(result["content"]["status"], "different")
        self.assertTrue(result["content"]["count_mismatch"])

    def test_equal_counts_need_full_rows(self):
        db = ReplicaDatabase()
        result, exit_code = replica_check(db, "public", "sample", count_only=True)
        self.assertEqual(exit_code, 2)
        self.assertEqual(result["content"]["status"], "insufficient_evidence")
        self.assertFalse(any("row_to_json(t.*)" in sql for sql, _, _, _ in db.calls))

        db.rows_statuses = {1: "row_limit", 2: "byte_limit"}
        result, exit_code = replica_check(db, "public", "sample", max_rows=1)
        self.assertEqual(exit_code, 2)
        self.assertEqual(result["content"]["status"], "insufficient_evidence")
        self.assertEqual([node["rows_status"] for node in result["nodes"]], ["row_limit", "byte_limit"])
        self.assertEqual([node["row_count"] for node in result["nodes"]], [1, 1])

    def test_count_only_can_confirm_unequal_counts(self):
        db = ReplicaDatabase(rows={1: [], 2: ['{"id":1}']})
        result, exit_code = replica_check(db, "public", "sample", count_only=True)
        self.assertEqual(exit_code, 1)
        self.assertEqual(result["content"]["status"], "different")
        self.assertTrue(result["content"]["count_mismatch"])

    def test_count_recovered_after_unreadable_full_rows(self):
        db = ReplicaDatabase(rows={1: ['{"id":1}'], 2: []})
        db.snapshot_failures[1] = "private value in full-row query error"
        result, exit_code = replica_check(db, "public", "sample")
        self.assertEqual(exit_code, 2)
        self.assertEqual(result["content"]["status"], "different")
        self.assertEqual(result["nodes"][0]["rows_status"], "unavailable")
        self.assertEqual(result["nodes"][0]["row_count"], 1)
        self.assertNotIn("private value", json.dumps(result))

    def test_column_limited_role_counts_without_querying_full_rows(self):
        db = ReplicaDatabase(rows={1: ['{"id":1,"payload":"protected"}'], 2: ['{"id":1,"payload":null}']})
        db.access[1] = {"can_read_rows": False}
        result, exit_code = replica_check(db, "public", "sample", show_differences=True)
        self.assertEqual(exit_code, 2)
        self.assertEqual(result["content"]["status"], "insufficient_evidence")
        self.assertEqual(result["content"]["differences"], [])
        node = result["nodes"][0]
        self.assertTrue(node["access"]["can_count"])
        self.assertFalse(node["access"]["can_read_rows"])
        self.assertEqual(node["row_count"], 1)
        self.assertEqual(node["rows_status"], "unavailable")
        limited_calls = [sql for sql, _, port, _ in db.calls if port == 26001]
        self.assertEqual(len(limited_calls), 2)
        self.assertIn("has_column_privilege(t.oid, a.attnum, 'SELECT')", limited_calls[0])
        self.assertIn("SELECT count(*)", limited_calls[1])
        self.assertFalse(any("row_to_json(t.*)" in sql for sql in limited_calls))

    def test_full_row_privileges_are_checked_again_in_snapshot(self):
        db = ReplicaDatabase()
        db.snapshot_access[1] = {"can_read_rows": False}
        result, exit_code = replica_check(db, "public", "sample")
        self.assertEqual(exit_code, 2)
        node = result["nodes"][0]
        self.assertEqual(node["rows_status"], "unavailable")
        self.assertEqual(node["row_count"], 1)
        self.assertFalse(node["access"]["can_read_rows"])
        snapshot_sql = db.calls[2][0]
        self.assertIn("has_column_privilege", snapshot_sql)
        self.assertIn("CASE WHEN can_read_rows AND row_count", snapshot_sql)
        self.assertIn("CASE WHEN a.ordinary AND a.count_allowed", snapshot_sql)

    def test_no_count_is_taken_with_schema_denial_active_rls_or_no_select(self):
        cases = [
            ({"schema_usage": False}, "USAGE"),
            ({"row_security_active": True}, "row-level security"),
            ({"can_count": False, "can_read_rows": False}, "required to count"),
        ]
        for access, diagnostic in cases:
            with self.subTest(access=access):
                db = ReplicaDatabase()
                db.access[1] = access
                result, exit_code = replica_check(db, "public", "sample", count_only=True)
                self.assertEqual(exit_code, 2)
                node = result["nodes"][0]
                self.assertEqual(node["status"], "incomplete")
                self.assertIsNone(node["row_count"])
                self.assertIn(diagnostic, node["error"])
                self.assertEqual(len([call for call in db.calls if call[2] == 26001]), 1)
                self.assertEqual(result["nodes"][1]["row_count"], 1)

    def test_wrong_dn_identity_never_provides_row_evidence(self):
        db = ReplicaDatabase()
        db.bad_identity[1] = {"node_id": -10}
        result, exit_code = replica_check(db, "public", "sample")
        self.assertEqual(exit_code, 2)
        self.assertEqual(result["placement"]["unknown_nodes"], ["dn1"])
        self.assertEqual(result["nodes"][1]["row_count"], 1)
        self.assertEqual(len([call for call in db.calls if call[2] == 26001]), 1)

    def test_unresolved_catalog_oids_are_retained_without_skipping_other_dns(self):
        db = ReplicaDatabase(declared=(1, 5))
        result, exit_code = replica_check(db, "public", "sample")
        self.assertEqual(exit_code, 2)
        self.assertEqual(result["reason"], "incomplete_node_directory")
        self.assertEqual(result["distribution"]["declared_node_oids"], [1, 5])
        self.assertEqual(result["distribution"]["unresolved_node_oids"], [5])
        self.assertEqual(result["placement"]["outside_declared"], ["dn2"])

    def test_missing_or_unsupported_cn_table_skips_dn_checks(self):
        for case, reason in [(None, "table_not_found"), ("S", "not_replicated"), ("view", "unsupported_table")]:
            with self.subTest(case=case):
                db = ReplicaDatabase()
                if case is None:
                    db.relation = None
                elif case == "view":
                    db.relation["ordinary"] = False
                else:
                    db.relation["locator_type"] = case
                result, exit_code = replica_check(db, "public", "sample")
                self.assertEqual(exit_code, 2)
                self.assertEqual(result["reason"], reason)
                self.assertEqual(result["nodes"], [])
                self.assertEqual(len(db.calls), 1)

    def test_coordinator_connection_error_returns_incomplete(self):
        db = ReplicaDatabase()
        db.coordinator_error = "connection refused"
        result, exit_code = replica_check(db, "public", "sample")
        self.assertEqual(exit_code, 2)
        self.assertEqual(result["reason"], "coordinator_query_failed")
        self.assertEqual(result["error"], "connection refused")

    def test_quoted_identifiers_are_used_in_catalog_and_direct_queries(self):
        db = ReplicaDatabase()
        result, exit_code = replica_check(db, 'S."', "odd'\\表")
        self.assertEqual(exit_code, 0)
        self.assertEqual(result["content"]["status"], "match")
        self.assertIn("n.nspname::text = E'S.\"'", db.calls[0][0])
        self.assertIn("c.relname::text = E'odd''\\\\表'", db.calls[0][0])
        self.assertIn('FROM ONLY "S."""."odd\'\\表"', db.calls[2][0])
        self.assertIn("SELECT r.* FROM ONLY", db.calls[2][0])
        self.assertIn("row_to_json(t.*)", db.calls[2][0])
        self.assertIn("(t.*)::text", db.calls[2][0])
        self.assertIn("SET LOCAL row_security = off", db.calls[2][0])

    def test_difference_samples_are_bounded_and_keep_exact_numeric_rows(self):
        value = "12345678901234567890.1234"
        current = [f'{{"key":{value},"id":{index}}}' for index in range(12)]
        db = ReplicaDatabase(rows={1: current, 2: []})
        db.relation["primary_key"] = ["key", "id"]
        result, exit_code = replica_check(db, "public", "sample", show_differences=True)
        self.assertEqual(exit_code, 1)
        samples = result["content"]["differences"]
        self.assertEqual(len(samples), 10)
        self.assertTrue(result["content"]["differences_truncated"])
        self.assertEqual(samples[0]["primary_key"], {"key": value, "id": 0})
        self.assertEqual(samples[0]["row_json"], current[0])


if __name__ == "__main__":
    unittest.main()
