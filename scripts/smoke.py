#!/usr/bin/env python3
"""Exercise the published SDK layout after extraction into a fresh directory."""

import argparse
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from build_llvm import VERSION, host_tools
from build_support import ROOT
from target_catalog import (
    LLVM_CROSS_TARGETS,
    PROFILING_TARGETS,
    TARGETS,
    current_host,
    linux_compiler_builtins,
)


def unpack(dist, name, directory):
    with tarfile.open(dist / f"{name}.tar.xz") as package:
        package.extractall(directory, filter="data")
    return directory


def check_cross_targets(llvm, root, suffix):
    """Exercise the packaged Clang and LLD without requiring a target C sysroot."""
    source = root / "entry.c"
    source.write_text("void _start(void) {}\n")
    for name, target in LLVM_CROSS_TARGETS.items():
        subprocess.run(
            [
                llvm / "bin" / ("clang" + suffix),
                "--target=" + target["llvm_triple"],
                "-fuse-ld=lld",
                "-nostdlib",
                "-Wl,--entry=_start",
                "-Wl,--fatal-warnings",
                source,
                "-o",
                root / name,
            ],
            check=True,
        )
        print(f"{name}: compiled and linked")


def check(dist, host, root):
    triple = host["rust_target"]
    windows = host["system"] == "Windows"
    suffix = ".exe" if windows else ""
    llvm = unpack(dist, "llvm-" + triple, root / "llvm")
    lldb = unpack(dist, "lldb-" + triple, root / "lldb")
    for tool in host_tools(host["system"]):
        path = llvm / "bin" / (tool + suffix)
        if not path.is_file():
            raise FileNotFoundError(path)
    config = llvm / "bin" / ("llvm-config" + suffix)
    version = subprocess.check_output([config, "--version"], text=True).strip()
    include = Path(subprocess.check_output([config, "--includedir"], text=True).strip())
    if version != VERSION or include.resolve() != (llvm / "include").resolve():
        raise ValueError(f"Unexpected LLVM {version} headers at {include}")
    subprocess.run([llvm / "bin" / ("clang" + suffix), "--version"], check=True)
    check_cross_targets(llvm, root, suffix)
    for tool in (
        "lldb-dap",
        "lldb-argdumper",
        "debugserver" if host["system"] == "Darwin" else "lldb-server",
    ):
        path = lldb / "bin" / (tool + suffix)
        if not path.is_file():
            raise FileNotFoundError(path)
    packages = list(lldb.glob("**/lldb/__init__.py"))
    if len(packages) != 1:
        raise ValueError(f"Expected one LLDB Python package in {lldb}")
    env = dict(os.environ, PYTHONPATH=str(packages[0].parents[1]), PYTHONHOME=sys.base_prefix)
    if windows:
        env["PATH"] = os.pathsep.join([str(llvm / "bin"), sys.base_prefix, env["PATH"]])
    result = subprocess.check_output(
        [
            lldb / "bin" / ("lldb" + suffix),
            "--batch",
            "-o",
            "script import lldb; print(lldb.SBDebugger.GetVersionString())",
        ],
        env=env,
        text=True,
        timeout=60,
    )
    if not any(line.startswith("lldb version " + VERSION) for line in result.splitlines()):
        raise ValueError(f"LLDB Python failed: {result}")
    print(result)
    for target in host["targets"]:
        prefix = unpack(dist, "target-" + target, root / target)
        libraries = []
        if TARGETS[target]["os"] in ("linux", "windows"):
            libraries.append(prefix / "unwind/lib/libunwind.a")
        if builtins := linux_compiler_builtins(target):
            libraries.append(prefix / "unwind/lib" / builtins)
        if target in PROFILING_TARGETS:
            libraries.append(prefix / "profile/profile.a")
        for path in libraries:
            headers = subprocess.check_output(
                [llvm / "bin" / ("llvm-readobj" + suffix), "--file-header", path], text=True
            )
            architectures = set(re.findall(r"^Arch: (\S+)", headers, re.M))
            if architectures != {TARGETS[target]["arch"]}:
                raise ValueError(
                    f"Unexpected architectures for {target} in {path}: {architectures}"
                )
            print(f"{target}: {path.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="support smoke ") as stage:
        check(args.dist, current_host(), Path(stage))


if __name__ == "__main__":
    main()
