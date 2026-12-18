"""Check what a reader gets in a fresh checkout without any price downloads."""

import json
import re
import unittest
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PublicEdition(unittest.TestCase):
    def test_relative_links_resolve_inside_project(self):
        pages = list(ROOT.glob("*.md"))
        for folder in ("docs", "demo", "results"):
            pages.extend((ROOT / folder).rglob("*.md"))
        for page in pages:
            for target in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8")):
                if target.startswith(("https://", "http://", "#")):
                    continue
                with self.subTest(page=page.name, target=target):
                    path = (page.parent / target.split("#")[0]).resolve()
                    self.assertTrue(path.is_relative_to(ROOT) and path.is_file())

    def test_frozen_sources_and_public_ledgers(self):
        for area in ("water", "winter", "dependence"):
            receipt = ROOT / "studies" / f"no3-{area}-presaved.json"
            folder = ROOT / "results" / area
            run = json.loads((folder / "run.json").read_bytes())
            self.assertEqual(sha256(receipt.read_bytes()).hexdigest(), run["opening_sha256"])
            for name, digest in json.loads(receipt.read_bytes())["source_sha256"].items():
                with self.subTest(area=area, model=name):
                    self.assertEqual(
                        sha256((ROOT / "hydropower" / name).read_bytes()).hexdigest(), digest
                    )
            for ledger in folder.glob("*.csv"):
                with self.subTest(area=area, ledger=ledger.name):
                    self.assertEqual(
                        sha256(ledger.read_bytes()).hexdigest(), run["files"][ledger.name]
                    )
