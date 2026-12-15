"""V3 regressions. Local fixtures, no external site or real user data."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "examples"))
from demo import demo
from discovery import infer
from planner import inventory_plan
from regression import signature, decision
from depth import assess
from review import audit, reviewed
from run import execute, validate, plan, restore
from artifacts import checkpoint


def config():
    return json.loads((ROOT / "examples/demo.json").read_text(encoding="utf8"))


class V3Tests(unittest.TestCase):
    def test_no_coverage_from_tags(self):
        cfg = config()
        spec = cfg["modules"][1]["units"][1]
        spec.update(na={}, gaps={})
        case = cfg["modules"][1]["cases"][1]
        case["dimensions"] = [f"{n:02d}" for n in range(1, 13)]
        with self.assertRaisesRegex(ValueError, "unbound"):
            validate(cfg)
        for step in case["steps"]:
            step.pop("check", None)
            step.pop("scenario", None)
        validate(cfg)
        state = plan(cfg, "fixture")
        self.assertNotEqual(assess(state["units"]["APPROVE"], state["cases"])["outcome"], "完成计划")

    def test_references_before_browser(self):
        for fault in ("unknown", "forward", "dependency", "malformed"):
            cfg = config()
            first, second, _ = cfg["modules"][1]["cases"]
            if fault == "dependency":
                second["requires"] = []
            elif fault == "forward":
                first["steps"][1]["value"] = "{{ticket}}"
            elif fault == "malformed":
                second["steps"][-1]["value"] = "{{ticket}"
            else:
                first["steps"][-1]["value"] = "{{missing_ticket}}"
            with self.subTest(fault=fault), patch("run.sync_playwright") as browser:
                with self.assertRaises(ValueError):
                    execute(cfg, Path("unreachable"))
                browser.assert_not_called()

    def test_history_identity_and_behavior(self):
        cfg = config()
        def key():
            return signature(cfg, cfg["modules"][1]["cases"][1])
        original = key()
        cfg["modules"][1]["cases"][1]["title"] += " · 新标题"
        self.assertEqual(original, key())
        cfg["actors"]["approver"]["badge"] = "different"
        self.assertNotEqual(original["context"], key()["context"])
        cfg = config()
        cfg["origin"] = "http://localhost:9000"
        self.assertNotEqual(original["context"], key()["context"])
        cfg["modules"][1]["cases"][1]["steps"][-1]["value"] = "changed"
        self.assertNotEqual(original["behavior"], key()["behavior"])

    def test_no_replay_conflicting_state(self):
        cfg = config()
        state = plan(cfg, "key")
        state["cases"]["REQ-01"]["events"].append({"action":"click","result":"OK"})
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint(Path(tmp), state)
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                restore(Path(tmp), "key", cfg)

    def test_independent_checklist(self):
        self.assertEqual(infer("库存报表"), ["inventory","report"])
        inv = {"units":[{"id":"EXTRA","name":"费用导入", "scenarios":[
            {"id":"STALE","dimension":"18","title":"编辑后再次预览"}]}]}
        self.assertIn("18", inventory_plan(inv)[0]["methods"])
        state = plan(config(), "key")
        items = audit(state["units"], state["cases"], inventory=inv)
        self.assertEqual([i["category"] for i in items if i["unit"] == "EXTRA"],
                         ["遗漏单元", "待补场景"])
        with self.assertRaises(ValueError):
            reviewed(state, {"run": "other", "checks":[]})

    def test_observation_probes_never_accept_user_actions(self):
        cfg = config()
        case = cfg["modules"][1]["cases"][1]
        case["probes"][0]["op"] = "click"
        with self.assertRaisesRegex(ValueError, "observations"):
            validate(cfg)
        case["probes"][0].pop("op")
        case["probes"][0]["value"] = "{{old_ticket}}"
        with self.assertRaisesRegex(ValueError, "probe reference"):
            validate(cfg)

    def test_probes_stay_separate_from_business_flow(self):
        import run
        cfg = config()
        state = plan(cfg, "cfg")
        state["refs"] = {"ticket": "LOCAL"}
        case = cfg["modules"][1]["cases"][1]
        parent = state["cases"][case["id"]]
        from unittest.mock import MagicMock
        with tempfile.TemporaryDirectory() as tmp, patch("run.run_case") as perform:
            browser = MagicMock()
            parent["status"] = "PASS"
            run.probe_failed(browser, cfg, case, state, Path(tmp))
            perform.assert_not_called()
            parent["status"] = "FAIL"
            run.probe_failed(browser, cfg, case, state, Path(tmp))
            self.assertEqual(perform.call_count, 2)
            for call in perform.call_args_list:
                steps = call.args[1]["steps"]
                self.assertEqual([s["op"] for s in steps], ["open", "expect"])
                self.assertIn("LOCAL", steps[-1]["value"])
                self.assertIn(state["run"], steps[-1]["value"])
            self.assertEqual(parent["status"], "FAIL")

    def test_sessions_and_assertion_gate(self):
        # The same staff member starts two separate units in one invocation.
        with demo() as (cfg, app), tempfile.TemporaryDirectory() as tmp:
            home = cfg["modules"][0]
            duplicate = copy.deepcopy(home)
            duplicate["name"] = "second"
            duplicate["units"][0]["id"] = "SECOND"
            duplicate["cases"][0]["id"] = "SECOND-01"
            cfg["modules"] = [home, duplicate]
            state = execute(cfg, Path(tmp)/"run")
            self.assertEqual(len(app.sessions), 2)
            self.assertEqual(app.actions, [])
            rec = state["cases"]["HOME-01"]
            self.assertEqual(rec["status"], "PASS")
            self.assertGreater(rec["events"][0]["inventory"]["buttons"], 0)
            self.assertEqual(decision(rec, rec), "两轮均通过")
            rec["events"][-1].pop("assertion")
            self.assertEqual(decision(rec, rec), "尚无复测结论")
            from render import render
            self.assertIn("断言或截图覆盖不足", render(state, lambda *_: True))


if __name__ == "__main__":
    unittest.main()
