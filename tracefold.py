"""Tracefold: offline access-control regression checks and engagement reporting."""

import argparse
import csv
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree as ET

import attributes
import history

BASE = Path(__file__).resolve().parent
KEY = ("asset", "role", "action", "resource", "relation")
POLICY = (*KEY, "expected", "severity", "owner")
RUN = (*KEY, "observed", "evidence")
SEV = ("Critical", "High", "Medium", "Low")
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,89}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load_rows(path, fields, scope, keys=KEY):
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, strict=True)
        require(
            tuple(reader.fieldnames or ()) == fields,
            f"{path.name} requires this header: {','.join(fields)}",
        )
        for row in reader:
            where = f"{path.name}:{reader.line_num}"
            require(
                None not in row and all(TOKEN.fullmatch(v or "") for v in row.values()),
                f"{where}: malformed or empty field. Use labels and evidence IDs only.",
            )
            ident = tuple(row[k] for k in keys)
            require(ident[0] in scope, f"{where}: asset outside approved scope")
            require(ident not in rows, f"{where}: repeated case")
            require(len(rows) < 10000, "Limit each assessment to 10,000 cases")
            if fields == POLICY:
                require(
                    row["expected"] in ("allow", "deny") and row["severity"] in SEV,
                    f"{where}: invalid expectation or severity",
                )
            else:
                require(
                    row["observed"] in ("allow", "deny", "error"),
                    f"{where}: invalid result",
                )
            rows[ident] = row
    return rows


def check_scope(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(data, dict), "Scope must be an object")
    fields = ("project", "assessor", "authorization", "assessed_on", "build")
    out = {}
    for key in fields:
        s = data.get(key)
        require(
            isinstance(s, str) and s.strip() and len(s) <= 100 and s.isprintable(),
            f"Missing or invalid scope field: {key}",
        )
        out[key] = s.strip()
    require(
        date.fromisoformat(out["assessed_on"]).isoformat() == out["assessed_on"],
        "Use YYYY-MM-DD",
    )
    assets = data.get("assets")
    require(
        isinstance(assets, list)
        and assets
        and all(isinstance(a, str) and TOKEN.fullmatch(a) for a in assets),
        "Supply a nonempty array of asset labels",
    )
    require(len(assets) == len(set(assets)), "Duplicate scope asset")
    out["assets"] = assets
    out["demo"] = data.get("demo") is True
    return out


def fingerprint(parts):
    """Use an unambiguous, deterministic serialization independent of input order."""
    return sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def read_previous(path, scope, policy, keys=KEY, overlay=None):
    """Reject changes to the tested population or expectations before comparing."""
    prior = (
        path if isinstance(path, dict) else json.loads(path.read_text(encoding="utf8"))
    )
    require(
        isinstance(prior, dict)
        and isinstance(prior.get("scope"), dict)
        and isinstance(prior.get("cases"), list),
        "Invalid previous results",
    )
    require(
        prior.get("attributePolicy") == overlay,
        "Attribute policy changed. Start a new assessment.",
    )
    earlier = prior["scope"]
    require(
        earlier.get("project") == scope["project"]
        and isinstance(earlier.get("assets"), list)
        and all(isinstance(a, str) for a in earlier["assets"])
        and sorted(earlier["assets"]) == sorted(scope["assets"]),
        "Project or scope changed",
    )
    entries = {}
    seen = set()
    for case in prior["cases"]:
        require(
            isinstance(case, dict) and all(isinstance(case.get(k), str) for k in keys),
            "Malformed previous case",
        )
        ident = tuple(case[k] for k in keys)
        require(
            ident in policy
            and ident not in seen
            and case.get("expected") == policy[ident]["expected"]
            and case.get("baseDecision") == policy[ident].get("baseDecision"),
            "Case set or policy changed. Start a new assessment.",
        )
        seen.add(ident)
        if case.get("observed") == "missing":
            require(case.get("evidence") == "", "Inconsistent missing observation")
            continue
        require(
            case.get("observed") in ("allow", "deny", "error")
            and isinstance(case.get("evidence"), str)
            and TOKEN.fullmatch(case["evidence"]),
            "Invalid previous observation",
        )
        entries[ident] = case
    require(seen == policy.keys(), "Incomplete previous policy")
    return entries


