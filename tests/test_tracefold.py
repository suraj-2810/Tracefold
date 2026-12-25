import csv
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import tracefold as t


class TracefoldTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = Path(self.tmp.name) / "source"
        self.dest = self.src.parent / "output"
        shutil.copytree(t.BASE / "examples/ledger", self.src)

    def rows(self, name):
        with (self.src / name).open(newline="") as f:
            return list(csv.reader(f))

    def replace(self, name, rows):
        with (self.src / name).open("w", newline="") as f:
            csv.writer(f).writerows(rows)

    def run_cli(self, *flags):
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            return t.main([str(self.src), "-o", str(self.dest), *flags])

    def test_known_lab_outcomes(self):
        data = t.evaluate(self.src)
        self.assertEqual(data["counts"], {"Pass": 173, "Fail": 6, "Untested": 1})
        self.assertEqual(len(data["issues"]), 8)
        self.assertEqual(len(data["issues"][0]["indexes"]), 2)
        self.assertEqual([i["state"] for i in data["issues"]].count("Regression"), 2)
        self.assertEqual([i["state"] for i in data["issues"]].count("Fixed"), 2)

    def test_missing_is_never_fixed(self):
        self.replace("current.csv", [list(t.RUN)])
        data = t.evaluate(self.src)
        self.assertEqual(data["counts"], {"Untested": 180})
        self.assertTrue(all(i["state"] == "Unverified" for i in data["issues"]))
        self.assertEqual(self.run_cli("--gate"), 1)

    def test_error_is_not_pass(self):
        errors = [i for i in t.evaluate(self.src)["cases"] if i["observed"] == "error"]
        self.assertEqual(errors[0]["state"], "Unverified")
        self.assertEqual(errors[0]["before"], "Fail")

    def test_empty_policy(self):
        self.replace("policy.csv", [list(t.POLICY)])
        self.assertEqual(self.run_cli(), 2)

    def test_unscoped_asset(self):
        rows = self.rows("current.csv")
        rows[1][0] = "unlisted"
        self.replace("current.csv", rows)
        self.assertEqual(self.run_cli(), 2)
        self.assertFalse(self.dest.exists())

    def test_unmapped_observation(self):
        rows = self.rows("baseline.csv")
        rows[2][1] = "ghost"
        self.replace("baseline.csv", rows)
        self.assertEqual(self.run_cli(), 2)

    def test_duplicate(self):
        rows = self.rows("current.csv")
        self.replace("current.csv", rows + [rows[1]])
        self.assertEqual(self.run_cli(), 2)

    def test_initial(self):
        (self.src / "baseline.csv").unlink()
        self.assertEqual(self.run_cli(), 2)
        self.assertEqual(self.run_cli("--initial"), 0)
        self.assertEqual(
            {i["state"] for i in t.evaluate(self.src, False)["issues"]},
            {"First seen", "Unverified"},
        )

    def test_scope_text_is_escaped(self):
        p = self.src / "scope.json"
        data = json.loads(p.read_text())
        data["project"] = "</script><b>example</b>"
        p.write_text(json.dumps(data))
        self.assertNotIn(data["project"], t.make_report(t.evaluate(self.src)))

    def test_gate_and_report(self):
        self.assertEqual(self.run_cli("--gate"), 1)
        self.assertEqual(
            len(json.loads((self.dest / "results.json").read_text())["cases"]), 180
        )
        self.assertTrue((self.dest / "matrix.csv").exists())
        self.assertTrue((self.dest / "review.html").exists())

    def test_clean_gate(self):
        rows = self.rows("policy.csv")
        self.replace(
            "current.csv",
            [list(t.RUN)] + [r[:6] + [f"case-{n}"] for n, r in enumerate(rows[1:])],
        )
        self.assertEqual(self.run_cli("--gate"), 0)

    def test_csv_formula_rejected(self):
        rows = self.rows("current.csv")
        rows[1][-1] = "=1+1"
        self.replace("current.csv", rows)
        self.assertEqual(self.run_cli(), 2)

    def test_policy_change_stops_comparison(self):
        t.export(t.evaluate(self.src), self.dest)
        rows = self.rows("policy.csv")
        rows[1][5] = "deny" if rows[1][5] == "allow" else "allow"
        self.replace("policy.csv", rows)
        with self.assertRaisesRegex(ValueError, "policy changed"):
            t.evaluate(self.src, against=self.dest / "results.json")

    def test_reject_inconsistent_scope(self):
        t.export(t.evaluate(self.src), self.dest)
        p = self.src / "scope.json"
        scope = json.loads(p.read_text())
        scope["project"] = "Different project"
        p.write_text(json.dumps(scope))
        with self.assertRaisesRegex(ValueError, "scope changed"):
            t.evaluate(self.src, against=self.dest / "results.json")

    def test_prior_result_cannot_be_overwritten(self):
        t.export(t.evaluate(self.src), self.dest)
        self.assertEqual(self.run_cli("--against", str(self.dest / "results.json")), 2)

    def test_junit(self):
        from xml.etree import ElementTree

        self.assertEqual(self.run_cli("--gate"), 1)
        xml = ElementTree.parse(self.dest / "junit.xml")
        self.assertEqual(len(xml.findall("testcase")), 180)
        self.assertEqual(len(xml.findall("testcase/failure")), 6)
        self.assertEqual(len(xml.findall("testcase/error")), 1)

    def test_identity_survives_reordering(self):
        first = t.evaluate(self.src)
        for file in ("policy.csv", "baseline.csv", "current.csv"):
            rows = self.rows(file)
            self.replace(file, rows[:1] + rows[:0:-1])
        self.assertEqual(t.evaluate(self.src), first)

    def test_sqlite_retest(self):
        from examples.retest import run

        result = run(self.dest)
        self.assertEqual(result["counts"], {"Pass": 180})
        self.assertEqual(len(result["issues"]), 5)
        self.assertTrue(all(i["state"] == "Fixed" for i in result["issues"]))
        prior = t.evaluate(self.src)
        self.assertEqual(
            {i["id"] for i in prior["issues"] if i["status"] == "Fail"},
            {i["id"] for i in result["issues"]},
        )
        self.assertEqual(sum(c["state"] == "Fixed" for c in result["cases"]), 6)

    def test_removed_grant_exposes_five_regressions(self):
        from examples.retest import GRANTS, run

        result = run(
            self.dest, [row for row in GRANTS if row != ("member", "own", "view")]
        )
        self.assertEqual(result["counts"]["Fail"], 5)
        self.assertEqual(sum(c["state"] == "Regression" for c in result["cases"]), 5)

    def test_missing_prior_evidence_is_not_a_fix(self):
        self.replace("current.csv", [list(t.RUN)])
        t.export(t.evaluate(self.src), self.dest)
        shutil.copyfile(
            t.BASE / "examples/ledger/current.csv", self.src / "current.csv"
        )
        result = t.evaluate(self.src, against=self.dest / "results.json")
        self.assertTrue(
            all(i["state"] in ("First seen", "Unverified") for i in result["issues"])
        )
