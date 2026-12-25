"""Create reproducible authorization records from a small, fictional billing service."""

import csv
import json
from itertools import product
from pathlib import Path

DEST = Path(__file__).resolve().parent / "ledger"
ROLES = ["admin", "accountant", "auditor", "member"]
RESOURCES = {
    "invoice": ("billing-api", "Payments", "Critical"),
    "statement": ("billing-api", "Payments", "High"),
    "profile": ("identity-api", "Identity", "Medium"),
    "receipt": ("billing-api", "Payments", "Low"),
    "membership": ("identity-api", "Identity", "High"),
}
# A policy specification for each role independent of the example application.
GRANTS = {
    "admin": {"own": ["view", "edit", "export"], "team": ["view", "edit", "export"]},
    "accountant": {"own": ["view", "edit", "export"], "team": ["view", "export"]},
    "auditor": {"own": ["view"], "team": ["view"]},
    "member": {"own": ["view", "edit"]},
}


def app(role, action, resource, relation, version):
    # Synthetic exceptions model two releases. No requests are sent.
    if (
        resource == "invoice"
        and action == "export"
        and relation == "external"
        and role in ["member", "auditor"]
    ):
        return "allow"
    if (
        resource == "membership"
        and relation == "team"
        and action == "edit"
        and role == "member"
        and version == 105
    ):
        return "allow"
    if (
        resource == "statement"
        and relation == "team"
        and action == "view"
        and role == "member"
    ):
        return "allow"
    if (
        resource == "receipt"
        and role == "accountant"
        and action == "export"
        and relation == "own"
    ):
        return "deny"
    if (
        resource == "profile"
        and role == "auditor"
        and action == "edit"
        and relation == "team"
        and version == 105
    ):
        return "allow"
    if (
        resource == "profile"
        and role == "member"
        and action == "view"
        and relation == "team"
    ):
        return "allow" if version == 104 else "error"
    if (
        version == 104
        and resource in ("statement", "membership")
        and relation == "external"
        and role == "admin"
        and action == "edit"
    ):
        return "allow"
    if relation == "external":
        return "deny"
    if role == "admin" or action == "view" and (role != "member" or relation == "own"):
        return "allow"
    if role == "accountant" and (action == "export" or relation == "own"):
        return "allow"
    if role == "member" and relation == "own" and action == "edit":
        return "allow"
    return "deny"


def generate():
    DEST.mkdir(exist_ok=True)
    (DEST / "scope.json").write_text(
        json.dumps(
            {
                "project": "Juniper Ledger",
                "assessor": "Demo analyst",
                "authorization": "LAB-042 • Synthetic fixture",
                "assessed_on": "2026-12-24",
                "build": "104 → 105",
                "assets": ["billing-api", "identity-api"],
                "demo": True,
            },
            indent=2,
        ),
        encoding="utf8",
    )
    keys = ["asset", "role", "action", "resource", "relation"]
    policy = [keys + ["expected", "severity", "owner"]]
    current, baseline = [[keys + ["observed", "evidence"]] for _ in range(2)]
    for i, (role, action, res, rel) in enumerate(
        product(
            ROLES, ["view", "edit", "export"], RESOURCES, ["own", "team", "external"]
        ),
        1,
    ):
        asset, owner, sev = RESOURCES[res]
        row = [asset, role, action, res, rel]
        expected = "allow" if action in GRANTS[role].get(rel, []) else "deny"
        policy.append(row + [expected, sev, owner])
        for version, log in [(104, baseline), (105, current)]:
            log.append(
                row + [app(role, action, res, rel, version), f"EV-{version}-{i:03}"]
            )
    for name, rows in [
        ("policy", policy),
        ("current", current),
        ("baseline", baseline),
    ]:
        with (DEST / (name + ".csv")).open("w", newline="", encoding="utf8") as out:
            csv.writer(out).writerows(rows)


if __name__ == "__main__":
    generate()
