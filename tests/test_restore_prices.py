"""Offline tests for the optional historical price restore."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
from unittest.mock import call, patch

import restore_prices as prices


class RestoreTests(unittest.TestCase):
    def test_frozen_inputs_and_prerequisites(self):
        sizes = {"backtest": 35, "holdout": 191, "water": 478, "winter": 625, "dependence": 182}
        for study, count in sizes.items():
            files = {path for path, _, _ in prices.entries(study)}
            self.assertEqual(len(files), count, study)

    def setUp(self):
        self.https = self.enterContext(patch.object(prices, "HTTPSConnection"))
        self.sleep = self.enterContext(patch.object(prices, "sleep"))
        self.enterContext(redirect_stdout(io.StringIO()))

    def archive(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(prices, "DATA", root / "data"))
        self.source = root / "archive"
        self.folder = prices.DATA / "no5"
        self.folder.mkdir(parents=True)
        (self.source / "no5").mkdir(parents=True)
        self.manifest = self.folder / "manifest.json"
        self.items = {}
        for day, raw in [("2025-01-25", b"first\r\n"), ("2025-01-26", b"second\n")]:
            self.items[day] = {
                "url": f"https://www.hvakosterstrommen.no/api/v1/prices/2025/{day[5:]}_NO5.json",
                "sha256": sha256(raw).hexdigest(),
            }
        self.pin()

    def pin(self):
        raw = json.dumps(self.items).encode()
        self.manifest.write_bytes(raw)
        self.enterContext(patch.dict(prices.MANIFESTS, {"no5": sha256(raw).hexdigest()}))

    def test_default_is_offline_and_local_retry_skips_verified_files(self):
        self.archive()
        prices.main(["--study", "backtest"])
        self.assertEqual(list(self.folder.iterdir()), [self.manifest])
        first, second = [f"{day}_NO5.json" for day in self.items]
        archive = self.source / "no5"
        (archive / first).write_bytes(b"first\r\n")
        (archive / second).write_bytes(b"changed")
        command = ["--study", "backtest", "--from-dir", str(self.source)]
        with self.assertRaisesRegex(SystemExit, "SHA-256 mismatch"):
            prices.main(command)
        self.assertEqual((self.folder / first).read_bytes(), b"first\r\n")
        self.assertFalse((self.folder / second).exists())
        (archive / first).unlink()
        (archive / second).write_bytes(b"second\n")
        prices.main(command)
        self.assertEqual((self.folder / second).read_bytes(), b"second\n")
        (self.folder / first).write_bytes(b"existing")
        with self.assertRaisesRegex(SystemExit, "SHA-256 mismatch"):
            prices.main(["--study", "backtest", "--download"])
        self.assertEqual((self.folder / first).read_bytes(), b"existing")
        self.https.assert_not_called()

    def test_reject_changed_manifest_and_unexpected_host_before_download(self):
        self.archive()
        self.manifest.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            prices.restore("backtest", download=True)
        self.items["2025-01-26"]["url"] = "https://www.hvakosterstrommen.no.example.org/"
        self.pin()
        with self.assertRaisesRegex(ValueError, "unexpected source"):
            prices.restore("backtest", download=True)
        self.https.assert_not_called()

    def test_bounded_https_rejects_redirect_and_changed_body(self):
        self.archive()
        connection = self.https.return_value
        response = connection.getresponse.return_value
        response.status = 302
        with self.assertRaisesRegex(ValueError, "HTTP 302"):
            prices.restore("backtest", download=True)
        self.https.assert_called_once_with("www.hvakosterstrommen.no", timeout=20)
        connection.request.assert_called_once_with("GET", "/api/v1/prices/2025/01-25_NO5.json")
        response.status = 200
        response.read.side_effect = [b"first\r\n", b"changed"]
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            prices.restore("backtest", download=True)
        self.assertEqual(response.read.call_args_list, [call(65536), call(65536)])
        self.sleep.assert_called_once_with(1)
        self.assertFalse((self.folder / "2025-01-26_NO5.json").exists())
