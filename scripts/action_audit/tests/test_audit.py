"""Offline fixed-span and transport tests, using constructed records only."""

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

CODE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE))
import agreement  # noqa: E402
import audit  # noqa: E402 -- test the standalone operator entry points


def database(path):
    with sqlite3.connect(path) as con:
        con.executescript("""
        CREATE TABLE items(item_id TEXT PRIMARY KEY, model TEXT, benchmark TEXT, harness TEXT,
            outcome TEXT, context_text TEXT, full_text TEXT, following_text TEXT);
        CREATE TABLE gold_hidden(item_id TEXT PRIMARY KEY, action_pred TEXT, low_confidence TEXT, classification_rule TEXT);
        CREATE TABLE annotators(annotator_id TEXT PRIMARY KEY);
        CREATE TABLE blind_set(item_id TEXT PRIMARY KEY);
        CREATE TABLE item_order(annotator_id TEXT, position INTEGER, item_id TEXT);
        CREATE TABLE annotations(annotator_id TEXT,item_id TEXT,mode TEXT,agreed INTEGER,label TEXT,uncertain INTEGER,ts TEXT);
        """)
        for i in range(4):
            item_id = f"Q{i:04d}"
            con.execute(
                "INSERT INTO items VALUES(?,?,?,?,?,?,?,?)",
                (
                    item_id,
                    "MODEL_SECRET",
                    "benchmark",
                    "harness",
                    "OUTCOME_SECRET",
                    "before\n",
                    "Compute 2 + 3.\n",
                    "after\n",
                ),
            )
            con.execute(
                "INSERT INTO gold_hidden VALUES(?,?,?,?)",
                (item_id, "Planning", "False", "RULE_SECRET"),
            )
            if i < 2:
                con.execute("INSERT INTO blind_set VALUES(?)", (item_id,))
            for r in ("a", "b", "c"):
                con.execute("INSERT INTO item_order VALUES(?,?,?)", (r, i, item_id))
                if not (r == "c" and i == 3):
                    con.execute(
                        "INSERT INTO annotations VALUES(?,?,?,?,?,?,?)",
                        (
                            r,
                            item_id,
                            "blind" if i < 2 else "verify",
                            None if i < 2 else 0,
                            "Reasoning",
                            1 if r == "c" and i == 2 else 0,
                            "timestamp",
                        ),
                    )
        con.executemany(
            "INSERT INTO annotators VALUES(?)", [(r,) for r in ("a", "b", "c")]
        )


