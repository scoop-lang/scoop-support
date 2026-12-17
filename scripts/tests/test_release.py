"""Check the support archive layout and platform selection used for publication."""

import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build_release import archive, sdk_files
from target_catalog import HOSTS, PROFILING_TARGETS, TARGETS, linux_compiler_builtins


class ReleaseTests(unittest.TestCase):
    def test_release_targets_have_exactly_one_producer(self):
        producers = [h for h in HOSTS if "runner" in h]
        targets = [name for h in producers for name in h["targets"]]
        self.assertCountEqual(targets, list(TARGETS))
        for name in targets:
            facts = TARGETS[name]
            self.assertEqual(
                name in PROFILING_TARGETS,
                not (facts["os"] == "linux" and facts["arch"] == "aarch64"),
            )
            self.assertEqual(
                bool(linux_compiler_builtins(name)), name == "aarch64-unknown-linux-musl"
            )

    def test_sdk_archives_ship_required_notices_and_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            prefix = root / "installed"
            (prefix / "bin").mkdir(parents=True)
            (prefix / "bin/clang").write_bytes(b"driver")
            (prefix / "bin/clang").chmod(0o755)
            if os.name != "nt":
                (prefix / "bin/clang++").symlink_to("clang")
            for name in (
                "llvm",
                "clang",
                "lld",
                "lldb",
                "libcxx",
                "libcxxabi",
                "libunwind",
                "compiler-rt",
            ):
                (source / name).mkdir(parents=True)
                (source / name / "LICENSE.TXT").write_text(name)
            headers = source / "libunwind/include"
            headers.mkdir()
            (headers / "unwind.h").write_text("declarations")
            for system in ("Linux", "Windows", "Darwin"):
                for sdk in ("llvm", "lldb"):
                    output = root / f"{system}-{sdk}"
                    dest = output.with_suffix(".tar.xz")
                    archive(dest, sdk_files(source, prefix, sdk, system))
                    with tarfile.open(dest) as package:
                        package.extractall(output, filter="data")
                    notices = {file.parent.name for file in output.rglob("LICENSE.TXT")}
                    self.assertIn(sdk, notices)
                    self.assertEqual("libcxx" in notices, system == "Windows" and sdk == "llvm")
                    self.assertEqual(
                        (output / "share/libunwind/include/unwind.h").exists(),
                        system != "Darwin" and sdk == "llvm",
                    )
                    if os.name != "nt":
                        self.assertEqual((output / "bin/clang++").readlink(), Path("clang"))
                        self.assertTrue(os.access(output / "bin/clang++", os.X_OK))

    def test_incomplete_archive_does_not_replace_a_completed_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "target.tar.xz"
            library = root / "profile.a"
            library.write_bytes(b"profile")
            archive(output, [(library, "profile/profile.a")])
            previous = output.read_bytes()
            with self.assertRaises(FileNotFoundError):
                archive(
                    output,
                    [(library, "profile/profile.a"), (root / "missing", "profile/LICENSE.TXT")],
                )
            self.assertEqual(output.read_bytes(), previous)
            self.assertFalse(output.with_suffix(".new").exists())
