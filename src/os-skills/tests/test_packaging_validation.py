# SPDX-License-Identifier: Apache-2.0
"""Regression tests for packaging manifest and catalog validation."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging"))

from cosh_manifests import sync_manifests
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
        for header in ("[adapters]", "[[adapters.extra]]", "[adapters.foo]", "[adapters] # comment", "[[adapters.extra]] # comment", "[adapters.foo] # comment", '[adapters."foo#bar"]', '[adapters."foo]bar"] # comment', '["adapt\\u0065rs"]', '[["adapt\\u0065rs".openclaw.skills]]', '["adapt\\U00000065rs"]'):
            with self.subTest(header=header), self.assertRaisesRegex(
                ValueError, "unsupported OS Skills adapter declaration"
            ):
                release_manifest('[component]\nname = "os-skills"\n' + header + '\nskills = []\n', released)

    def test_release_manifest_ignores_table_headers_inside_multiline_strings(self) -> None:
        released = [Path("devops/released")]
        for delimiter in ('"""', "'''"):
            with self.subTest(delimiter=delimiter):
                manifest = (
                    '[component]\nname = "os-skills"\nversion = "1.0.0"\n'
                    '[metadata]\ndescription = ' + delimiter + '\n'
                    '[adapters.foo]\n'
                    '[[adapters.openclaw.skills]]\n'
                    'name = "incubating"\n'
                    'source = "{datadir}/skills/incubating/"\n'
                    + delimiter + '\n'
                    '[[adapters]]\nframework = "openclaw"\n'
                    '[[adapters.openclaw.skills]]\nname = "released"\n'
                    'source = "{datadir}/skills/released/"\n'
                    '[[adapters.openclaw.skills]]\nname = "incubating"\n'
                    'source = "{datadir}/skills/incubating/"\n'
                )
                filtered = release_manifest(manifest, released)
                self.assertIn("[adapters.foo]", filtered)
                self.assertIn('name = "released"', filtered)
                self.assertEqual(filtered.count('source = "{datadir}/skills/incubating/"'), 1)

    def test_release_manifest_preserves_unrelated_top_level_keys(self) -> None:
        released = [Path("devops/released")]
        manifest = (
            'metadata.skills = ["alpha"]\n'
            'metadata.adapters = ["beta"]\n'
            'description = """\nskills = []\n"""\n'
            'matrix = [\n  ["adapters"]\n]\n'
            '[component]\nname = "os-skills"\nversion = "1.0.0"\n'
        )
        filtered = release_manifest(manifest, released)
        for expected in ('metadata.skills = ["alpha"]', 'metadata.adapters = ["beta"]', 'skills = []', '["adapters"]'):
            self.assertIn(expected, filtered)

    def test_release_manifest_rejects_top_level_adapter_keys(self) -> None:
        released = [Path("devops/released")]
        for key in ('skills = []', '"skills" = []', 'skills.openclaw = []', 'adapters = []', '"adapt\\u0065rs" = []'):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "unsupported top-level OS Skills adapter declaration"):
                release_manifest(key + '\n[component]\nname = "os-skills"\n', released)

    def _source(self, root: Path, root_manifest: str, category_manifest: str = '{"skills": []}\n') -> None:
        (root / "packaging").mkdir()
        (root / "packaging/released-skills.txt").write_text("devops/released\n", encoding="utf-8")
        skill = root / "devops/released/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("# Released\n", encoding="utf-8")
        (root / "cosh-extension.json").write_text(root_manifest, encoding="utf-8")
        (root / "devops/cosh-extension.json").write_text(category_manifest, encoding="utf-8")

    def test_cosh_manifests_rejects_duplicate_keys_before_rewrite(self) -> None:
        for label, duplicate in (
            ("top", '{"name": "a", "name": "b", "skills": []}\n'),
            ("escaped", '{"na\\u006de": "a", "name": "b", "skills": []}\n'),
            ("nested", '{"outer": {"x": 1, "x": 2}, "skills": []}\n'),
            ("array", '{"items": [{"x": 1, "x": 2}], "skills": []}\n'),
        ):
            with self.subTest(case=label), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                self._source(root, duplicate)
                with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                    sync_manifests(root, write=True)
                self.assertEqual((root / "cosh-extension.json").read_text(encoding="utf-8"), duplicate)
                self.assertEqual((root / "devops/cosh-extension.json").read_text(encoding="utf-8"), '{"skills": []}\n')

    def test_cosh_manifests_rewrites_valid_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._source(root, '{"name": "fixture", "skills": []}\n')
            changed = sync_manifests(root, write=True)
            self.assertEqual(len(changed), 2)
            self.assertEqual(json.loads((root / "cosh-extension.json").read_text(encoding="utf-8"))["skills"], ["devops/released"])
            self.assertEqual(json.loads((root / "devops/cosh-extension.json").read_text(encoding="utf-8"))["skills"], ["released"])


if __name__ == "__main__":
    unittest.main()
