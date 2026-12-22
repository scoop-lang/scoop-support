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
from check_backend import check_native_pdb
from download_support import download_directory
from inputs import wasi_test_sdk
from target_catalog import (
    LLVM_CROSS_TARGETS,
    PROFILING_TARGETS,
    RELEASE,
    TARGETS,
    current_host,
    linux_compiler_builtins,
)


def unpack(dist, name, directory):
    with tarfile.open(dist / f"{name}.tar.xz") as package:
        package.extractall(directory, filter="data")
    return directory


def check_cross_targets(llvm, root, suffix):
    tools = llvm / "bin"
    clang = tools / ("clang" + suffix)
    component_ld = tools / ("wasm-component-ld" + suffix)
    version = subprocess.check_output([component_ld, "--version"], text=True).strip()
    if version != "wasm-component-ld " + RELEASE["component_ld"]:
        raise ValueError(f"unexpected component linker {version}")
    sdk = wasi_test_sdk(download_directory(), root)
    source = root / "entry.c"
    for name, target in LLVM_CROSS_TARGETS.items():
        output = root / name
        args = [clang, "--target=" + target["llvm_triple"], "-Wl,--fatal-warnings"]
        arm = target["arch"] == "armv7"
        if arm:
            source.write_text("double f(double x) { return x+1; } void _start(void) {}\n")
            args.extend(
                [
                    "-ffreestanding",
                    "-mfpu=vfpv3-d16",
                    "-mfloat-abi=hard",
                    "-march=armv7-a",
                    "-nostdlib",
                    "-Wl,--entry=_start",
                    "--ld-path=" + str(tools / ("ld.lld" + suffix)),
                ]
            )
        else:
            source.write_text('#include <stdio.h>\nint main(void) { return puts("Scoop") < 0; }\n')
            args.extend(
                [
                    "--sysroot=" + str(sdk / "share/wasi-sysroot"),
                    "-resource-dir=" + str(sdk / "lib/clang" / VERSION.split(".")[0]),
                ]
            )
        subprocess.run([*args, source, "-o", output], check=True)
        data = output.read_bytes()
        if arm:
            if (
                data[:6] != b"\x7fELF\x01\x01"
                or data[18:20] != b"\x28\x00"
                or int.from_bytes(data[36:40], "little") & 0xFF000400 != 0x05000400
            ):
                raise ValueError(f"expected ELF32 ARM EABI5 hard float for {name}")
        elif name.endswith("p1"):
            if data[:8] != b"\0asm\x01\0\0\0" or b"_start" not in data:
                raise ValueError(f"missing WASI core command for {name}")
        elif data[:8] != b"\0asm\x0d\0\x01\0" or f"wasi:cli/run@0.{name[-1]}.".encode() not in data:
            raise ValueError(f"wrong component command for {name}")
        print(f"{name}: compiled and linked")

    source.write_text('int table __attribute__((section(".table"))) = 1; void _start(void) {}\n')
    layout = root / "layout.ld"
    layout.write_text("SECTIONS { .ro (READONLY) : { *(.table) } }\n")
    obj = root / "table.o"
    elf = root / "table.elf"
    subprocess.run([clang, "--target=x86_64-linux-musl", "-c", source, "-o", obj], check=True)
    subprocess.run(
        [tools / ("ld.lld" + suffix), "-static", "-T", layout, obj, "-o", elf], check=True
    )
    sections = subprocess.check_output(
        [tools / ("llvm-readobj" + suffix), "--sections", elf], text=True
    )
    table = next(part for part in sections.split("Section {") if "Name: .ro " in part)
    if "SHF_WRITE" in table or "SHF_ALLOC" not in table:
        raise ValueError("static ELF metadata must be read-only")

    source.write_text("_Thread_local int counter; int read_counter(void) {return counter;}\n")
    for triple in ("aarch64-unknown-linux-gnu", "aarch64-unknown-linux-ohos"):
        obj = root / (triple + ".o")
        subprocess.run(
            [
                clang,
                "--target=" + triple,
                "-g",
                "-fPIC",
                "-fno-emulated-tls",
                "-mllvm",
                "-aarch64-emit-debug-tls-location",
                "-c",
                source,
                "-o",
                obj,
            ],
            check=True,
        )
        relocs = subprocess.check_output(
            [tools / ("llvm-readobj" + suffix), "--relocations", obj], text=True
        )
        if "R_AARCH64_TLS_DTPREL64" not in relocs:
            raise ValueError(f"missing DWARF TLS relocation for {triple}")
        subprocess.run(
            [tools / ("ld.lld" + suffix), "-shared", obj, "-o", root / (triple + ".so")], check=True
        )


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
    check_native_pdb(llvm, lldb, env, root)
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