class AuditTests(unittest.TestCase):
    def test_api_and_audit_share_the_exact_protocol(self):
        from alphadiana.analysis.actions import protocol as action_protocol

        self.assertIs(audit.request_for, action_protocol.request_for)
        self.assertIs(audit.validate_response, action_protocol.validate_response)
        manifest = self.prepare()
        self.assertEqual(
            (self.root / "instructions.md").read_bytes(), action_protocol.prompt_bytes()
        )
        self.assertIn(
            "../../alphadiana/analysis/actions/protocol.py", manifest["code_sha256"]
        )

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.db = self.base / "annotation.db"
        database(self.db)
        self.root = self.base / "run"
        self.binary = self.base / "codex"
        shutil.copyfile(CODE / "tests" / "fake_codex.py", self.binary)
        self.binary.chmod(0o700)

    def prepare(self):
        return audit.prepare(self.db, self.root, 4)

    def args(self, **changes):
        args = dict(
            codex=str(self.binary),
            model="test-model",
            effort="high",
            workers=2,
            timeout_seconds=5,
            item_id=None,
            retry_failed=False,
        )
        args.update(changes)
        return argparse.Namespace(**args)

    def test_prepare_read_only_and_counts(self):
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        manifest = self.prepare()
        self.assertEqual(before, hashlib.sha256(self.db.read_bytes()).hexdigest())
        self.assertEqual(manifest["counts"]["completed_human_records"], 11)
        self.assertEqual(manifest["counts"]["missing_human_records"], 1)
        self.assertEqual(manifest["counts"]["blind_items"], 2)
        self.assertFalse(audit.status(self.root)["complete"])

    def test_exact_human_text_and_no_reference_leak(self):
        self.prepare()
        request = audit.load_json(self.root / "requests/Q0000.json")
        self.assertEqual(request["actions"][0]["text"], "Compute 2 + 3.\n")
        self.assertEqual(request["before_context"], "before\n")
        self.assertEqual(set(request), {"before_context", "actions", "after_context"})
        text = json.dumps(request)
        for secret in (
            "MODEL_SECRET",
            "OUTCOME_SECRET",
            "RULE_SECRET",
            "uncertain",
            "agreed",
            "Planning",
        ):
            self.assertNotIn(secret, text)

    def test_prepare_refuses_existing(self):
        self.prepare()
        with self.assertRaises(FileExistsError):
            self.prepare()

    def test_empty_target_not_silently_dropped(self):
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE items SET full_text='' WHERE item_id='Q0000'")
        with self.assertRaisesRegex(ValueError, "Empty target"):
            self.prepare()
        self.assertFalse(self.root.exists())

    def test_wrong_item_count(self):
        with self.assertRaisesRegex(ValueError, "Expected 120"):
            audit.prepare(self.db, self.root)

    def test_phase_mismatch_rejected(self):
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE annotations SET mode='verify' WHERE item_id='Q0000'")
        with self.assertRaisesRegex(ValueError, "assignment"):
            self.prepare()

    def test_verify_agreed_label_mismatch_rejected(self):
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE annotations SET agreed=1 WHERE mode='verify'")
        with self.assertRaisesRegex(ValueError, "Verify choice"):
            self.prepare()

    def test_secret_input_blocked(self):
        with sqlite3.connect(self.db) as con:
            con.execute(
                "UPDATE items SET context_text=? WHERE item_id='Q0000'",
                ("sk-" + "x" * 40,),
            )
        with self.assertRaisesRegex(ValueError, "credential"):
            self.prepare()

    def test_frozen_request_tampering_detected(self):
        self.prepare()
        (self.root / "requests/Q0000.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "Frozen input"):
            audit.status(self.root)

    def test_no_login_no_attempts(self):
        self.prepare()
        with patch.dict(os.environ, {"AUDIT_FAKE_LOGIN": "0"}):
            with self.assertRaises(Exception):
                audit.run(self.root, self.args())
        self.assertFalse((self.root / "execution.json").exists())
        self.assertEqual(list((self.root / "attempts").iterdir()), [])

    def test_end_to_end_and_resume(self):
        manifest = self.prepare()
        self.assertTrue(audit.run(self.root, self.args())["complete"])
        count = len(list((self.root / "attempts").glob("*/attempt-*")))
        self.assertTrue(audit.run(self.root, self.args())["complete"])
        self.assertEqual(count, len(list((self.root / "attempts").glob("*/attempt-*"))))
        self.assertEqual(
            audit.accepted_response(self.root, "Q0000", manifest), "Reasoning"
        )
        report = agreement.analyze(self.root, self.base / "analysis")
        self.assertIn("Development-set calibration", report["scope"])
        limitations = " ".join(report["statistical_limits"])
        self.assertIn("restores human category precedence", limitations)
        self.assertIn("not independent validation", limitations)
        self.assertNotIn("new prompt uses primary function", limitations)
        markdown = (self.base / "analysis/summary.md").read_text()
        self.assertIn(report["scope"], markdown)
        self.assertIn("not independent validation", markdown)
        self.assertIn("historical UI phase", markdown)
        self.assertEqual(report["phases"]["blind"]["completed_human_records"], 6)
        self.assertEqual(report["phases"]["verify"]["completed_human_records"], 5)
        self.assertEqual(
            report["phases"]["blind"]["references"]["Human 1"]["new_machine"][
                "agreement"
            ],
            1,
        )
        self.assertTrue((self.base / "analysis/paired.csv").exists())
        self.assertEqual(
            report,
            agreement.analyze(self.root, self.base / "analysis", reuse_existing=True),
        )
        (self.base / "analysis/paired.csv").write_text("corrupt")
        with self.assertRaisesRegex(ValueError, "Existing analysis"):
            agreement.analyze(self.root, self.base / "analysis", reuse_existing=True)

    def test_changed_settings_refused(self):
        self.prepare()
        audit.run(self.root, self.args())
        with self.assertRaisesRegex(ValueError, "settings changed"):
            audit.run(self.root, self.args(model="different"))

    def test_failed_attempt_explicit_retry_only(self):
        self.prepare()
        with patch.dict(os.environ, {"AUDIT_FAKE_MODE": "bad_id"}):
            self.assertFalse(audit.run(self.root, self.args())["complete"])
        self.assertFalse(audit.run(self.root, self.args())["complete"])
        self.assertEqual(len(list((self.root / "attempts").glob("*/attempt-*"))), 4)
        self.assertTrue(audit.run(self.root, self.args(retry_failed=True))["complete"])
        self.assertEqual(len(list((self.root / "attempts").glob("*/attempt-*"))), 8)

    def test_tool_use_by_annotator_rejected(self):
        self.prepare()
        with patch.dict(os.environ, {"AUDIT_FAKE_MODE": "tool"}):
            self.assertFalse(audit.run(self.root, self.args())["complete"])
        self.assertEqual(list((self.root / "responses").glob("Q*.json")), [])

    def test_timeout_is_retained(self):
        self.prepare()
        with patch.dict(os.environ, {"AUDIT_FAKE_MODE": "timeout"}):
            result = audit.run(self.root, self.args(timeout_seconds=0.1))
        self.assertEqual(result["counts"]["attempted_without_response"], 4)
        receipt = audit.load_json(self.root / "attempts/Q0000/attempt-001/receipt.json")
        self.assertEqual(receipt["status"], "failed")

    def test_model_exit_failure(self):
        self.prepare()
        with patch.dict(os.environ, {"AUDIT_FAKE_MODE": "exit"}):
            self.assertFalse(audit.run(self.root, self.args())["complete"])

    def test_analysis_requires_all_machine_labels(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            agreement.analyze(self.root, self.base / "analysis")

    def test_response_hash_tampering_detected(self):
        self.prepare()
        audit.run(self.root, self.args())
        path = self.root / "responses/Q0000.json"
        value = audit.load_json(path)
        value["annotation"]["actions"][0]["label"] = "Planning"
        path.write_text(json.dumps(value))
        self.assertEqual(audit.status(self.root)["counts"]["invalid"], 1)

    def test_unknown_or_duplicate_target(self):
        self.prepare()
        for ids in (["not-here"], ["Q0000", "Q0000"]):
            with self.assertRaises(ValueError):
                audit.run(self.root, self.args(item_id=ids))

    def test_lock_prevents_second_operator(self):
        self.prepare()
        with audit.run_lock(self.root):
            with self.assertRaisesRegex(ValueError, "Another operator"):
                with audit.run_lock(self.root):
                    pass


class MetricsTests(unittest.TestCase):
    def test_empty_and_degenerate_not_perfect_kappa(self):
        self.assertIsNone(agreement.metrics([])["agreement"])
        self.assertIsNone(
            agreement.metrics([("Reasoning", "Reasoning")])["cohen_kappa"]
        )

    def test_confusion_direction(self):
        result = agreement.metrics(
            [("Planning", "Reasoning"), ("Planning", "Planning")]
        )
        self.assertEqual(result["per_class"]["Planning"]["recall"], 0.5)
        self.assertEqual(result["per_class"]["Reasoning"]["fp"], 1)
        self.assertIsNone(result["per_class"]["Finalization"]["f1"])

    def test_tie_not_broken_using_machine(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.db"
            database(path)
            with sqlite3.connect(path) as con:
                con.execute(
                    "UPDATE annotations SET label='Planning' WHERE annotator_id='b' AND item_id='Q0000'"
                )
                con.execute(
                    "UPDATE annotations SET label='Verification' WHERE annotator_id='c' AND item_id='Q0000'"
                )
            snapshot = audit.snapshot_database(path)
            result = agreement.summarize(
                snapshot, {f"Q{i:04d}": "Reasoning" for i in range(4)}
            )
            majority = result["phases"]["blind"][
                "majority_available_raters_minimum_two"
            ]
            self.assertEqual(majority["tie_item_ids"], ["Q0000"])
            self.assertEqual(majority["new_machine"]["n"], 1)
            human3 = result["phases"]["verify"]["references"]["Human 3"]
            self.assertEqual(human3["missing"], 1)
            self.assertEqual(human3["new_machine"]["n"], 1)
            self.assertEqual(human3["new_machine_certain_only"]["n"], 0)


if __name__ == "__main__":
    unittest.main()
