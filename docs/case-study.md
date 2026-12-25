# When a failed test disappears

Juniper Ledger is a fictional billing application. Its policy allows members to read their own records. It denies access to another tenant's records, even for administrators. The review asks whether the implementation enforces those rules across releases.

## Trace one decision

| Member viewing a team profile | Expected | Observed | Interpretation |
| --- | --- | --- | --- |
| Build 104 | deny | allow | Unexpected access |
| Build 105 | deny | error | Retest inconclusive |
| Build 106 | deny | deny | Passed after an inconclusive test |

The last row passes but does not earn a “fixed” label against 105. That label requires a confirmed failure in the immediately preceding comparison. Investigate the earlier incident separately if its resolution needs to be documented.

## Data flow

```mermaid
flowchart LR
    A[Expected permissions] --> C[Validate and join by case]
    B[Decision logs] --> C
    P[Previous results] --> D[Check policy consistency]
    A --> D
    D --> C
    C --> E[Compare outcomes]
    E --> F[Group findings by affected behavior]
    E --> G[JUnit and CSV]
    F --> H[HTML review and JSON]
```

The CLI rejects duplicate observations, unknown cases and unlisted assets. Missing decisions stay in the denominator for coverage. Build 105 completed 179 of 180 checks. Of those 179, 173 passed. This gives 99.4% coverage and a 96.6% pass rate.

Two roles received the same unexpected invoice export permission. Their cases share a finding because the action, resource, relationship, expected decision, asset, severity, owner and retest state match. Each role still has a separate evidence reference. The six failed cases therefore produce five open findings.

A case ID depends on its five identifying fields. A finding ID depends on the sorted set of case IDs in its group. The ID survives a change of row order or a complete group moving to fixed. It changes if the affected population splits. Fingerprints are comparison aids, not signatures.

## Check the correction

[The fixture generator](../examples/demo.py) defines the expected grants and models two earlier releases with explicit exceptions. [Build 106](../examples/retest.py) loads an independently written list of grants into SQLite. Its query uses role, action and relationship. The fixture applies the same grants to all five resource types. It denies requests without a matching grant.

```sh
python3 -m examples.retest
python3 tracefold.py build/106/input --against build/105/results.json --gate -o build/confirmed
```

All 180 decisions match. Six previous failures now pass, producing five fixed findings. One previously inconclusive case also passes.

## Negative control

Remove the member's own-record view grant in a temporary copy of the grant list. A working test should detect exactly five regressions, one for each resource.

```sh
python3 -m unittest discover -s tests -k removed_grant -v
```

[The test](../tests/test_tracefold.py) asserts both the mismatch count and the transition classification. This keeps a broken evaluator that always returns green from passing the suite.

The demo tests the decision function only. Correct behavior here says nothing about whether a separate web application calls that function on every route.
