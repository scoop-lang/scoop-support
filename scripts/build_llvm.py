#!/usr/bin/env python3
"""Build the LLVM/Clang SDK and tools used by Scoop and LLDB."""

import argparse
import os
import platform
import shutil
import subprocess
from pathlib import Path

from build_support import (
    RELEASE_CONFIG,
    ROOT,
    apple_architecture,
    configure_cmake,
    cpu_flag,
    metadata,
    reusable,
    save_record,
    source_metadata,
    source_patch_environment,
)
from target_catalog import (
    RELEASE,
    current_host,
    host_definition,
    llvm_target_components,
    native_target_for_host,
)

VERSION = RELEASE["llvm"]
DEFAULT_SOURCE = ROOT / "tmp/inputs" / f"llvm-project-{VERSION}.src"
PATCH_DIR = ROOT / "patches"
SOURCE_PATCHES = (
    PATCH_DIR / "llvm-windows-statepoint-return-pc.patch",
    PATCH_DIR / "llvm-dsymutil-section-relocations.patch",
    PATCH_DIR / "llvm-byval-debug-values.patch",
    PATCH_DIR / "llvm-landingpad-debug-values.patch",
    PATCH_DIR / "llvm-aarch64-dwarf-tls.patch",
    PATCH_DIR / "lld-readonly-output-section.patch",
)
SOURCE_PARTS = ("llvm", "clang", "lld", "cmake", "third-party")


TOOLS = (
    "dsymutil",
    "llvm-config",
    "llc",
    "clang",
    "clang++",
    "clang-cl",
    "lld",
    "lld-link",
    "ld.lld",
    "wasm-ld",
    "llvm-ar",
    "llvm-ranlib",
    "llvm-readobj",
    "llvm-rc",
    "llvm-windres",
    "llvm-cvtres",
    "llvm-nm",
    "llvm-objcopy",
    "llvm-strip",
    "llvm-symbolizer",
    "llvm-profdata",
)
WINDOWS_RUNTIME_DLLS = ("libc++.dll", "libunwind.dll")
SDK_LIBRARIES = ("LLVMDemangle", "LLVMSupport", "LLVMTableGen", "LLVMDebuginfod")


def patch_sources(source):
    changed = False
    environment = source_patch_environment(source)
    for patch in SOURCE_PATCHES:
        command = ["git", "-C", str(source), "apply", "--check", str(patch)]
        if (
            subprocess.run(
                command, env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            ).returncode
            == 0
        ):
            subprocess.run(
                ["git", "-C", str(source), "apply", str(patch)], env=environment, check=True
            )
            changed = True
        else:
            subprocess.run(
                ["git", "-C", str(source), "apply", "--reverse", "--check", str(patch)],
                env=environment,
                check=True,
            )
    return changed


def host_tools(system):
    return (*TOOLS, "llvm-profgen") if system == "Linux" else TOOLS


