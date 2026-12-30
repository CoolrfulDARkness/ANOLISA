"""Guard tests for os-skills Makefile root paths and install receipts."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MakefileGuardTests(unittest.TestCase):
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
        shutil.copyfile(ROOT / "packaging/release_catalog.py", packaging / "release_catalog.py")
        self.catalog = packaging / "released-skills.txt"
        self.catalog.write_text("category/example\n")
        skill = self.source / "category/example"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: example\n---\nExample\n")
        self.home = self.root / "home"
        self.home.mkdir()
        self.stage = self.root / "stage"
        self.tools = self.root / "bin"
        self.tools.mkdir()

    def make(self, target: str = "install", *, uid: int = 0, destdir: str | Path | None = None, **variables: object):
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
        (self.tools / "id").write_text(f"#!/bin/sh\nprintf '%s\\n' '{uid}'\n")
        (self.tools / "id").chmod(0o755)
        args = [
            "make",
            "--no-print-directory",
            target,
            f"DESTDIR={self.stage if destdir is None else destdir}",
        ]
        args += [f"{name}={value}" for name, value in variables.items()]
        return subprocess.run(
            args,
            cwd=self.source,
            env=env,
            text=True,
            capture_output=True,
        )

    def installed(self, absolute: str | Path) -> Path:
        return self.stage / str(absolute).lstrip("/")

    def manifest(self) -> Path:
        return self.installed("/usr/local/share/anolisa/components/os-skills/install-manifest")

    def install_default(self) -> None:
        result = self.make()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_check_layout_rejects_root_and_repeated_slash_roots(self) -> None:
        cases = (
            ({"destdir": "/"}, "DESTDIR must be a package root other than /"),
            ({"destdir": "//"}, "DESTDIR must be a package root other than /"),
            ({"destdir": "///"}, "DESTDIR must be a package root other than /"),
            ({"PREFIX": "/"}, "Installation path must not be the filesystem root: /"),
            ({"PREFIX": "//"}, "Installation path must not be the filesystem root: //"),
            ({"DATADIR": "/"}, "Installation path must not be the filesystem root: /"),
            ({"SKILLS_DIR": "/"}, "Installation path must not be the filesystem root: /"),
            ({"SKILLS_DIR": "//"}, "Installation path must not be the filesystem root: /"),
            ({"COMPONENT_DIR": "/"}, "Installation path must not be the filesystem root: /"),
            ({"MANIFEST": "/"}, "Installation path must not be the filesystem root: /"),
        )
        for variables, message in cases:
            with self.subTest(variables=variables):
                result = self.make("check-layout", **variables)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(message, result.stderr)

    def test_check_layout_accepts_staged_and_prefixed_paths(self) -> None:
        result = self.make("check-layout")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = self.make(
            "check-layout",
            PREFIX="/opt/os-skills",
            DATADIR="/opt/os-skills/share",
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = self.make("check-layout", SKILLS_DIR="/tmp/example skills")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_install_refuses_a_symlinked_receipt(self) -> None:
        receipts = self.stage / "receipts"
        receipts.mkdir(parents=True)
        external = self.root / "external-receipt"
        external.write_text("# skills_dir=/opt/other\nexample\n")
        link = receipts / "install-manifest"
        link.symlink_to(external)
        result = self.make(MANIFEST="/receipts/install-manifest", SKILLS_DIR="/opt/skills")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must be a regular file, not a symlink", result.stderr)
        self.assertTrue(link.is_symlink())
        self.assertEqual(external.read_text(), "# skills_dir=/opt/other\nexample\n")
        self.assertFalse(self.installed("/opt/skills").exists())

    def test_install_refuses_a_dangling_symlinked_receipt(self) -> None:
        receipts = self.stage / "receipts"
        receipts.mkdir(parents=True)
        link = receipts / "install-manifest"
        link.symlink_to(self.root / "missing-receipt")
        result = self.make(MANIFEST="/receipts/install-manifest", SKILLS_DIR="/opt/skills")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must be a regular file, not a symlink", result.stderr)
        self.assertTrue(link.is_symlink())
        self.assertFalse(self.installed("/opt/skills").exists())

    def test_uninstall_refuses_a_symlinked_receipt(self) -> None:
        self.install_default()
        manifest = self.manifest()
        external = self.root / "external-receipt"
        shutil.move(manifest, external)
        manifest.symlink_to(external)
        result = self.make("uninstall")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must be a regular file, not a symlink", result.stderr)
        self.assertTrue((self.installed("/usr/local/share/anolisa/skills") / "example").is_dir())
        self.assertTrue(external.is_file())
        self.assertTrue(manifest.is_symlink())

    def test_uninstall_removes_an_unterminated_final_entry(self) -> None:
        self.install_default()
        manifest = self.manifest()
        content = manifest.read_text()
        self.assertTrue(content.endswith("\n"))
        manifest.write_text(content.rstrip("\n"))
        result = self.make("uninstall")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.installed("/usr/local/share/anolisa/skills") / "example").exists())

    def test_uninstall_rejects_an_unterminated_invalid_final_entry(self) -> None:
        self.install_default()
        manifest = self.manifest()
        manifest.write_text(manifest.read_text() + "my+skill")
        result = self.make("uninstall")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unreadable receipt entry", result.stderr)
        self.assertTrue((self.installed("/usr/local/share/anolisa/skills") / "example").is_dir())


if __name__ == "__main__":
    unittest.main()
