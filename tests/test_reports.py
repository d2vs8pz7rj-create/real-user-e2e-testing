"""Report semantics, offline evidence and browser interaction."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from artifacts import blob, checkpoint, digest, git_id, report, save
from render import render


def sample():
    event = dict(actor="申请人", time="2026-01-01T00:00:00+00:00", action="expect",
                 result="FAIL", label="核对状态", photo="R1-001.png")
    return dict(run="demo-2", refs={"ticket": "R1"}, environment="demo", cases={
        "H1": dict(title="首页", module="00 首页", level="smoke", events=[], status="NOT_TESTED"),
        "R1": dict(title="申请", module="01 审批", level="flow", status="FAIL",
                   definition="abc", events=[dict(event, action="capture", reference="R1",
                                                  photo=None, result="OK"), event]),
        "R2": dict(title="审批", module="01 审批", level="flow", events=[], status="BLOCKED")})


class Reports(unittest.TestCase):
    def test_scope_priority_and_escape(self):
        state = sample()
        notes = dict(run="demo-2", cases={"R2": dict(priority="P0", actual="<script>bad()</script>")},
                     records={"ticket": "待复核"})
        page = render(state, lambda *_: True, notes=notes, mode="module", module="01 审批")
        self.assertNotIn("00 首页", page)
        self.assertLess(page.index('href="#case-R2"'), page.index('href="#case-R1"'))
        self.assertIn("人工核对　待复核", page)
        self.assertNotIn("<script>bad()", page)
        self.assertEqual(state["cases"]["R2"]["status"], "BLOCKED")
        for options in (dict(notes={"run": "other"}), dict(mode="module"),
                        dict(mode="retest"), dict(mode="retest", previous=state),
                        dict(notes={"run": "demo-2", "cases": {"R1": {"status": "PASS"}}})):
            with self.assertRaises(ValueError):
                render(state, lambda *_: True, **options)

    def test_evidence_and_retest(self):
        state = sample()
        old = copy.deepcopy(state)
        old["run"] = "demo-1"
        state["cases"]["R1"]["status"] = "PASS"
        state["cases"]["R1"]["events"][-1].update(result="OK", photo="../private.png")
        page = render(state, lambda *_: True, mode="retest", previous=old)
        self.assertNotIn("private.png", page)
        self.assertIn("证据需复核", page)
        self.assertNotIn("本轮未复现", page)
        state["cases"]["R1"]["events"][-1]["photo"] = "R1-001.png"
        legacy = render(state, lambda *_: True, mode="retest", previous=old)
        self.assertNotIn("本轮未复现", legacy)
        self.assertIn("截图覆盖不足", legacy)
        self.assertEqual(state["cases"]["R1"]["status"], "PASS")
        for i, event in enumerate(state["cases"]["R1"]["events"]):
            event.pop("photo")
            kinds = ["page", "region"] if i else ["page"]
            event["photos"] = [dict(kind=kind, photo=f"{i}-{kind}.png") for kind in kinds]
        self.assertNotIn("本轮未复现", render(state, lambda *_: True, mode="retest", previous=old))
        state["cases"]["R1"]["events"][-1]["assertion"] = "checked"
        for run in (state, old):
            run["cases"]["R1"].update(context="role", behavior="flow")
        old["cases"]["R1"]["events"] = [
            dict(actor="申请人", time="now", action="expect", result="FAIL",
                 photos=[dict(kind="failure",photo="failure.png")])]
        self.assertIn("本轮未复现", render(state, lambda *_: True, mode="retest", previous=old))
        damaged = render(state, lambda name, _: name != "1-page.png", mode="retest", previous=old)
        self.assertNotIn("本轮未复现", damaged)
        self.assertNotIn('src="1-page.png"', damaged)
        old["cases"]["R1"]["behavior"] = "changed"
        self.assertNotIn("本轮未复现", render(state, lambda *_: True, mode="retest", previous=old))

    def test_local_report_in_chromium(self):
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            folder = Path(tmp)
            state = sample()
            checkpoint(folder, state)
            original = blob(folder / "state.json")
            browser = pw.chromium.launch()
            page = browser.new_page()
            page.set_content("<h1>Local evidence</h1>")
            png = page.locator("h1").screenshot()
            event = state["cases"]["R1"]["events"][-1]
            event.update(sha256=digest(png), git_blob=git_id(png))
            save(folder / event["photo"], png)
            path = report(folder, state, verify_photos=True)
            page.goto(path.as_uri())
            page.locator('nav a[href="#m2"]').click()
            self.assertTrue(page.url.endswith("#m2"))
            self.assertFalse(page.locator("img").is_visible())
            page.locator("#all").click()
            page.wait_for_function("document.querySelector('img').naturalWidth > 0")
            self.assertTrue(page.locator("img").is_visible())
            page.locator("#all").click()
            self.assertFalse(page.locator("img").is_visible())
            page.set_viewport_size({"width": 375, "height": 730})
            self.assertTrue(page.evaluate("document.body.scrollWidth <= innerWidth"))
            save(folder / event["photo"], b"changed")
            report(folder, state, verify_photos=True)
            page.reload()
            self.assertFalse(page.locator("img").count())
            self.assertIn("证据需复核", page.locator("body").inner_text())
            self.assertEqual(original, blob(folder / "state.json"))
            browser.close()


if __name__ == "__main__":
    unittest.main()
