# SPDX-License-Identifier: Apache-2.0
"""Regression tests for packaging manifest and catalog validation."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging"))

from release_catalog import release_manifest


class PackagingValidationTests(unittest.TestCase):
    def test_release_manifest_preserves_unrelated_tables(self) -> None:
        released = [Path("devops/released")]
        manifest = (
            'manifest_version = 2\n'
            '[component]\nname = "os-skills"\nversion = "1.0.0"\n'
            '[metadata]\nskills = ["alpha"]\n'
            '[my-adapters]\nskills = ["beta"]\n'
            '[foo.adapters]\nskills = ["gamma"]\n'
            '[[adapters]]\nframework = "hermes"\n'
            '[[adapters.hermes.skills]]\nname = "released"\n'
            'source = "{datadir}/skills/released/"\n'
            '[[adapters.hermes.skills]]\nname = "incubating"\n'
            'source = "{datadir}/skills/incubating/"\n'
        )
        filtered = release_manifest(manifest, released)
        for expected in ("[metadata]", 'skills = ["alpha"]', "[my-adapters]", 'skills = ["beta"]', "[foo.adapters]", 'skills = ["gamma"]', 'name = "released"'):
            self.assertIn(expected, filtered)
        self.assertNotIn("incubating", filtered)

    def test_release_manifest_rejects_adapter_namespace_headers(self) -> None:
        released = [Path("devops/released")]
        for header in (
            "[adapters]",
            "[[adapters.extra]]",
            "[adapters.foo]",
            "[adapters] # comment",
            "[[adapters.extra]] # comment",
            "[adapters.foo] # comment",
            '[adapters."foo#bar"]',
            '[adapters."foo]bar"] # comment',
        ):
            with self.subTest(header=header), self.assertRaisesRegex(
                ValueError, "unsupported OS Skills adapter declaration"
            ):
                release_manifest('[component]\nname = "os-skills"\n' + header + '\nskills = []\n', released)

    def test_release_manifest_rejects_top_level_skills_key(self) -> None:
        released = [Path("devops/released")]
        with self.assertRaisesRegex(ValueError, "unsupported top-level OS Skills adapter declaration"):
            release_manifest('skills = []\n[component]\nname = "os-skills"\n', released)


if __name__ == "__main__":
    unittest.main()
