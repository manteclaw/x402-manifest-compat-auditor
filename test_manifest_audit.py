#!/usr/bin/env python3
"""Self-test for manifest-audit.py, run against the bundled fixtures.

    python3 test_manifest_audit.py
"""
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("manifest_audit", HERE / "manifest-audit.py")
ma = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ma)

FIX = HERE / "fixtures"


def load(name):
    return json.loads((FIX / name).read_text())


class ExtractTests(unittest.TestCase):
    def test_v1_shape(self):
        urls, v1, v2, trunc = ma.extract_endpoints(load("manifest-v1.json"))
        self.assertEqual(len(urls), 3)
        self.assertEqual((v1, v2), (3, 0))
        self.assertEqual(trunc, [])

    def test_v2_shape(self):
        # The production failure: a v1-only reader extracts 0 here.
        urls, v1, v2, trunc = ma.extract_endpoints(load("manifest-v2.json"))
        self.assertEqual(len(urls), 3)
        self.assertEqual((v1, v2), (0, 3))
        self.assertEqual(trunc, [])

    def test_truncated_route_flagged(self):
        urls, v1, v2, trunc = ma.extract_endpoints(load("manifest-truncated.json"))
        self.assertEqual(len(urls), 2)
        self.assertEqual(trunc, ["https://api.example.com/chain/block/:"])

    def test_full_template_not_flagged(self):
        self.assertFalse(ma._is_truncated(
            "https://api.example.com/token/:address/balance", {}))


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(HERE / "manifest-audit.py"), *args],
            capture_output=True, text=True, timeout=60)

    def test_good_manifests_pass(self):
        r = self.run_cli(str(FIX / "manifest-v1.json"), str(FIX / "manifest-v2.json"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_empty_manifest_fails_loudly(self):
        r = self.run_cli(str(FIX / "manifest-empty.json"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("0 endpoints extracted", r.stdout)

    def test_truncated_fails_unless_allowed(self):
        r = self.run_cli(str(FIX / "manifest-truncated.json"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("TRUNCATED", r.stdout)
        r2 = self.run_cli("--allow-truncated", str(FIX / "manifest-truncated.json"))
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
