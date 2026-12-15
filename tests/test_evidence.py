"""Exercise the reusable capture helper on an isolated browser page."""
from pathlib import Path
import sys
import tempfile
import unittest

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from artifacts import check_photo
from browser import Blocked, Sessions
from evidence import capture, missing


class ScreenEvidence(unittest.TestCase):
    def test_full_height_region_detail_and_masking(self):
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            folder = Path(tmp)
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 820, "height": 480})
            origin = "http://example.invalid"
            page.route("**/*", lambda route: route.fulfill(
                content_type="text/html",
                body="""<!doctype html><style>body{margin:0;line-height:24px}h1{margin:0}</style>
                <header id="role">staff</header><nav>Reports</nav>
                <main style="width:620px;height:830px"><h1>June</h1>
                <div id="private" style="width:120px;height:50px">1234</div></main>"""))
            page.goto(origin)
            cfg = dict(origin=origin, actors={"staff": dict(identity="#role", badge="staff")},
                       evidence=dict(region="main", mask=[], required_mask=["#private"]))
            sessions = Sessions(browser, cfg)
            sessions.pages["staff"] = page
            step = dict(actor="staff", op="expect", target="#private", photo=True)

            def take(prefix):
                event = dict(action="expect", result="OK", detail=True)
                for kind in ["page", "region", "detail"]:
                    capture(sessions, page, step, event, folder, prefix, kind)
                return event

            first = take("a")
            page.locator("#private").evaluate("el => el.innerText='9876'")
            second = take("b")
            self.assertFalse(missing({"events": [first], "status": "PASS"}))
            for pic, other in zip(first["photos"], second["photos"]):
                self.assertEqual(pic["sha256"], other["sha256"])
                self.assertTrue(check_photo(folder / pic["photo"], pic))
            def size(name):
                view = browser.new_page()
                view.goto((folder / name).as_uri())
                dimensions = view.locator("img").evaluate("el => [el.naturalWidth, el.naturalHeight]")
                view.close()
                return tuple(dimensions)
            self.assertGreater(size("a-page.png")[1], 830)
            self.assertEqual(size("a-region.png"), (620, 830))
            self.assertEqual(size("a-detail.png"), (120, 50))
            page.locator("#private").evaluate("el => el.remove()")
            with self.assertRaises(Blocked):
                take("no-mask")
            self.assertFalse(list(folder.glob("no-mask*")))
            browser.close()
