#!/usr/bin/env python3
"""Regression tests for verify-env.sh GCC plugin, kernel header, and TMPDIR edge cases."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

VERIFY_ENV_SH = (
    Path(__file__).resolve().parents[1]
    / "devops"
    / "kernel-dev"
    / "scripts"
    / "verify-env.sh"
)

KERNEL_VER = "6.6.102-5.3.1.alnx4.x86_64"
REAL_TOOLS = ("grep", "cut", "head", "readlink", "ls", "wc", "mktemp", "cat", "rm")


def _write_exec(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")
    path.chmod(0o755)


def _run_verify_env(
    root: Path,
    bash: str,
    *,
    gcc_plugin_output: str = "",
    gcc_plugin_status: int = 0,
    create_cwd_plugin_dir: bool = False,
    headers_mode: str = "valid",
    tmpdir_name: str = "tmp",
    use_real_make: bool = False,
) -> tuple[subprocess.CompletedProcess[str], Path]:
    bindir = root / "bin"
    bindir.mkdir()

    gcc_plugin_dir = root / "gcc-plugin"
    gcc_plugin_dir.mkdir()
    plugin_out = gcc_plugin_output if gcc_plugin_output != "" else str(gcc_plugin_dir)

    make_log = root / "make-args.log"

    if use_real_make:
        real_make = shutil.which("make")
        assert real_make is not None
        # Wrap real make so `make --version` passes, outer `make -s` executes the
        # generated Makefile, and inner `make -C <KERNEL_DIR> M=<PWD> modules`
        # records its exact argv and produces `test_module.ko` only if `M=` is a
        # single intact directory argument matching PWD.
        make_body = (
            "#!/bin/sh\n"
            'if [ "$1" = "--version" ]; then\n'
            '  echo "GNU Make 4.3"\n'
            "  exit 0\n"
            "fi\n"
            'if [ "$1" = "-C" ]; then\n'
            f'  printf "%s\\n" "$@" > "{make_log}"\n'
            '  if [ "$#" -ne 4 ] || [ "$4" != "modules" ]; then\n'
            '    echo "unexpected kbuild argv: $*" >&2\n'
            "    exit 1\n"
            "  fi\n"
            '  case "$3" in\n'
            "    M=*)\n"
            '      mdir="${3#M=}"\n'
            '      if [ ! -d "$mdir" ]; then\n'
            '        echo "M dir does not exist: $mdir" >&2\n'
            "        exit 1\n"
            "      fi\n"
            '      : > "$mdir/test_module.ko"\n'
            "      exit 0\n"
            "      ;;\n"
            "    *)\n"
            '      echo "missing M= arg: $3" >&2\n'
            "      exit 1\n"
            "      ;;\n"
            "  esac\n"
            "fi\n"
            f'exec "{real_make}" "$@"\n'
        )
    else:
        make_body = (
            "#!/bin/sh\n"
            'if [ "$1" = "--version" ]; then\n'
            '  echo "GNU Make 4.3"\n'
            "  exit 0\n"
            "fi\n"
            ": > test_module.ko\n"
            "exit 0\n"
        )

    stubs = {
        "uname": (
            "#!/bin/sh\n"
            'case "$1" in\n'
            "  -m) echo x86_64 ;;\n"
            f"  -r) echo {KERNEL_VER} ;;\n"
            "  *)  echo Linux ;;\n"
            "esac\n"
        ),
        "rpm": '#!/bin/sh\necho "1.0.0"\nexit 0\n',
        "gcc": (
            "#!/bin/sh\n"
            'if [ "$1" = "-print-file-name=plugin" ]; then\n'
            f'  printf "%s\\n" "{plugin_out}"\n'
            f"  exit {gcc_plugin_status}\n"
            "fi\n"
            'echo "gcc (GCC) 12.3.1"\n'
        ),
        "cc": "#!/bin/sh\nexit 0\n",
        "make": make_body,
        "kmod": '#!/bin/sh\necho "kmod version 28"\n',
        "git": '#!/bin/sh\necho "git version 2.43.0"\n',
        "ccache": '#!/bin/sh\necho "ccache version 4.9"\n',
    }
    for name, body in stubs.items():
        _write_exec(bindir / name, body)

    for tool in REAL_TOOLS:
        real = shutil.which(tool)
        if real:
            os.symlink(real, bindir / tool)
    if use_real_make:
        for extra in ("sh", "pwd"):
            real = shutil.which(extra)
            if real and not (bindir / extra).exists():
                os.symlink(real, bindir / extra)

    etc = root / "etc"
    etc.mkdir()
    (etc / "os-release").write_text(
        'NAME="Alibaba Cloud Linux"\n'
        'ID="alinux"\n'
        'PRETTY_NAME="Alibaba Cloud Linux (alinux) 4.0"\n'
        'VERSION_ID="4.0"\n',
        encoding="utf-8",
    )

    headers = root / "usr" / "include" / "linux"
    headers.mkdir(parents=True)
    if headers_mode == "valid":
        (headers / "version.h").write_text("#define LINUX_VERSION_CODE 0\n", encoding="utf-8")
    elif headers_mode == "dangling_symlink":
        (headers / "version.h").symlink_to(root / "nonexistent-version.h")
    elif headers_mode == "directory_only":
        (headers / "fake.h").mkdir()
    elif headers_mode == "mixed":
        (headers / "version.h").write_text("#define LINUX_VERSION_CODE 0\n", encoding="utf-8")
        (headers / "broken.h").symlink_to(root / "missing.h")
        (headers / "dir.h").mkdir()
    else:
        raise ValueError(f"unsupported headers_mode: {headers_mode}")

    build_dir = root / "lib" / "modules" / KERNEL_VER / "build"
    build_dir.parent.mkdir(parents=True)
    target = root / "usr" / "src" / "kernels" / KERNEL_VER
    target.mkdir(parents=True)
    (target / "Makefile").write_text("# stub kbuild\n", encoding="utf-8")
    (target / "Module.symvers").write_text("", encoding="utf-8")
    build_dir.symlink_to(target, target_is_directory=True)

    workdir = root / "work"
    workdir.mkdir()
    if create_cwd_plugin_dir:
        (workdir / "plugin").mkdir()

    tmpdir = root / tmpdir_name
    tmpdir.mkdir(parents=True)

    source = VERIFY_ENV_SH.read_text(encoding="utf-8")
    source = source.replace("/etc/os-release", str(root / "etc" / "os-release"))
    source = source.replace("/lib/modules/", str(root / "lib" / "modules") + os.sep)
    source = source.replace("/usr/include/linux", str(root / "usr" / "include" / "linux"))
    script = root / "verify-env-under-test.sh"
    _write_exec(script, source)

    env = {
        "PATH": str(bindir),
        "HOME": str(root),
        "TMPDIR": str(tmpdir),
        "LC_ALL": "C",
        "TERM": "dumb",
    }
    proc = subprocess.run(
        [bash, str(script)],
        cwd=str(workdir),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=60,
    )
    return proc, make_log


class TestKernelDevVerifyEnvEdgeCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not VERIFY_ENV_SH.is_file():
            raise unittest.SkipTest(f"missing script: {VERIFY_ENV_SH}")
        missing = [t for t in REAL_TOOLS if not shutil.which(t)]
        if missing:
            raise unittest.SkipTest(f"missing host tools: {', '.join(missing)}")
        cls.bash = shutil.which("bash")
        if not cls.bash:
            raise unittest.SkipTest("bash not available")

    def test_relative_gcc_plugin_output_does_not_match_cwd_plugin_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc, _ = _run_verify_env(
                Path(tmp).resolve(),
                self.bash,
                gcc_plugin_output="plugin",
                gcc_plugin_status=0,
                create_cwd_plugin_dir=True,
            )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("GCC plugins not found (optional)", proc.stdout)
        self.assertNotIn("GCC plugins available", proc.stdout)

    def test_failed_gcc_plugin_probe_warns_even_when_path_is_printed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            proc, _ = _run_verify_env(
                root,
                self.bash,
                gcc_plugin_output=str(root / "gcc-plugin"),
                gcc_plugin_status=1,
            )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("GCC plugins not found (optional)", proc.stdout)
        self.assertNotIn("GCC plugins available", proc.stdout)

    def test_dangling_header_symlink_and_dot_h_directory_do_not_pass_step7(self) -> None:
        for mode in ("dangling_symlink", "directory_only"):
            with self.subTest(headers_mode=mode):
                with tempfile.TemporaryDirectory() as tmp:
                    proc, _ = _run_verify_env(
                        Path(tmp).resolve(),
                        self.bash,
                        headers_mode=mode,
                    )
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn("Kernel headers not found", proc.stdout)
                self.assertNotIn("Kernel headers installed", proc.stdout)

    def test_mixed_headers_counts_only_regular_header_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc, _ = _run_verify_env(
                Path(tmp).resolve(),
                self.bash,
                headers_mode="mixed",
            )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("Kernel headers installed (1 files)", proc.stdout)

    @unittest.skipIf(shutil.which("make") is None, "make is required")
    def test_tmpdir_with_spaces_quotes_makefile_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc, make_log = _run_verify_env(
                Path(tmp).resolve(),
                self.bash,
                tmpdir_name="tmp with spaces",
                use_real_make=True,
            )
            args = make_log.read_text(encoding="utf-8").splitlines() if make_log.exists() else []
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("Test module compiled successfully", proc.stdout)
        self.assertEqual(len(args), 4, f"unexpected make args: {args!r}")
        self.assertEqual(args[0], "-C")
        self.assertTrue(args[2].startswith("M="), args)
        self.assertIn("tmp with spaces", args[2])
        self.assertEqual(args[3], "modules")


if __name__ == "__main__":
    unittest.main(verbosity=2)
