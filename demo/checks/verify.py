"""Independent expectations set before starting the packaged CLI."""

import json
from pathlib import Path
import sys


def main(directory):
    failures = 0
    for name, code, status, content in (
        ("json-before", 0, "ok", "match"),
        ("array-before", 0, "ok", "match"),
        ("json-after", 1, "finding", "different"),
        ("array-after", 1, "finding", "different"),
        ("limited-columns", 2, "incomplete", "insufficient_evidence"),
        ("dn-as-coordinator", 2, "incomplete", "insufficient_evidence"),
    ):
        path = directory / f"{name}.json"
        result = json.loads(path.read_text())
        actual = (
            int((directory / f"{name}.json.exit").read_text()),
            result["status"], result["content"]["status"],
        )
        ok = actual == (code, status, content)
        if name == "limited-columns":
            ok &= len(result["nodes"]) == 2 and all(
                n["row_count"] == 1 and n["rows_status"] == "unavailable"
                for n in result["nodes"]
            )
        if name == "dn-as-coordinator":
            ok &= result.get("reason") == "not_coordinator" and not result["nodes"]
        if name in {"json-after", "array-after"}:
            ok &= len(result["nodes"]) == 2 and all(n["row_count"] == 1 for n in result["nodes"])
            samples = result["content"].get("differences", [])
            ok &= (len(samples) == 2 and len({s.get("row_json") for s in samples}) == 1
                   and len({s.get("row_text") for s in samples}) == 2
                   and {(s["reference_count"], s["node_count"]) for s in samples} == {(1, 0), (0, 1)})
        print(f"{'PASS' if ok else 'FAIL'} {name} expected={(code, status, content)} actual={actual}")
        failures += int(not ok)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
