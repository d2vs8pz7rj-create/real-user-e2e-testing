"""Coverage, scoped runs, blind snapshots and historical comparison."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from artifacts import check_frozen, checkpoint, freeze, main as report_main
from depth import DIMENSIONS, assess, exit_code
from render import render
from run import execute, plan, validate


def config():
    return json.loads((ROOT / "examples/demo.json").read_text(encoding="utf8"))


def result(actor="sample"):
    return dict(actor=actor, action="expect", time="now", result="OK", assertion="checked",
                photos=[dict(kind=k, photo=f"{actor}-{k}.png") for k in ("page", "region")])


class DepthTests(unittest.TestCase):
    def test_inventory_and_denominator(self):
        cfg = config()
        state = plan(cfg, "cfg")
        units, cases = state["units"], state["cases"]
        for rec in cases.values():
            rec.update(status="PASS", events=[result()])
        self.assertEqual(exit_code(state), 1)
        self.assertEqual(assess(units["HOME"], cases)["verified"], 0)
        unit = units["APPROVE"]
        stats = assess(unit, cases)
        self.assertEqual(stats["applicable"], 8)
        self.assertEqual(stats["rows"]["04"][0], "待复核")
        self.assertEqual(stats["rows"]["09"][0], "未设计")
        self.assertEqual(stats["rows"]["08"][0], "有缺口")
        rec = cases["REQ-02"]
        rec["events"].insert(0, result("second"))
        self.assertEqual(assess(unit, cases)["rows"]["04"][0], "待复核")
        rec["events"][1]["check"] = "04"
        rec["sequence"] = [[ev["actor"], "expect", ev.get("check"), None] for ev in rec["events"]]
        for ev in rec["events"]:
            ev["objects"] = ["ticket"]
        self.assertEqual(assess(unit, cases)["rows"]["04"][0], "已验证")
        self.assertEqual(assess(unit, cases, {"second-page.png"})["rows"]["04"][0], "待复核")
        self.assertIn("待复核", render(state, lambda *_: True))

    def test_all_declared_branches_must_pass(self):
        state = plan(config(), "cfg")
        unit = state["units"]["SUBMIT"]
        unit.update(na={d: "无此业务" for d in DIMENSIONS if d != "01"}, gaps={})
        cases = state["cases"]
        click = dict(actor="sample", action="click", result="OK", time="now",
                     photos=[dict(kind=k, photo=k+".png") for k in ("before","after")])
        cases["REQ-01"].update(status="PASS", dimensions=["01"], events=[click, dict(result(),check="01")],
                               sequence=[["sample","click",None,None], ["sample","expect","01",None]])
        self.assertEqual(exit_code(state, unit="SUBMIT"), 0)
        unit["cases"].append("ALT")
        cases["ALT"] = dict(cases["REQ-01"], status="NOT_TESTED", events=[])
        self.assertEqual(exit_code(state, unit="SUBMIT"), 1)
        self.assertEqual(assess(unit, cases)["verified"], 0)
        cases["ALT"]["status"] = "FAIL"
        self.assertEqual(assess(unit, cases)["outcome"], "存在失败")
        self.assertIn("失败后建议追查", render(state, lambda *_: True))

    def test_refuse_invalid_or_inflated_plan(self):
        for problem in ("smoke", "na", "missing", "duplicate", "order", "unknown"):
            cfg = config()
            home, flow = cfg["modules"]
            if problem == "smoke":
                home["cases"][0]["dimensions"] = ["01"]
            if problem == "na":
                flow["units"][0]["na"]["05"] = " "
            if problem == "missing":
                del flow["cases"][1]["unit"]
            if problem == "duplicate":
                flow["units"][0]["id"] = "HOME"
            if problem == "order":
                flow["cases"][2]["unit"] = "SUBMIT"
            if problem == "unknown":
                flow["cases"][0]["dimensions"] = ["13"]
            with self.subTest(problem=problem), self.assertRaises(ValueError):
                validate(cfg)

    def test_unplanned_modules_are_visible_without_a_browser(self):
        cfg = config()
        cfg["modules"] = [dict(name="Forms", units=[dict(id="ONE", name="Submit")], cases=[])]
        with tempfile.TemporaryDirectory() as tmp, patch("run.sync_playwright") as browser:
            state = execute(cfg, Path(tmp) / "run")
            browser.assert_not_called()
            self.assertEqual(exit_code(state), 2)
            self.assertIn("尚未设计用例", render(state, lambda *_: True))

    def test_plan_and_freeze(self):
        cfg = config()
        with tempfile.TemporaryDirectory() as tmp, patch("run.sync_playwright") as browser:
            folder = Path(tmp) / "run"
            state = execute(cfg, folder, plan_only=True)
            browser.assert_not_called()
            self.assertEqual(len(state["units"]), 3)
            with self.assertRaises(ValueError):
                freeze(folder, state)
            with patch.object(sys, "argv", ["artifacts", str(folder), "--mode", "retest",
                                            "--previous", str(folder / "absent")]), \
                    patch("argparse.ArgumentParser.error", side_effect=ValueError) as error:
                with self.assertRaises(ValueError):
                    report_main()
                self.assertIn("Freeze", error.call_args.args[0])
            state["cases"]["REQ-01"].update(status="BLOCKED", events=[result()])
            checkpoint(folder, state)
            notes = dict(run=state["run"], scope="unavailable")
            freeze(folder, state, notes)
            check_frozen(folder, state, notes)
            with self.assertRaises(ValueError):
                check_frozen(folder, state)
            with self.assertRaises(ValueError):
                execute(cfg, folder, resume=True)
            state["cases"]["REQ-01"]["status"] = "PASS"
            with self.assertRaises(ValueError):
                check_frozen(folder, state, notes)
            browser.assert_not_called()


if __name__ == "__main__":
    unittest.main()
