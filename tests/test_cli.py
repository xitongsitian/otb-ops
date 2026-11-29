import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from otb_ops.__main__ import main
from otb_ops.db import Database, DatabaseError, sql_identifier, sql_literal


class ConnectionTests(unittest.TestCase):
    def test_quotes_sql_values_without_changing_them(self):
        self.assertEqual(sql_identifier('split" name'), '"split"" name"')
        self.assertEqual(sql_literal("a\\b'c"), "E'a\\\\b''c'")
        with self.assertRaises(ValueError):
            sql_identifier("名" * 22)

    def test_dn_override_cannot_inherit_lateral_hostaddr_or_conninfo(self):
        database = Database(host="cn.example", port=1234, user="operator", database="postgres")
        query = "BEGIN READ ONLY; SELECT 1; COMMIT;"
        with patch.dict(os.environ, {"PGHOSTADDR": "10.0.0.1"}), patch("otb_ops.db.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, '1\n', '')
            self.assertEqual(database.query(query, host="dn.example", port=4321, database="db=x"), "1")
        command = run.call_args.args[0]
        self.assertIn("dn.example", command)
        self.assertIn("4321", command)
        self.assertIn("dbname='db=x'", command)
        self.assertEqual(run.call_args.kwargs["input"], query)
        self.assertEqual(run.call_args.kwargs["env"]["PGCLIENTENCODING"], "UTF8")
        self.assertNotIn("PGHOSTADDR", run.call_args.kwargs["env"])

    def test_psql_nonzero_is_a_database_error(self):
        with patch("otb_ops.db.subprocess.run", return_value=subprocess.CompletedProcess([], 3, '', 'failure')):
            with self.assertRaisesRegex(DatabaseError, "psql exited 3: failure"):
                Database().query("SELECT 1;")


class LocalCommandsTests(unittest.TestCase):
    def call(self, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = main(args)
        return code, json.loads(stream.getvalue())

    def test_logs_reads_only_requested_tail(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "server log")
            path.write_bytes(b"first\nsecond\r\nlast")
            code, result = self.call("logs", "--file", str(path), "--lines", "2")
        self.assertEqual(code, 0)
        self.assertEqual(result["lines"], ["second", "last"])

    def test_control_propagates_underlying_failure_as_json(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory, "control script")
            script.write_text("#!/bin/sh\nprintf '%s %s\\n' \"$1\" \"$2\"\nexit 7\n")
            script.chmod(0o700)
            code, result = self.call("cluster", "stop", "--profile", "lab", "--control-script", str(script))
        self.assertEqual(code, 2)
        self.assertEqual(result["control_exit_code"], 7)
        self.assertEqual(result["stdout"], "lab stop\n")
