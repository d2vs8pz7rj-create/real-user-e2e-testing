"""Independent checks against the local demo, never against an enterprise endpoint."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
from demo import demo
from run import execute, restore, plan, validate
from artifacts import checkpoint
from browser import base


def config():
    return json.loads((ROOT / "examples/demo.json").read_text(encoding="utf-8"))


class RunnerTests(unittest.TestCase):
    def test_reject_unverified_plan(self):
        for invalid in ("production", "no_assertion", "unknown_actor", "duplicate", "invalid_path"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                cfg = config()
                case = cfg["modules"][0]["cases"][0]
                if invalid == "production":
                    cfg["environment"] = invalid
                elif invalid == "no_assertion":
                    case["steps"].pop()
                elif invalid == "unknown_actor":
                    case["steps"][0]["actor"] = "other"
                elif invalid == "duplicate":
                    cfg["modules"][0]["cases"].append(copy.deepcopy(case))
                else:
                    case["steps"][0]["path"] = "//example.invalid"
                validate(cfg)

    def test_legacy_configuration_needs_mask_review(self):
        cfg = config()
        del cfg["evidence"]
        with self.assertRaisesRegex(ValueError, "privacy"):
            validate(cfg)

    def test_bad_origin(self):
        for site in ("file:///tmp", "https://example.invalid/path", "https://user@example.invalid"):
            with self.assertRaises(ValueError):
                base(site)

    def test_interrupted_case_requires_review(self):
        cfg = config()
        state = plan(cfg, "abc")
        state["cases"]["REQ-01"]["status"] = "RUNNING"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            checkpoint(folder, state)
            record = restore(folder, "abc", cfg)["cases"]["REQ-01"]
            self.assertEqual(record["status"], "REVIEW")
            with self.assertRaises(ValueError):
                restore(folder, "changed", cfg)

    def test_real_clicks_module_resume_and_no_replay(self):
        with demo() as (cfg, app), tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "run"
            state = execute(cfg, folder, chosen="00 数据看板")
            self.assertEqual(state["cases"]["REQ-01"]["status"], "NOT_TESTED")
            self.assertFalse(app.actions)
            partial = execute(cfg, folder, resume=True, unit="SUBMIT")
            self.assertEqual(partial["cases"]["REQ-01"]["status"], "PASS")
            self.assertEqual(partial["cases"]["REQ-02"]["status"], "NOT_TESTED")
            self.assertEqual(app.actions, [("member", "/submit")])
            final = execute(cfg, folder, resume=True, unit="APPROVE")
            self.assertEqual(final["run"], state["run"])
            self.assertTrue(all(r["status"] == "PASS" for r in final["cases"].values()))
            self.assertIsNone(app.ticket)
            self.assertEqual(app.actions, [("member", "/submit"), ("reviewer", "/approve"),
                                           ("member", "/clear")])
            for rec in final["cases"].values():
                for ev in rec["events"]:
                    kinds = [im["kind"] for im in ev["photos"]]
                    if ev["action"] in ("click", "select", "fill"):
                        self.assertEqual(kinds, ["before", "after"])
                    elif ev["action"] == "expect":
                        self.assertEqual(kinds[:2], ["page", "region"])
                    else:
                        self.assertEqual(kinds, ["page"])
            self.assertEqual(len(list(folder.glob("*-detail.png"))), 5)
            self.assertEqual(len(list(folder.glob("*-before.png"))), 6)
            self.assertEqual(len(list(folder.glob("*-after.png"))), 6)
            execute(cfg, folder, resume=True)
            self.assertEqual(len(app.actions), 3)
            damaged = copy.deepcopy(final)
            damaged["cases"]["REQ-01"]["events"][2]["photos"].pop()
            checkpoint(folder, damaged)
            with self.assertRaises(ValueError):
                restore(folder, final["config"], cfg)
            checkpoint(folder, final)
            next(folder.glob("*-before.png")).unlink()
            with self.assertRaises(ValueError):
                restore(folder, final["config"], cfg)

    def test_failed_text_and_wrong_role_do_not_pass(self):
        with demo() as (cfg, app), tempfile.TemporaryDirectory() as tmp:
            cfg["timeout_ms"] = 900
            bad = cfg["modules"][0]["cases"][0]
            bad["steps"][-1]["value"] = "不应出现"
            cfg["actors"]["approver"]["badge"] = "身份不符"
            bad_role = copy.deepcopy(bad)
            bad_role["id"] = "ROLE"
            for step in bad_role["steps"]:
                step["actor"] = "approver"
            cfg["modules"][0]["cases"].append(bad_role)
            cfg["modules"][1]["cases"][0]["requires"] = ["ROLE"]
            result = execute(cfg, Path(tmp) / "run")["cases"]
            self.assertEqual(result["HOME-01"]["status"], "FAIL")
            self.assertEqual([pic["kind"] for pic in result["HOME-01"]["events"][-1]["photos"]],
                             ["failure", "region", "detail"])
            self.assertEqual(result["ROLE"]["status"], "BLOCKED")
            self.assertNotIn("photos", result["ROLE"]["events"][0])
            self.assertEqual(result["REQ-01"]["status"], "NOT_TESTED")
            self.assertFalse(app.actions)


if __name__ == "__main__":
    unittest.main()
