import os
import subprocess


class DatabaseError(RuntimeError):
    """A psql command failed or did not complete."""


def sql_identifier(value):
    if not value or "\0" in value or len(value.encode("utf-8")) > 63:
        raise ValueError("SQL identifier must be 1–63 UTF-8 bytes without NUL")
    return '"' + value.replace('"', '""') + '"'


def sql_literal(value):
    if "\0" in value:
        raise ValueError("SQL literal cannot contain NUL")
    return "E'" + value.replace("\\", "\\\\").replace("'", "''") + "'"


def database_option(name):
    # psql accepts a connection string in --dbname. Encode exactly one field.
    return "dbname='" + name.replace("\\", "\\\\").replace("'", "\\'") + "'"


class Database:
    def __init__(self, *, psql="psql", host=None, port=None, user=None, database=None, timeout=30):
        self.psql = psql
        self.host = host
        self.port = port
        self.user = user
        self.database = database
        self.timeout = timeout

    def _run(self, args, *, sql=None, host=None, port=None, database=None):
        host = self.host if host is None else host
        port = self.port if port is None else port
        database = self.database if database is None else database
        command = [self.psql, "-X", "-w", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-P", "pager=off"]
        if host is not None:
            command.extend(("--host", host))
        if port is not None:
            command.extend(("--port", str(port)))
        if self.user is not None:
            command.extend(("--username", self.user))
        if database is not None:
            command.extend(("--dbname", database_option(database)))
        env = dict(os.environ, PGCLIENTENCODING="UTF8")
        env.setdefault("PGCONNECT_TIMEOUT", "5")
        if host is not None:
            env.pop("PGHOSTADDR", None)
        try:
            result = subprocess.run(
                [*command, *args], input=sql, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=self.timeout, env=env, encoding="utf-8", check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise DatabaseError(f"psql did not finish within {self.timeout} seconds") from error
        except (OSError, UnicodeError) as error:
            raise DatabaseError(f"could not run psql: {error}") from error
        if result.returncode:
            diagnostic = result.stderr.strip() or result.stdout.strip() or "no diagnostic"
            raise DatabaseError(f"psql exited {result.returncode}: {diagnostic[:1600]}")
        return result.stdout.rstrip("\n")

    def query(self, sql, *, host=None, port=None, database=None):
        return self._run(["--file", "-"], sql=sql, host=host, port=port, database=database)

    def apply(self, path):
        return self._run(["--single-transaction", "--file", str(path)])
