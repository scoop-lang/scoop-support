#!/usr/bin/env python3
"""Build Scoop's host SDKs and target runtime archives for the current platform."""

import argparse
import os
import subprocess
import sys
import tarfile
from pathlib import Path

from build_support import ROOT, build_lock
from check_backend import check_codegen
from download_support import download_directory
from inputs import install_component_ld, prepare_llvm, prepare_mingw
from target_catalog import PROFILING_TARGETS, TARGETS, current_host, linux_compiler_builtins


def archive(destination, files):
    """Publish one prefix, preserving executable modes and relative links."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    staged = destination.with_suffix(".new")
    try:
        with tarfile.open(staged, "w:xz", preset=3, dereference=os.name == "nt") as package:
            for path, name in files:
                package.add(path, arcname=name)
        staged.replace(destination)
    finally:
        staged.unlink(missing_ok=True)
    print(f"Created {destination}", flush=True)


def sdk_files(source, prefix, component, system):
    yield prefix, "."
    if component == "llvm":
        notices = ["llvm", "clang", "lld"]
        if system != "Darwin":
            notices.append("libunwind")
            for path in sorted((source / "libunwind/include").glob("*.h")):
                yield path, f"share/libunwind/include/{path.name}"
        if system == "Windows":
            notices.extend(["libcxx", "libcxxabi", "compiler-rt"])
    else:
        notices = ["lldb"]
    for name in notices:
        yield source / name / "LICENSE.TXT", f"share/licenses/{name}/LICENSE.TXT"


def run(script, *arguments, env=None):
    subprocess.run(
        [sys.executable, ROOT / "scripts" / script, *map(str, arguments)], check=True, env=env
    )


def build_target(source, work, llvm, mingw, target, args):
    facts = TARGETS[target]
    output = work / "targets" / target
    common = ["--source", source, "--target", target, "--jobs", args.jobs]
    prefix = output / "unwind"
    files = []
    if facts["os"] == "windows":
        compiler = {
            "MicrosoftUcrt": llvm / "bin/clang-cl.exe",
            "LlvmMingwUcrt": mingw["ucrt"] / "bin/clang.exe",
            "LlvmMingwMsvcrt": mingw["msvcrt"] / "bin/clang.exe",
        }[facts["native_environment"]]
        unwind = "build_windows_unwind.py"
        flags = ["--cc", compiler]
    else:
        unwind = "build_llvm_unwind.py"
        flags = ["--cc", llvm / "bin/clang"]
        if facts["env"] == "musl":
            headers = args.musl_include or Path("/usr/include") / (facts["arch"] + "-linux-musl")
            flags.extend(["--musl-include", headers])
    if facts["os"] in ("linux", "windows"):
        cxx = ["--cxx", llvm / "bin/clang++"] if facts["os"] == "linux" else []
        run(
            unwind,
            *common,
            *flags,
            *cxx,
            "--build-dir",
            output / "build-unwind",
            "--prefix",
            prefix,
        )
        required = ["include/unwind.h", "lib/libunwind.a", "share/libunwind/LICENSE.TXT"]
        if builtins := linux_compiler_builtins(target):
            required.extend(["lib/" + builtins, "share/compiler-rt/LICENSE.TXT"])
        for name in required:
            if not (prefix / name).is_file():
                raise FileNotFoundError(prefix / name)
        files.append((prefix, "unwind"))
    if target in PROFILING_TARGETS:
        profile = output / "profile.a"
        run(
            "build_profile_runtime.py",
            *common,
            *flags,
            "--build-dir",
            output / "build-profile",
            "--output",
            profile,
        )
        files.extend(
            [
                (profile, "profile/profile.a"),
                (source / "compiler-rt/LICENSE.TXT", "profile/LICENSE.TXT"),
            ]
        )
    archive(args.output_dir / f"target-{target}.tar.xz", files)


def build(host, work, args):
    system = host["system"]
    triple = host["rust_target"]
    downloads = download_directory(args.download_dir)
    source = prepare_llvm(work / "inputs", downloads)
    sdk = work / "sdk"
    llvm, lldb = sdk / "llvm", sdk / "lldb"
    mingw = {}
    env = os.environ.copy()
    compilers = ["--cc", "clang", "--cxx", "clang++"]
    if system == "Windows":
        mingw["ucrt"] = prepare_mingw(downloads, work / "mingw", "ucrt")
        tools = mingw["ucrt"] / "bin"
        compilers = ["--cc", tools / "clang.exe", "--cxx", tools / "clang++.exe"]
        env["PATH"] = str(tools) + os.pathsep + env["PATH"]
    common = ["--source", source, "--jobs", args.jobs, *compilers]
    sdk_archive = args.output_dir / f"llvm-{triple}.tar.xz"
    if args.part != "libraries":
        run("build_llvm.py", *common, "--build-dir", work / "llvm", "--prefix", llvm, env=env)
        check_codegen(source, llvm)
        install_component_ld(downloads, llvm, host)
        archive(sdk_archive, sdk_files(source, llvm, "llvm", system))
    if args.part == "llvm":
        return
    if args.part == "libraries":
        # A second CI job builds LLDB with the same SDK that Scoop will consume.
        with tarfile.open(sdk_archive) as package:
            package.extractall(llvm, filter="data")
    if system == "Windows":
        mingw["msvcrt"] = prepare_mingw(downloads, work / "mingw", "msvcrt")
        env["PATH"] = str(llvm / "bin") + os.pathsep + env["PATH"]
    run(
        "build_lldb.py",
        *common,
        "--llvm-prefix",
        llvm,
        "--build-dir",
        work / "lldb",
        "--prefix",
        lldb,
        env=env,
    )
    (lldb / "python-version.txt").write_text(f"{sys.version_info.major}.{sys.version_info.minor}\n")
    archive(args.output_dir / f"lldb-{triple}.tar.xz", sdk_files(source, lldb, "lldb", system))
    for target in host["targets"]:
        build_target(source, work, llvm, mingw, target, args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, default=ROOT / "tmp")
    parser.add_argument("--download-dir", type=Path)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    parser.add_argument("--musl-include", type=Path)
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 1, 6))
    parser.add_argument("--part", choices=("all", "llvm", "libraries"), default="all")
    args = parser.parse_args()
    host = current_host()
    if not host or args.jobs < 1:
        parser.error("a supported build host and positive --jobs are required")
    work = args.work_dir.resolve()
    work.mkdir(parents=True, exist_ok=True)
    with build_lock(work / "build.lock"):
        build(host, work, args)


if __name__ == "__main__":
    main()