def evaluate(folder, baseline=True, against=None):
    scope = check_scope(folder / "scope.json")
    policy = load_rows(folder / "policy.csv", POLICY, scope["assets"])
    require(policy, "Empty policy")
    config = folder / "attributes.json"
    keys, fields, overlay = KEY, RUN, None
    if config.exists():
        policy, overlay = attributes.expand(config, policy, KEY)
        keys = (*KEY, "context")
        fields = (*keys, "observed", "evidence")
    now = load_rows(folder / "current.csv", fields, scope["assets"], keys)
    if against is not None:
        require(baseline, "Choose either an initial run or a prior result")
        old = read_previous(against, scope, policy, keys, overlay)
    else:
        old = (
            load_rows(folder / "baseline.csv", fields, scope["assets"], keys)
            if baseline
            else {}
        )
    require(
        not ((now.keys() | old.keys()) - policy.keys()),
        "Observation has no matching policy row",
    )
    cases, groups = [], defaultdict(list)
    for ident, rule in sorted(policy.items()):

        def verdict(record, expected=rule["expected"]):
            if record is None or record["observed"] == "error":
                return "Untested"
            return "Pass" if record["observed"] == expected else "Fail"

        curr, prev = now.get(ident), old.get(ident)
        status, before = verdict(curr), verdict(prev)
        if status == "Untested":
            state = "Unverified"
        elif status == "Fail":
            state = {
                "Fail": "Persistent",
                "Pass": "Regression",
                "Untested": "First seen",
            }[before]
        else:
            state = "Fixed" if before == "Fail" else "Passed"
        entry = dict(
            rule,
            caseId="TF-" + fingerprint(ident)[:16],
            status=status,
            before=before,
            state=state,
            observed=curr["observed"] if curr else "missing",
            evidence=curr["evidence"] if curr else "",
            previous=prev["evidence"] if prev else "",
            priorDecision=prev["observed"] if prev else "missing",
        )
        cases.append(entry)
        if state != "Passed":
            # Collapse only matching cases. Keep each role and its evidence in the drill-down.
            group_key = tuple(
                entry[k]
                for k in (
                    "asset",
                    "action",
                    "resource",
                    "relation",
                    "expected",
                    "severity",
                    "owner",
                    "state",
                )
            )
            groups[group_key + (entry.get("context"),)].append(len(cases) - 1)
    issues = []
    for indexes in groups.values():
        case = cases[indexes[0]]
        # Each group has a stable identity for this exact set of roles.
        identity = fingerprint(sorted(cases[j]["caseId"] for j in indexes))
        issues.append(dict(case, indexes=indexes, id="AC-" + identity[:8].upper()))
    issues.sort(
        key=lambda i: (
            i["status"] != "Fail",
            i["state"] == "Fixed",
            SEV.index(i["severity"]),
            i["resource"],
            i["action"],
            i["state"],
        )
    )
    require(len({i["id"] for i in issues}) == len(issues), "Finding ID collision")
    require(len({c["caseId"] for c in cases}) == len(cases), "Case ID collision")
    policy_parts = [(key, rule["expected"]) for key, rule in sorted(policy.items())]
    if overlay:
        policy_parts.append(json.dumps(overlay, sort_keys=True))
        policy_parts.append(
            [(key, rule["baseDecision"]) for key, rule in sorted(policy.items())]
        )
    return {
        "version": "2.0",
        "attributePolicy": overlay,
        "scope": scope,
        "baseline": baseline,
        "cases": cases,
        "issues": issues,
        "comparison": "Matched policy"
        if against
        else ("CSV baseline" if baseline else "Initial run"),
        "policyId": fingerprint(policy_parts),
        "counts": dict(Counter(c["status"] for c in cases)),
    }


def make_report(data):
    template = (BASE / "web/index.html").read_text(encoding="utf8")
    payload = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    return (
        template.replace(
            "/*STYLE*/", (BASE / "web/style.css").read_text(encoding="utf8")
        )
        .replace("/*LOGIC*/", (BASE / "web/app.js").read_text(encoding="utf8"))
        .replace("/*PAYLOAD*/", payload)
    )


