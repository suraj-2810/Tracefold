"""Generate two sets of local WSGI observations and evaluate each build."""

import csv
import json
from itertools import product
from pathlib import Path
from shutil import copyfile
from wsgiref.util import setup_testing_defaults
from wsgiref.validate import validator

import history
from tracefold import BASE, KEY, POLICY, evaluate, export

from .app import library

ROOT = Path(__file__).parent
ROLES = {"editor": "lou", "reader": "sol", "guest": "kim"}
DOCS = {"team": "a", "external": "b"}


def request(app, role, action, relation, attrs):
    env = {}
    setup_testing_defaults(env)
    env.update(
        PATH_INFO=f"/docs/{DOCS[relation]}/{action}",
        REMOTE_USER=ROLES[role],
        QUERY_STRING="",
    )
    env.update({"lab.device": attrs["device"], "lab.session": attrs["session"]})
    statuses = []
    body = app(env, lambda status, headers: statuses.append(status))
    try:
        value = json.loads(b"".join(body))
    finally:
        body.close()
    if statuses == ["403 Forbidden"] and value == {}:
        return "deny"
    field = "title" if action == "view" else "body"
    if statuses == ["200 OK"] and isinstance(value, dict) and value.get(field):
        return "allow"
    return "error"


def capture(folder, build):
    folder.mkdir(parents=True, exist_ok=True)
    scope = {
        "project": "Cedar Archive",
        "assessor": "Local WSGI lab",
        "authorization": "LAB-CA",
        "assessed_on": "2026-12-25",
        "build": f"Release {build}",
        "assets": ["archive"],
        "demo": True,
    }
    (folder / "scope.json").write_text(json.dumps(scope, indent=2), encoding="utf8")
    config = folder / "attributes.json"
    copyfile(ROOT / "attributes.json", config)
    contexts = json.loads(config.read_text(encoding="utf8"))["contexts"]
    with (
        library(build) as handler,
        (folder / "policy.csv").open("w", newline="") as p,
        (folder / "current.csv").open("w", newline="") as out,
    ):
        app = validator(handler)
        rules, seen = csv.writer(p), csv.writer(out)
        rules.writerow(POLICY)
        seen.writerow([*KEY, "context", "observed", "evidence"])
        n = 0
        for role, action, relation in product(ROLES, ("view", "download"), DOCS):
            key = ["archive", role, action, "document", relation]
            grant = (
                relation == "team"
                and action
                in {"editor": {"view", "download"}, "reader": {"view"}, "guest": set()}[
                    role
                ]
            )
            rules.writerow(key + ["allow" if grant else "deny", "High", "Records"])
            for context, attrs in contexts.items():
                decision = request(app, role, action, relation, attrs)
                n += 1
                seen.writerow(key + [context, decision, f"WSGI-{build}-{n:02}"])


def run(root):
    store = root / "runs.sqlite3"
    prior = None
    for build in (1, 2):
        dest = root / str(build)
        capture(dest / "input", build)
        data = evaluate(dest / "input", baseline=prior is not None, against=prior)
        if prior:
            data["comparison"] = f"Matched policy · run #{prior['runId']}"
        prior = history.load(store, history.save(store, data))
        export(prior, dest)
        print(f"Run #{prior['runId']} · {data['counts']} · {dest / 'review.html'}")
    return prior


if __name__ == "__main__":
    run(BASE / "build/archive")
