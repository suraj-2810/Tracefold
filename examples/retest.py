"""Build 106: exercise a local SQLite grant table and compare against build 105."""

import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from shutil import copyfile

from examples.demo import DEST
from tracefold import BASE, RUN, evaluate, export

# The grant implementation never reads expected decisions from policy.csv.
# Rows grant access only within one tenant. The absence of a grant denies access.
GRANTS = [
    ("admin", "own", "view"),
    ("admin", "own", "edit"),
    ("admin", "own", "export"),
    ("admin", "team", "view"),
    ("admin", "team", "edit"),
    ("admin", "team", "export"),
    ("accountant", "own", "view"),
    ("accountant", "own", "edit"),
    ("accountant", "own", "export"),
    ("accountant", "team", "view"),
    ("accountant", "team", "export"),
    ("auditor", "own", "view"),
    ("auditor", "team", "view"),
    ("member", "own", "view"),
    ("member", "own", "edit"),
]


def decisions(source, grants):
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(
            "CREATE TABLE grants(role TEXT, relation TEXT, action TEXT, PRIMARY KEY(role,relation,action))"
        )
        db.executemany("INSERT INTO grants VALUES (?, ?, ?)", grants)
        with (source / "policy.csv").open(newline="", encoding="utf8") as file:
            for index, case in enumerate(csv.DictReader(file), 1):
                found = db.execute(
                    "SELECT 1 FROM grants WHERE role=:role AND relation=:relation AND action=:action",
                    case,
                ).fetchone()
                yield [case[key] for key in RUN[:5]] + [
                    "allow" if found else "deny",
                    f"EV-106-{index:03}",
                ]


def run(output: Path, grants=GRANTS):
    previous = output / "105"
    export(evaluate(DEST), previous)
    folder = output / "106" / "input"
    folder.mkdir(parents=True, exist_ok=True)
    copyfile(DEST / "policy.csv", folder / "policy.csv")
    scope = json.loads((DEST / "scope.json").read_text(encoding="utf8"))
    scope.update(build="105 → 106", assessed_on="2026-12-25")
    (folder / "scope.json").write_text(json.dumps(scope, indent=2), encoding="utf8")
    with (folder / "current.csv").open("w", newline="", encoding="utf8") as out:
        writer = csv.writer(out)
        writer.writerow(RUN)
        writer.writerows(decisions(DEST, grants))
    result = evaluate(folder, against=previous / "results.json")
    export(result, output / "106")
    return result


if __name__ == "__main__":
    target = BASE / "build"
    results = run(target)
    print(results["counts"])
    print(target / "106" / "review.html")
    raise SystemExit(int(results["counts"].get("Pass", 0) != len(results["cases"])))
