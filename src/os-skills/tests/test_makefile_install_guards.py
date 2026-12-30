"""Check that os-skills install and layout guards fail closed."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAKE = shutil.which("make")


@unittest.skipUnless(os.name == "posix" and MAKE, "requires POSIX make")
class MakefileInstallGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "source"
        self.source.mkdir()
        shutil.copyfile(ROOT / "Makefile", self.source / "Makefile")
        (self.source / "component.toml").write_text('[component]\nname = "os-skills"\n')
        packaging = self.source / "packaging"
        packaging.mkdir()
        shutil.copyfile(
            ROOT / "packaging/release_catalog.py",
            packaging / "release_catalog.py",
        )
        self.catalog = packaging / "released-skills.txt"
        self.add_skill("example")
        self.home = self.root / "home"
        self.home.mkdir()
        self.stage = self.root / "stage"
        self.tools = self.root / "bin"
        self.tools.mkdir()
        self.real_cat = shutil.which("cat")
        self.assertIsNotNone(self.real_cat)
        (self.tools / "id").write_text("#!/bin/sh\nprintf '%s\\n' '0'\n")
        (self.tools / "id").chmod(0o755)

    def add_skill(self, name: str) -> None:
        skill = self.source / "category" / name
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(f"---\nname: {name}\n---\n{name}\n")
        names = sorted(
            entry.parent.name
            for entry in (self.source / "category").glob("*/SKILL.md")
        )
        self.catalog.write_text("".join(f"category/{item}\n" for item in names))

    def make(self, target: str = "install", **variables: object) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        for name in (
            "HOME",
            "INSTALL_PROFILE",
            "PREFIX",
            "AWPRJ",
            "DESTDIR",
            "DATADIR",
            "SKILLS_DIR",
            "COMPONENT_DIR",
            "MANIFEST",
            "REPLACE_UNOWNED",
            "XDG_DATA_HOME",
            "MAKEFLAGS",
            "MFLAGS",
        ):
            env.pop(name, None)
        env["HOME"] = str(self.home)
        env["PATH"] = str(self.tools) + os.pathsep + env["PATH"]
        return subprocess.run(
            [
                MAKE,
                "--no-print-directory",
                target,
                f"DESTDIR={self.stage}",
            ]
            + [f"{name}={value}" for name, value in variables.items()],
            cwd=self.source,
            env=env,
            text=True,
            capture_output=True,
        )

    def installed(self, absolute: str | Path) -> Path:
        return self.stage / str(absolute).lstrip("/")

    def manifest(self) -> Path:
        return self.installed(
            "/usr/local/share/anolisa/components/os-skills/install-manifest"
        )

    def skills_dir(self) -> Path:
        return self.installed("/usr/local/share/anolisa/skills")

    def test_unreadable_previous_receipt_aborts_install_and_keeps_entries(self) -> None:
        first = self.make()
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        recorded = self.manifest().read_text()
        self.assertIn("example", recorded)
        self.add_skill("second")
        (self.tools / "cat").write_text(
            "#!/bin/sh\n"
            'for arg in "$@"; do\n'
            '  case "$arg" in */install-manifest) echo "cat: read error" >&2; exit 1;; esac\n'
            "done\n"
            f'exec "{self.real_cat}" "$@"\n'
        )
        (self.tools / "cat").chmod(0o755)
        result = self.make()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("install failed", result.stderr)
        self.assertEqual(self.manifest().read_text(), recorded)
        self.assertEqual(
            sorted(entry.name for entry in self.skills_dir().iterdir()),
            ["example"],
        )
        self.assertEqual(
            (self.skills_dir() / "example/SKILL.md").read_text(),
            "---\nname: example\n---\nexample\n",
        )
        self.assert_no_staging_leftovers()

    def test_failed_receipt_merge_keeps_previous_entries(self) -> None:
        first = self.make()
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        recorded = self.manifest().read_text()
        self.add_skill("second")
        (self.tools / "sort").write_text(
            "#!/bin/sh\n"
            'echo "sort: read error" >&2\n'
            "exit 1\n"
        )
        (self.tools / "sort").chmod(0o755)
        result = self.make()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("install failed", result.stderr)
        self.assertEqual(self.manifest().read_text(), recorded)
        self.assertEqual(
            sorted(entry.name for entry in self.skills_dir().iterdir()),
            ["example"],
        )
        self.assert_no_staging_leftovers()

    def assert_no_staging_leftovers(self) -> None:
        self.assertEqual(
            [
                entry.name
                for entry in self.skills_dir().iterdir()
                if entry.name.startswith(".os-skills.")
            ],
            [],
        )

    def test_root_aliases_are_rejected_before_install(self) -> None:
        for variable, value in (
            ("DESTDIR", "//"),
            ("DESTDIR", "///"),
            ("PREFIX", "/"),
            ("DATADIR", "/"),
            ("SKILLS_DIR", "/"),
            ("COMPONENT_DIR", "/"),
            ("MANIFEST", "/"),
        ):
            with self.subTest(variable=variable, value=value):
                result = self.make(
                    "check-layout",
                    INSTALL_PROFILE="system",
                    **{variable: value},
                )
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("must not resolve to /", result.stderr)

    def test_valid_staging_layout_is_accepted(self) -> None:
        for variables in (
            {"INSTALL_PROFILE": "system"},
            {"INSTALL_PROFILE": "system", "PREFIX": ""},
            {"INSTALL_PROFILE": "system", "SKILLS_DIR": "/opt/os-skills/skills"},
        ):
            with self.subTest(**variables):
                result = self.make("check-layout", **variables)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