def configure(source, build, prefix, cc, cxx, host, release):
    host_configuration = host_definition(host)
    target_name, target_configuration = native_target_for_host(host)
    target = release["targets"][target_name]
    windows = host_configuration["system"] == "Windows"
    darwin = host_configuration["system"] == "Darwin"
    cpu = cpu_flag(host_configuration["arch"], target["cpu"])
    options = {
        "CMAKE_BUILD_TYPE": "Release",
        "CMAKE_INSTALL_PREFIX": str(prefix),
        "CMAKE_C_COMPILER": cc,
        "CMAKE_CXX_COMPILER": cxx,
        "CMAKE_C_FLAGS": cpu,
        "CMAKE_CXX_FLAGS": cpu,
        "LLVM_PARALLEL_LINK_JOBS": "1",
        "LLVM_TARGETS_TO_BUILD": ";".join(llvm_target_components()),
        "LLVM_APPEND_VC_REV": "OFF",
        "LLVM_BUILD_LLVM_DYLIB": "ON",
        "LLVM_LINK_LLVM_DYLIB": "ON",
        "CLANG_LINK_CLANG_DYLIB": "ON",
        "BUILD_SHARED_LIBS": "OFF",
        "LLVM_DYLIB_COMPONENTS": "all",
        "LLVM_ENABLE_PROJECTS": "clang;lld",
        "LLVM_ENABLE_RUNTIMES": "",
        "LLVM_DISTRIBUTION_COMPONENTS": ";".join(
            (
                "LLVM",
                *SDK_LIBRARIES,
                "clang-cpp",
                "clang-headers",
                "clang-cmake-exports",
                "llvm-headers",
                "cmake-exports",
                "clang-resource-headers",
                "llvm-tblgen",
                *(
                    tool
                    for tool in host_tools(host_configuration["system"])
                    if tool not in ("clang++", "clang-cl", "lld-link", "ld.lld", "wasm-ld")
                ),
            )
        ),
        "LLVM_INCLUDE_TESTS": "OFF",
        "LLVM_INCLUDE_DOCS": "OFF",
        "LLVM_INCLUDE_EXAMPLES": "OFF",
        "LLVM_INCLUDE_BENCHMARKS": "OFF",
        "LLVM_ENABLE_BINDINGS": "OFF",
        "LLVM_ENABLE_PLUGINS": "OFF",
        "LLVM_ENABLE_ZLIB": "OFF",
        "LLVM_ENABLE_ZSTD": "OFF",
        "LLVM_ENABLE_LIBXML2": "OFF",
        "LLVM_ENABLE_LIBEDIT": "OFF",
        "LLVM_ENABLE_LIBPFM": "OFF",
        "LLVM_ENABLE_FFI": "OFF",
        "LLVM_ENABLE_CURL": "OFF",
    }
    if windows:
        options.update(
            {
                "CMAKE_C_COMPILER_TARGET": target_configuration["llvm_triple"],
                "CMAKE_CXX_COMPILER_TARGET": target_configuration["llvm_triple"],
                "CMAKE_AR": str(Path(cc).parent / "llvm-ar.exe"),
                "CMAKE_RANLIB": str(Path(cc).parent / "llvm-ranlib.exe"),
                "LLVM_USE_LINKER": "lld",
            }
        )
    else:
        options["CMAKE_INSTALL_RPATH"] = "@loader_path/../lib" if darwin else "$ORIGIN/../lib"
    if darwin:
        options["CMAKE_OSX_DEPLOYMENT_TARGET"] = release["macos_host_minimum"]
        options["CMAKE_OSX_ARCHITECTURES"] = apple_architecture(host_definition(host)["arch"])
    return [
        "cmake",
        "-G",
        "Ninja",
        "-S",
        str(source / "llvm"),
        "-B",
        str(build / "objects"),
        *(f"-D{key}={value}" for key, value in options.items()),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--build-dir", type=Path)
    parser.add_argument("--prefix", type=Path)
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--cxx", default="c++")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 1, 6))
    args = parser.parse_args()
    host_config = current_host(platform.system(), platform.machine())
    host = host_config["rust_target"] if host_config else None
    if host is None:
        parser.error("a supported macOS, Linux GNU or Windows build host is required")
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    cc, cxx = shutil.which(args.cc), shutil.which(args.cxx)
    if not cc or not cxx:
        parser.error("--cc and --cxx must name installed host compilers")
    source = args.source.resolve()
    build = (args.build_dir or ROOT / "tmp/llvm" / host).resolve()
    prefix = (args.prefix or build / "installed").resolve()
    windows = host_config["system"] == "Windows"
    darwin = host_config["system"] == "Darwin"
    suffix = ".exe" if windows else ""
    ninja = shutil.which("ninja")
    if ninja is None:
        parser.error("LLVM builds require Ninja in PATH")
    companions = [Path(cxx).parent / name for name in WINDOWS_RUNTIME_DLLS] if windows else []
    inputs = {
        "source": source_metadata(source, SOURCE_PARTS),
        "tools": [
            metadata(path)
            for path in (
                cc,
                cxx,
                __file__,
                ROOT / "scripts/build_support.py",
                ROOT / "scripts/target_catalog.py",
                RELEASE_CONFIG,
                *SOURCE_PATCHES,
                *companions,
                ninja,
            )
        ],
        "host": host,
        "host_configuration": host_definition(host),
        "prefix": str(prefix),
    }
    outputs = [prefix / "bin" / (name + suffix) for name in host_tools(host_config["system"])]
    outputs.append(prefix / "bin" / ("llvm-tblgen" + suffix))
    outputs.extend(prefix / "lib" / f"lib{name}.a" for name in SDK_LIBRARIES)
    outputs += [prefix / "include/llvm-c/Core.h", prefix / "lib/cmake/clang/ClangConfig.cmake"]
    major = VERSION.split(".")[0]
    outputs += [prefix / "lib/clang" / major / "include/stddef.h"]
    outputs += [prefix / "bin" / path.name for path in companions]
    if windows:
        outputs += [prefix / "lib" / f"libLLVM-{major}.dll.a"]
    llvm_libraries = list(
        (prefix / ("bin" if windows else "lib")).glob(
            "libLLVM*.dll" if windows else "libLLVM*.dylib" if darwin else "libLLVM*.so*"
        )
    )
    clang_libraries = list(
        (prefix / ("bin" if windows else "lib")).glob(
            "libclang-cpp.dll"
            if windows
            else "libclang-cpp*.dylib"
            if darwin
            else "libclang-cpp*.so*"
        )
    )
    outputs += llvm_libraries + clang_libraries
    record = build / "inputs.json"
    if llvm_libraries and clang_libraries and reusable(record, inputs, outputs):
        print(f"Reusing LLVM {VERSION}: {prefix}")
        return
    patched = patch_sources(source)
    if patched:
        # Applying the source fixes changed these inputs after the update decision.
        inputs["source"] = source_metadata(source, SOURCE_PARTS)
    scratch = build / "scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    environment = dict(os.environ, TMPDIR=str(scratch))
    if windows:
        environment["PATH"] = str(Path(cc).parent) + os.pathsep + environment["PATH"]
    configuration = configure(source, build, prefix, cc, cxx, host, RELEASE)
    configuration.append(f"-DCMAKE_MAKE_PROGRAM={Path(ninja).as_posix()}")
    configure_cmake(configuration, env=environment)
    subprocess.run(
        [
            "cmake",
            "--build",
            str(build / "objects"),
            "--target",
            "install-distribution",
            "--parallel",
            str(args.jobs),
        ],
        check=True,
        env=environment,
    )
    for path in companions:
        destination = prefix / "bin" / path.name
        if not destination.is_file() or metadata(path)[1:] != metadata(destination)[1:]:
            shutil.copy2(path, destination)
    actual = subprocess.check_output(
        [str(prefix / "bin" / ("llvm-config" + suffix)), "--version"], text=True
    ).strip()
    if actual != VERSION:
        raise ValueError(f"expected LLVM {VERSION}, built {actual}")
    subprocess.run(
        [str(prefix / "bin" / ("clang" + suffix)), "--version"], check=True, env=environment
    )
    save_record(record, inputs, build / "objects")
    print(f"Installed LLVM {VERSION}: {prefix}")


if __name__ == "__main__":
    main()
