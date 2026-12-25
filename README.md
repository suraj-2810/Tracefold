# Tracefold 2.0

An offline regression tester for role-based access control. Give it an expected policy and two sets of authorization decisions. It shows which permissions changed, who was affected and which fixes still need evidence.

The Juniper Ledger sample has a subtle reporting problem. In build 104, a member could read a teammate’s profile. In 105 the same test errored. Counting that as a fix would hide an unresolved issue. Tracefold keeps the case **unverified** until a later build returns the expected denial.

![Tracefold’s role matrix and findings for the Juniper Ledger fixture](docs/review.png)

## Try the context-aware demo

Use Python 3.10+ with SQLite. No package installation is required.

```sh
python3 -m examples.archive
open build/archive/2/review.html
```

The second command opens the report on macOS. On other platforms, open that file in a browser. Select the fixed finding to see how an unmanaged device changed an editor’s download permission. **History** compares the two runs.

[Read the Cedar Archive walkthrough](docs/attributes.md) for the local WSGI integration, attribute rules, SQLite archive and CLI examples. The app runs 48 requests per release. The first release has one seeded policy mismatch. The second passes all 48 checks.

## Connect a local chat model (optional)

Start a local server with a chat model you already have. Tracefold uses Ollama on port `11434` or an OpenAI-compatible server such as LM Studio on port `1234` by default. You can change the port. The server must accept requests on `127.0.0.1` without an API key.

Launch the editor with one of these commands from the repository root.

```sh
python3 studio.py                               # Juniper Ledger demo
python3 studio.py build/archive/2/results.json  # Your saved results after the archive demo
```

1. Open **Local model**, select the runtime and click **Connect**.
2. Pick a chat model from the returned list. Choose a release briefing or a retest checklist.
3. Expand **Preview assessment data** to check the totals, then click **Generate draft**.
4. Check the draft against the evidence. Choose **Include in report** or **Discard**. Reopen **Local model** to replace or remove an included draft.

**Save review** keeps the accepted text and model name in an offline HTML copy. **Export PDF** includes the same labeled section. Save before closing the tab. Press Ctrl+C in the terminal to stop the editor.

The editor sends a fixed writing instruction and aggregate counts, including whether a baseline exists. It leaves out names, evidence IDs and notes. Tracefold only contacts the local port, but a runtime can forward requests. Use a trusted server with cloud features disabled. Tracefold filters known remote model labels and cannot independently verify where inference runs.

The editor reads a trusted Tracefold JSON result or the bundled demo. It never writes back to the result, history database or CI gate. The regular CLI and standalone HTML work without a model. Model files are managed by your runtime.

## Reproduce the role-only review

The CLI and demos use the standard library. Run these from the repository root.

```sh
python3 run_demo.py
python3 -m examples.retest
python3 -m unittest discover -s tests -v
```

The first command regenerates the fictional Juniper Ledger data and opens a standalone report. Select the orange **6 failed** label to inspect the mismatches. Open the invoice export finding to compare both affected roles and their evidence.

The second command runs a replacement authorization function backed by an in-memory SQLite grant table. Open [the case study](docs/case-study.md) to follow the change and reproduce a negative control. The third command runs the tests.

| Local build | Passed | Failed | Unverified | Open findings |
| --- | ---: | ---: | ---: | ---: |
| 105 · simulated decision log | 173 | 6 | 1 | 5 |
| 106 · SQLite retest | 180 | 0 | 0 | 0 |

Reports for the two runs are in `build/105/review.html` and `build/106/review.html`. The 180 cases cover four roles, five resources, three actions and three ownership relationships. They measure the fixture only.

## Use your own decision logs

Export sanitized decisions from your application's tests using [the example files](examples/ledger). Keep each run in its own directory. Use a new output path for each assessment.

```sh
python3 tracefold.py my-review --initial -o build/before
# Replace current.csv and update the build label for the next release.
python3 tracefold.py my-review --against build/before/results.json -o build/after --gate
```

| Input | Contract |
| --- | --- |
| `scope.json` | Project, assessor, authorization reference, ISO date, build and asset allowlist. Set `demo` to false. |
| `policy.csv` | One row per asset, role, action, resource and relation. Supply the expected decision, severity and owner. |
| `current.csv` | The same five keys plus an observed decision and an opaque evidence ID. |
| `baseline.csv` | Optional earlier observations. Required when none of `--initial`, `--against` or `--from-run` is set. |

Use exact CSV headers and order. Labels start with an ASCII letter or digit and allow letters, digits, dots, colons, underscores and hyphens, up to 90 characters. The limit is 10,000 cases. Expect `allow` or `deny`. Observations can also be `error`. Severity comes from the policy author.

**Prefer `--against` for retests.** It compares the project, assets, case keys and expected decisions with a previous JSON result. If the policy changed, run a new initial assessment. Raw baseline CSV has no historical policy, so that mode assumes expectations stayed constant.

## CI and outputs

Each evaluation writes an interactive HTML report, a CSV matrix, a JSON result and JUnit XML. JUnit records mismatches as failures and inconclusive cases as errors. With `--gate`, a failed or unverified case returns exit code 1. Invalid input or an I/O error returns 2. Otherwise the CLI returns 0. Check the exit status before using output from an existing directory.

**Save review** downloads an HTML copy with applied notes. **Export PDF** opens the browser print dialog. The saved HTML includes all evidence labels and notes, even when filters hide some rows. Treat it as sensitive. Review notes stay in that copy and never override measured results.

Tracefold does not connect to targets. It cannot verify who authorized the assessment, authenticate the logs or detect permissions missing from the supplied test plan. Keep credentials, production records and raw request bodies out of the inputs.
