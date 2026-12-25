"""Keep one unmodified result snapshot per run, separate from browser annotations."""

import json
import sqlite3
from contextlib import closing, contextmanager


@contextmanager
def connect(path, create=False):
    if not create and not path.is_file():
        raise ValueError("History database not found")
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o600, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        with db:
            if create:
                db.execute("""CREATE TABLE IF NOT EXISTS assessments(
                    id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
                    project TEXT NOT NULL, build TEXT NOT NULL, policy TEXT NOT NULL,
                    passed INTEGER, failed INTEGER, unknown INTEGER,
                    snapshot TEXT NOT NULL)""")
                db.execute(
                    "CREATE INDEX IF NOT EXISTS project_policy ON assessments(project,policy,id)"
                )
            yield db


def save(path, result):
    scope, counts = result["scope"], result["counts"]
    with connect(path, create=True) as db:
        key = db.execute(
            """INSERT INTO assessments
            (project,build,policy,passed,failed,unknown,snapshot)
            VALUES(?,?,?,?,?,?,?)""",
            (
                scope["project"],
                scope["build"],
                result["policyId"],
                counts.get("Pass", 0),
                counts.get("Fail", 0),
                counts.get("Untested", 0),
                json.dumps(result, separators=(",", ":")),
            ),
        ).lastrowid
    return key


def load(path, key):
    with connect(path) as db:
        row = db.execute(
            "SELECT snapshot FROM assessments WHERE id=?", (key,)
        ).fetchone()
        if row is None:
            raise ValueError(f"Unknown run {key}")
        result = json.loads(row["snapshot"])
        result["runId"] = key
        result["history"] = [
            dict(item)
            for item in db.execute(
                """
            SELECT id,created,build,passed,failed,unknown FROM assessments
            WHERE project=? AND policy=? AND id<=? ORDER BY id DESC LIMIT 20""",
                (result["scope"]["project"], result["policyId"], key),
            )
        ]
        return result


def listing(path):
    with connect(path) as db:
        for row in db.execute("""SELECT id,created,project,build,passed,failed,unknown
             FROM assessments ORDER BY id DESC"""):
            print(
                f"#{row['id']}  {row['created']} UTC  {row['project']}  {row['build']}  "
                f"pass={row['passed']} fail={row['failed']} unknown={row['unknown']}"
            )