def junit(data):
    """Write errors for inconclusive tests so a missing decision cannot pass CI."""
    counts = data["counts"]
    root = ET.Element(
        "testsuite",
        name="Tracefold",
        tests=str(len(data["cases"])),
        failures=str(counts.get("Fail", 0)),
        errors=str(counts.get("Untested", 0)),
    )
    for case in data["cases"]:
        label = " / ".join(case[key] for key in KEY) + (
            " / " + case["context"] if "context" in case else ""
        )
        item = ET.SubElement(root, "testcase", name=label, classname=case["asset"])
        if case["status"] != "Pass":
            kind = "failure" if case["status"] == "Fail" else "error"
            message = f"Expected {case['expected']}, got {case['observed']}"
            ET.SubElement(item, kind, message=message).text = (
                case["caseId"] + " " + case["evidence"]
            )
    return ET.ElementTree(root)


def export(data, dest):
    dest.mkdir(parents=True, exist_ok=True)
    junit(data).write(dest / "junit.xml", encoding="utf-8", xml_declaration=True)
    (dest / "review.html").write_text(make_report(data), encoding="utf8")
    (dest / "results.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf8"
    )
    with (dest / "matrix.csv").open("w", newline="", encoding="utf8") as output:
        writer = csv.DictWriter(output, fieldnames=list(data["cases"][0]))
        writer.writeheader()
        writer.writerows(data["cases"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder",
        nargs="?",
        type=Path,
        help="Directory containing scope, policy and observation files",
    )
    parser.add_argument("-o", "--output", type=Path, default=Path("build"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--against",
        type=Path,
        help="Compare with a previous results.json and verify expectations",
    )
    mode.add_argument("--initial", action="store_true", help="Skip baseline comparison")
    parser.add_argument(
        "--gate", action="store_true", help="Exit 1 for any failed or untested case"
    )
    parser.add_argument("--version", action="version", version="Tracefold 2.0")
    parser.add_argument("--db", type=Path, help="Opt into SQLite run history")
    mode.add_argument(
        "--list-runs", action="store_true", help="List stored assessments"
    )
    mode.add_argument(
        "--restore", type=int, metavar="ID", help="Export a stored assessment"
    )
    mode.add_argument(
        "--from-run", type=int, metavar="ID", help="Compare with an archived assessment"
    )
    args = parser.parse_args(argv)
    if (
        args.list_runs or args.restore is not None or args.from_run is not None
    ) and not args.db:
        parser.error("History operations require --db")
    if (args.list_runs or args.restore is not None) == bool(args.folder):
        parser.error("Supply a folder only when evaluating new decisions")
    try:
        if args.list_runs:
            history.listing(args.db)
            return 0
        if args.db and args.db.resolve() in {
            (args.output / name).resolve()
            for name in ("results.json", "review.html", "matrix.csv", "junit.xml")
        }:
            raise ValueError("History path conflicts with a report")
        if (
            args.against
            and args.against.resolve() == (args.output / "results.json").resolve()
        ):
            raise ValueError(
                "Choose a new output directory to preserve the prior result"
            )
        if args.restore is not None:
            result = history.load(args.db, args.restore)
        else:
            previous = (
                history.load(args.db, args.from_run)
                if args.from_run is not None
                else args.against
            )
            result = evaluate(args.folder, not args.initial, previous)
            if args.from_run is not None:
                result["comparison"] = f"Matched policy · run #{args.from_run}"
            if args.db:
                result = history.load(args.db, history.save(args.db, result))
        if args.db:
            print("Run #" + str(result["runId"]))
        export(result, args.output)
    except (sqlite3.Error, OSError, ValueError, csv.Error, RecursionError) as error:
        print(f"Assessment stopped: {error}", file=sys.stderr)
        return 2
    counts = result["counts"]
    print(" | ".join(f"{k}: {counts.get(k, 0)}" for k in ("Pass", "Fail", "Untested")))
    print((args.output / "review.html").resolve())
    return int(bool(args.gate and (counts.get("Fail") or counts.get("Untested"))))


if __name__ == "__main__":
    sys.exit(main())
