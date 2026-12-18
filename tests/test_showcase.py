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
        self.tabs = []
        self.panels = {}

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if attributes.get("role") == "tab":
            self.tabs.append(attributes)
        if attributes.get("role") == "tabpanel":
            self.panels[attributes["id"]] = attributes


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
        for asset in ("view.js", "math.js", "tabs.js", "view.css"):
            self.assertIn((ROOT / "hydropower/showcase" / asset).read_bytes(), html)

    def test_one_selected_tab_with_reciprocal_panel_labels(self):
        controls = Controls()
        controls.feed(PAGE.read_text(encoding="utf-8"))
        self.assertEqual([t["aria-controls"] for t in controls.tabs], ["overview", "pairing"])
        self.assertEqual(set(controls.panels), {"overview", "pairing"})
        for tab in controls.tabs:
            panel = controls.panels[tab["aria-controls"]]
            active = panel["id"] == "overview"
            self.assertEqual(panel["aria-labelledby"], tab["id"])
            self.assertEqual("hidden" not in panel, active)
            self.assertEqual(tab["aria-selected"], "true" if active else "false")
            self.assertEqual(tab.get("tabindex", "0"), "0" if active else "-1")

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
