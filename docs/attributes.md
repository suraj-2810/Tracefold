# Context-aware testing in Tracefold 2.0

## Reproduce the Cedar Archive review

Run `python3 -m examples.archive` from the repository root. It sends requests directly to a local WSGI application in memory, using standard library test environments. The app reads users and document records from SQLite. No listening port, external target, API key or model is involved.

| Dimension | Values |
| --- | --- |
| Role | editor, reader, guest |
| Operation | view metadata, download contents |
| Relationship | same team, external tenant |
| Device | managed, unmanaged |
| Session | verified, expired |

Each build processes 48 requests. Release 1 gives an editor with a verified session access to download a team document on a personal device. The role permits it, but the managed-device rule denies it. Open the finding to see the exact context, rule and response evidence IDs. Release 2 enforces the additional check and returns the expected denial. The other 47 cases keep their expected behavior.

The app and the expected policy are separate implementations. The harness supplies simulated identity, device and session facts. This tests handler decisions, not the identity provider, browser, TLS or device attestation. The fixture checks status codes and response shape, not byte-for-byte document correctness.

## Add an attribute policy

Start with the existing role policy CSV. Add [attributes.json](../examples/archive/attributes.json) to the assessment directory. Here is a small example for a policy that includes downloads.

```json
{
  "contexts": {
    "office": {"device": "managed"},
    "personal": {"device": "unmanaged"}
  },
  "deny": {
    "company-devices-only": {"action": "download", "device": "unmanaged"}
  }
}
```

Every case runs once per context. All fields in one condition must match exactly. A match on any condition overrides a role grant. A denied role cannot gain access through an attribute. This is a restricted ABAC model supporting exact string comparisons. It does not execute policy code.

Use the same 1–16 attribute names in each context, distinct from the five case keys. Use 1–32 restrictions and at least one context attribute per restriction. Every restriction must match at least one expanded case. The 10,000-case cap applies after expansion. Names and values use the CSV label format. Include the context column in both observation files.

```csv
asset,role,action,resource,relation,context,observed,evidence
archive,editor,download,document,team,personal,deny,EVENT-10
```

A missing or errored observation stays unverified. Case identities include the context name. Comparisons with JSON or archived runs check the entire attribute document and original role grants. If these change, start a new baseline. The legacy baseline CSV path assumes matching policies.

## Persistent run history

Pass `--db` to archive measured decisions. Without this flag the standard CLI only writes the requested output files. The Cedar demo opts in automatically. After running the demo, inspect its database.

```sh
python3 tracefold.py --db build/archive/runs.sqlite3 --list-runs
python3 tracefold.py --db build/archive/runs.sqlite3 --restore 1 -o build/restored
python3 tracefold.py build/archive/2/input --db build/archive/runs.sqlite3 --from-run 1 -o build/comparison --gate
```

Run 1 refers to the first demo release in a fresh database. Substitute the ID printed by your run if needed. Each evaluation appends a new snapshot, even if the gate returns 1. Restore only exports an existing snapshot. The HTML history shows up to 20 summaries for the same project and policy through the selected run. Repeating the demo replaces its generated files but leaves earlier runs in SQLite.

Use a separate database per engagement. Store only sanitized inputs. The database contains plaintext evidence labels and decisions. Use only trusted databases. Review comments remain in downloaded HTML copies. A database backup does not include those comments. A shared HTML report may include prior build names, timestamps and summary counts.
