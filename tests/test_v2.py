import csv
import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from xml.etree import ElementTree

import history
import tracefold as tf
from examples.archive.__main__ import capture


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.first = self.root / "first"
        self.second = self.root / "second"
        self.db = self.root / "runs.sqlite3"
        self.out = self.root / "reports"
        capture(self.first, 1)
        capture(self.second, 2)

    def cli(self, *args):
        with redirect_stdout(io.StringIO()) as info, redirect_stderr(io.StringIO()):
            code = tf.main(
                [str(arg) for arg in (*args, "--db", self.db, "-o", self.out)]
            )
        return code, info.getvalue()

    def test_wsgi_change(self):
        prior = tf.evaluate(self.first, False)
        self.assertEqual(prior["counts"], {"Fail": 1, "Pass": 47})
        (issue,) = prior["issues"]
        self.assertEqual(
            (issue["role"], issue["action"], issue["context"]),
            ("editor", "download", "personal"),
        )
        self.assertEqual(issue["baseDecision"], "allow")
        self.assertEqual(issue["guards"], "download-requires-managed")
        result = tf.evaluate(self.second, against=prior)
        self.assertEqual(result["counts"], {"Pass": 48})
        self.assertEqual(result["issues"][0]["state"], "Fixed")
        self.assertEqual(result["issues"][0]["id"], issue["id"])

    def test_no_implicit_grants(self):
        rows = tf.evaluate(self.second, False)["cases"]
        self.assertFalse(
            any(c["expected"] == "allow" for c in rows if c["baseDecision"] == "deny")
        )
        self.assertEqual(sum(c["expected"] == "allow" for c in rows), 5)
        self.assertTrue(any(" " in c["guards"] for c in rows))

    def test_missing_observation(self):
        prior = tf.evaluate(self.first, False)
        p = self.second / "current.csv"
        rows = p.read_text().splitlines()
        p.write_text(
            "\n".join(
                row
                for row in rows
                if "editor,download,document,team,personal," not in row
            )
        )
        current = tf.evaluate(self.second, against=prior)
        self.assertEqual(current["issues"][0]["state"], "Unverified")
        self.assertEqual(current["counts"]["Untested"], 1)

    def test_unknown_context(self):
        p = self.first / "current.csv"
        p.write_text(p.read_text().replace(",office,", ",unknown,"))
        with self.assertRaisesRegex(ValueError, "no matching"):
            tf.evaluate(self.first, False)

    def test_attribute_drift(self):
        p = self.second / "attributes.json"
        p.write_text(p.read_text().replace("managed", "enrolled"))
        with self.assertRaisesRegex(ValueError, "Attribute policy changed"):
            tf.evaluate(self.second, against=tf.evaluate(self.first, False))

    def test_reject_invalid_rules(self):
        p = self.first / "attributes.json"
        orig = p.read_text()
        for bad in [
            orig.replace('"device": "managed",', "", 1),
            orig.replace('"action": "download"', '"action": "other"'),
            orig.replace('"device"', '"role"'),
            orig.replace(
                '"session": "verified"', '"session": "verified","session":"expired"', 1
            ),
            orig.replace('"device": "unmanaged"', '"device": null'),
            orig.replace('"office"', '"=SUM"'),
        ]:
            with self.subTest(config=bad), self.assertRaises(ValueError):
                p.write_text(bad)
                tf.evaluate(self.first, False)

    def test_context_identifiers_in_exports(self):
        self.cli(self.first, "--initial")
        with (self.out / "matrix.csv").open() as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len({row["caseId"] for row in rows}), 48)
        self.assertEqual(len({row["context"] for row in rows}), 4)
        xml = ElementTree.parse(self.out / "junit.xml")
        self.assertEqual(
            len({node.get("name") for node in xml.findall("testcase")}), 48
        )

    def test_db_commands(self):
        self.assertEqual(self.cli(self.first, "--initial", "--gate")[0], 1)
        self.assertEqual(self.cli(self.second, "--from-run", 1, "--gate")[0], 0)
        self.assertEqual(len(history.load(self.db, 2)["history"]), 2)
        self.assertEqual(self.cli("--restore", 1, "--gate")[0], 1)
        self.assertEqual(len(history.load(self.db, 1)["history"]), 1)
        self.assertEqual(len(self.cli("--list-runs")[1].splitlines()), 2)
        self.assertIn("Release 1", (self.out / "review.html").read_text())

    def test_no_cross_project_history(self):
        self.cli(self.first, "--initial")
        self.cli(tf.BASE / "examples/ledger")
        self.assertEqual(len(history.load(self.db, 2)["history"]), 1)
        self.assertEqual(self.cli(self.second, "--from-run", 2)[0], 2)
        self.assertEqual(len(self.cli("--list-runs")[1].splitlines()), 2)

    def test_bad_run(self):
        self.assertEqual(self.cli("--restore", 100)[0], 2)
        self.assertFalse(self.db.exists())
        self.cli(self.first, "--initial")
        self.assertEqual(self.cli(self.second, "--from-run", 77)[0], 2)

    def test_reject_database_report_collision(self):
        self.db = self.out / "results.json"
        self.assertEqual(self.cli(self.first, "--initial")[0], 2)
        self.assertFalse(self.db.exists())
