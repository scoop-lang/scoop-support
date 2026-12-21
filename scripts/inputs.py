"""Prepare fixed LLVM source and Windows compiler inputs."""

import json
import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path

from build_support import build_lock, metadata
from download_support import obtain
from target_catalog import RELEASE


def prepare_llvm(work, downloads):
    version = RELEASE["llvm"]
    name = f"llvm-project-{version}.src"
    filename = name + ".tar.xz"
    archive = obtain(
        downloads / filename,
        f"https://github.com/llvm/llvm-project/releases/download/llvmorg-{version}/{filename}",
        sha256=RELEASE["llvm_sha256"],
    )
    work.mkdir(parents=True, exist_ok=True)
    source = work / name
    record = work / "llvm-source.json"
    with build_lock(work / "llvm-source.lock"):
        current = metadata(archive)
        if source.is_dir() and record.is_file() and json.loads(record.read_text()) == current:
            return source
        print(f"Extracting {archive}", flush=True)
        with tempfile.TemporaryDirectory(prefix="llvm-", dir=work) as temporary:
            with tarfile.open(archive) as package:
                # Clang and LLDB test fixtures contain directory symlinks that
                # Windows tar extraction cannot materialize as ordinary files.
                members = (m for m in package if not (m.issym() and "/test/" in m.name))
                package.extractall(temporary, members=members, filter="data")
            extracted = Path(temporary) / name
            if not extracted.is_dir():
                raise ValueError(f"LLVM archive does not contain {name}")
            if source.exists():
                shutil.rmtree(source)
            extracted.replace(source)
        record.write_text(json.dumps(current) + "\n")
    return source


def prepare_mingw(directory, work, crt):
    version = RELEASE["llvm_mingw"]
    name = f"llvm-mingw-{version}-{crt}-x86_64"
    archive = obtain(
        directory / (name + ".zip"),
        f"https://github.com/mstorsjo/llvm-mingw/releases/download/{version}/{name}.zip",
    )
    work.mkdir(parents=True, exist_ok=True)
    prefix = work / name
    record = work / (name + ".json")
    with build_lock(work / (name + ".lock")):
        current = metadata(archive)
        if prefix.is_dir() and record.is_file() and json.loads(record.read_text()) == current:
            return prefix
        with tempfile.TemporaryDirectory(prefix="mingw-", dir=work) as temporary:
            with zipfile.ZipFile(archive) as package:
                package.extractall(temporary)
            extracted = Path(temporary) / name
            if not extracted.is_dir():
                raise ValueError(f"LLVM-MinGW archive does not contain {name}")
            if prefix.exists():
                shutil.rmtree(prefix)
            extracted.replace(prefix)
        record.write_text(json.dumps(current) + "\n")
    return prefix


def install_component_ld(downloads, llvm, host):
    """Install the wasi-sdk linker version from its small upstream host archive."""
    system = {"Darwin": "macos", "Windows": "windows", "Linux": "linux"}[host["system"]]
    platform = f"{host['arch']}-{system}"
    version = RELEASE["component_ld"]
    name = f"wasm-component-ld-v{version}-{platform}"
    windows = system == "windows"
    filename = name + (".zip" if windows else ".tar.gz")
    archive = obtain(
        downloads / filename,
        f"https://github.com/bytecodealliance/wasm-component-ld/releases/download/v{version}/{filename}",
        sha256=RELEASE["component_ld_sha256"][platform],
    )
    executable = "wasm-component-ld" + (".exe" if windows else "")
    with tempfile.TemporaryDirectory() as temporary:
        shutil.unpack_archive(archive, temporary, **({} if windows else {"filter": "data"}))
        source = Path(temporary) / name
        shutil.copy2(source / executable, llvm / "bin" / executable)
        notices = llvm / "share/licenses/wasm-component-ld"
        notices.mkdir(parents=True, exist_ok=True)
        for license_name in (
            "LICENSE-MIT",
            "LICENSE-APACHE",
            "LICENSE-Apache-2.0_WITH_LLVM-exception",
        ):
            shutil.copy2(source / license_name, notices)


def wasi_test_sdk(downloads, work):
    version = RELEASE["wasi_sdk"]
    name = f"wasi-sdk-{version}-x86_64-linux"
    filename = name + ".tar.gz"
    archive = obtain(
        downloads / filename,
        f"https://github.com/WebAssembly/wasi-sdk/releases/download/wasi-sdk-{version.split('.')[0]}/{filename}",
        sha256=RELEASE["wasi_sdk_sha256"],
    )
    with tarfile.open(archive) as package:
        members = (
            m
            for m in package
            if m.isfile()
            and m.name.startswith((f"{name}/share/wasi-sysroot/", f"{name}/lib/clang/"))
        )
        package.extractall(work, members=members, filter="data")
    return work / name
