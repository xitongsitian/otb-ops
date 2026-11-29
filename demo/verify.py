from collections import Counter
import json
from pathlib import Path
import sys


class Evidence:
    def __init__(self, directory, run_id):
        self.directory = directory
        self.database = f"otb_demo_{run_id}"
        self.reader = f"otb_read_{run_id}"
        settings = self.text("environment.tsv").splitlines()
        self.settings = dict(line.split("\t", 1) for line in settings)
        self.nodes = {
            "gtm0001": int(self.settings["gtm_port"]),
            "cn0001": int(self.settings["cn_port"]),
            "dn0001": int(self.settings["dn1_port"]),
            "dn0002": int(self.settings["dn2_port"]),
        }

    def text(self, filename):
        return (self.directory / filename).read_text(encoding="utf-8")

    def result(self, name):
        return json.loads(self.text(f"{name}.json"))

    def replica(self, name, table, status, placement, content, *, database_confirmed=True):
        result = self.result(name)
        assert result["database"] == (self.database if database_confirmed else None), name
        assert result["schema"] == self.database, name
        assert result["table"] == table, name
        assert result["status"] == status, name
        assert result["placement"]["status"] == placement, name
        assert result["content"]["status"] == content, name
        return result

    def check_rows(self, result, count, rows_status):
        nodes = {node["name"]: node for node in result["nodes"]}
        assert set(nodes) == {"dn0001", "dn0002"}, result["table"]
        for name, node in nodes.items():
            assert node["port"] == self.nodes[name], name
            assert node["declared"] == (name in result["declared_nodes"]), name
            assert node["status"] == "ok", name
            assert node["row_count"] == count, name
            assert node["rows_status"] == rows_status, name


def verify_snapshots(evidence):
    explicit = [
        {"id": 1, "payload": "single-row VALUES"},
        {"id": 2, "payload": "CN INSERT SELECT 2"},
        {"id": 3, "payload": "CN INSERT SELECT 3"},
    ]
    original_group = [{"id": 1, "payload": None}, {"id": 2, "payload": "unchanged"}]
    changed_group = [{"id": 1, "payload": ""}, {"id": 2, "payload": "unchanged"}]
    original_duplicates = Counter(once=1, twice=2)
    changed_duplicates = Counter(once=2, twice=1)
    for i in (1, 2):
        name = f"dn000{i}"
        empty = evidence.result(f"dn{i}-before-load")
        before = evidence.result(f"dn{i}-before-injection")
        after = evidence.result(f"dn{i}-after-injection")
        for snapshot in (empty, before, after):
            assert snapshot["node"] == name, snapshot
            assert snapshot["database"] == evidence.database, snapshot
            assert snapshot["port"] == evidence.nodes[name], snapshot
            assert snapshot["empty_replica"] == [], snapshot
        for table in ("explicit_dn", "group_replica", "duplicate_replica"):
            assert empty[table] == [], table
        assert before["explicit_dn"] == after["explicit_dn"] == explicit, name
        assert before["group_replica"] == original_group, name
        assert after["group_replica"] == (original_group if i == 1 else changed_group), name
        assert Counter(row["payload"] for row in before["duplicate_replica"]) == original_duplicates, name
        after_duplicates = Counter(row["payload"] for row in after["duplicate_replica"])
        assert after_duplicates == (original_duplicates if i == 1 else changed_duplicates), name
    print("Direct DN snapshots confirm the CN load and the two DN2-only changes.")


def verify_placement(evidence):
    explicit = evidence.replica("explicit-dn", "explicit_dn", "finding", "finding", "match")
    assert explicit["declared_nodes"] == ["dn0001"], explicit
    assert explicit["placement"]["outside_declared"] == ["dn0002"], explicit
    assert explicit["placement"]["missing_declared"] == [], explicit
    assert explicit["placement"]["unknown_nodes"] == [], explicit
    evidence.check_rows(explicit, 3, "complete")
    print("Single-DN declaration reports rows on DN2 and matching content across both DNs.")


