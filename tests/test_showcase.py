"""Exercise offline embedding independently of the browser arithmetic tests."""

import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory

from hydropower.showcase import checked, render

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs/index.html"


class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = {}
        self.summaries = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if "id" in attributes:
            self.elements[attributes["id"]] = (tag, attributes)
        if tag == "summary":
            self.summaries += 1


class ShowcaseTest(unittest.TestCase):
    def test_price_paths_is_embedded_verbatim(self):
        html = PAGE.read_bytes()
        pages = re.findall(rb'<script id="example" type="application/json">(.*?)</script>', html)
        self.assertEqual(len(pages), 1)
        self.assertNotIn(b"<", pages[0])
        self.assertEqual(
            json.loads(pages[0]).encode(), (ROOT / "results/dependence/example.html").read_bytes()
        )
        self.assertIn(b"default-src 'none'", html)
        self.assertIn(b'sandbox="allow-scripts"', html)
        for asset in ("view.js", "math.js", "view.css"):
            self.assertIn((ROOT / "hydropower/showcase" / asset).read_bytes(), html)

    def test_direct_keyboard_path_to_results_and_period_controls(self):
        controls = Controls()
        controls.feed(PAGE.read_text(encoding="utf-8"))
        elements = controls.elements
        jump_tag, jump = elements["jump"]
        self.assertEqual(jump_tag, "a")
        self.assertEqual(jump["href"], "#" + elements["overview"][1]["aria-labelledby"])
        target_tag, target = elements[jump["href"][1:]]
        self.assertEqual(target_tag, "h2")
        self.assertEqual(target["tabindex"], "-1")
        self.assertNotIn("hidden", elements["overview"][1])
        self.assertTrue(elements["study"][1]["title"])
        self.assertEqual(elements["slider"][1]["type"], "range")
        for name in ("slider", "prev", "next"):
            self.assertTrue(elements[name][1]["aria-label"])
        self.assertEqual(controls.summaries, 2)

    def test_example_has_native_controls_and_a_text_alternative(self):
        controls = Controls()
        controls.feed((ROOT / "results/dependence/example.html").read_text(encoding="utf-8"))
        self.assertEqual(controls.summaries, 1)
        for name in ("price", "pairing"):
            self.assertEqual(controls.elements[name][1]["type"], "range")
        self.assertEqual(controls.elements["paths"][0], "tbody")
        self.assertEqual(controls.elements["flowdesc"][0], "desc")

    def test_bundled_page_matches_rebuild(self):
        with TemporaryDirectory() as tmp:
            render(ROOT, Path(tmp))
            self.assertEqual((Path(tmp) / "index.html").read_bytes(), PAGE.read_bytes())

    def test_changed_ledger_fails_before_output(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ["results/winter/diagnostics.json", "results/water/daily.csv"]:
                path = root / name
                path.parent.mkdir(parents=True)
                path.write_bytes((ROOT / name).read_bytes())
            self.assertEqual(checked(root, name), path.read_text(encoding="utf-8"))
            path.write_bytes(path.read_bytes().replace(b"fixed", b"other", 1))
            with self.assertRaisesRegex(ValueError, "results/water/daily.csv"):
                render(root, root / "build")
            self.assertFalse((root / "build").exists())
