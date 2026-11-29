import json
from pathlib import Path
import sys


def main(directory):
    passed = True
    for name in ("rls", "schema"):
        record = json.loads((directory / f"{name}.json").read_text())
        nodes = [(n["name"], n["row_count"], n["rows_status"]) for n in record["nodes"]]
        ok = (record["status"] == "incomplete"
              and record["content"]["status"] == "insufficient_evidence"
              and len(nodes) == 2
              and all(count is None and status == "unavailable" for _, count, status in nodes))
        print(f"{'PASS' if ok else 'FAIL'} {name} status={record['status']} "
              f"content={record['content']['status']} nodes={nodes}")
        passed &= ok
    return int(not passed)


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