def verify_content(evidence):
    for name, table, count, primary_key in (
        ("group-match", "group_replica", 2, ["id"]),
        ("empty-match", "empty_replica", 0, ["id"]),
        ("duplicate-match", "duplicate_replica", 3, []),
    ):
        match = evidence.replica(name, table, "ok", "ok", "match")
        assert set(match["declared_nodes"]) == {"dn0001", "dn0002"}, name
        assert set(match["content"]["compared_nodes"]) == {"dn0001", "dn0002"}, name
        assert match["content"]["primary_key"] == primary_key, name
        evidence.check_rows(match, count, "complete")

    changed = evidence.replica("group-different", "group_replica", "finding", "ok", "different")
    evidence.check_rows(changed, 2, "complete")
    assert changed["content"]["primary_key"] == ["id"], changed
    assert changed["content"]["count_mismatch"] is False, changed
    differences = changed["content"]["differences"]
    assert len(differences) == 2, differences
    assert all(sample["primary_key"] == {"id": 1} for sample in differences), differences
    assert {json.loads(sample["row_json"])["payload"] for sample in differences} == {None, ""}, differences
    default = evidence.replica("group-different-default", "group_replica", "finding", "ok", "different")
    assert "differences" not in default["content"], default
    assert "payload" not in evidence.text("group-different-default.json"), default

    duplicate = evidence.replica("duplicate-different", "duplicate_replica", "finding", "ok", "different")
    evidence.check_rows(duplicate, 3, "complete")
    assert duplicate["content"]["primary_key"] == [], duplicate
    assert duplicate["content"]["count_mismatch"] is False, duplicate
    differences = duplicate["content"]["differences"]
    assert len(differences) == 2, differences
    assert all("primary_key" not in sample for sample in differences), differences
    multiplicities = {json.loads(sample["row_json"])["payload"]: (
        sample["reference_count"], sample["node_count"]
    ) for sample in differences}
    assert multiplicities == {"once": (1, 2), "twice": (2, 1)}, multiplicities
    print("Complete content checks cover matching and empty tables, NULL versus empty text, and duplicate multiplicity.")


def verify_incomplete(evidence):
    for name, rows_status in (("count-only", "count_only"), ("budget", "row_limit")):
        result = evidence.replica(name, "group_replica", "incomplete", "ok", "insufficient_evidence")
        evidence.check_rows(result, 2, rows_status)
        assert "differences" not in result["content"], result
    for name, table, reason, database_confirmed in (
        ("not-replicated", "sharded_data", "not_replicated", True),
        ("connection-failed", "group_replica", "coordinator_query_failed", False),
    ):
        result = evidence.replica(name, table, "incomplete", "incomplete", "insufficient_evidence",
                                  database_confirmed=database_confirmed)
        assert result["reason"] == reason, result
        assert result["nodes"] == [], result
    print("Count-only, row budget, non-replicated tables, and connection failure report incomplete evidence.")


def verify_rollback(evidence):
    failed = evidence.result("rollback-apply")
    assert failed["status"] == "error", failed
    assert failed["command"] == "apply-sql", failed
    assert "division by zero" in failed["error"], failed
    for name in ("cn0001", "dn0001", "dn0002"):
        relation = evidence.result(f"rollback-{name}")
        assert relation == {"node": name, "port": evidence.nodes[name], "exists": False}, relation
    print("The failed SQL file rolled back its CREATE TABLE on the CN and both DNs.")


def verify_operations(evidence):
    status = evidence.result("status")
    assert status["status"] == "ok", status
    assert status["node"] == "cn0001", status
    assert status["database"] == evidence.settings["admin_database"], status
    assert status["port"] == evidence.nodes["cn0001"], status
    assert "OpenTenBase" in status["version"], status
    nodes = evidence.result("nodes")
    assert nodes["status"] == "ok", nodes
    assert {node["name"]: node["port"] for node in nodes["nodes"]} == evidence.nodes, nodes

    assert evidence.result("create-database")["database_created"] == evidence.database
    assert evidence.result("setup")["status"] == "ok"
    assert evidence.result("load")["status"] == "ok"
    assert "permission denied for schema" in evidence.text("reader-before.log.stderr")
    grant = evidence.result("grant-select")
    assert grant["status"] == "ok" and grant["role"] == evidence.reader and grant["schema_usage"] is True, grant
    access = evidence.result("reader-after")
    assert access == {
        "role": evidence.reader, "schema_usage": True, "select": True, "insert": False, "rows": 3,
    }, access

    tail = evidence.result("log-tail")
    assert tail["status"] == "ok", tail
    assert tail["lines"] == ["demo log entry 2", "demo log entry 3"], tail
    if (evidence.directory / "server-log-tail.json").exists():
        server_tail = evidence.result("server-log-tail")
        assert server_tail["status"] == "ok" and len(server_tail["lines"]) == 2, server_tail
    print("Status, node discovery, database creation, SQL, reader permissions, and log tail passed.")


if __name__ == "__main__":
    evidence = Evidence(Path(sys.argv[1]), sys.argv[2])
    verify_operations(evidence)
    verify_rollback(evidence)
    verify_snapshots(evidence)
    verify_placement(evidence)
    verify_content(evidence)
    verify_incomplete(evidence)
