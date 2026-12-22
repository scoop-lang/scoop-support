"""Exercise WinEH, SelectionDAG and NativePDB on every host."""

import os
import re
import subprocess
from pathlib import Path


def check_codegen(source, prefix):
    llc = prefix / "bin" / ("llc.exe" if os.name == "nt" else "llc")
    tests = source / "llvm/test"

    def compile_ir(name, triple, *args):
        return subprocess.check_output(
            [llc, "-mtriple=" + triple, *args, tests / name, "-o", "-"], text=True
        )

    asm = compile_ir("CodeGen/X86/win64-seh-epilogue-statepoint.ll", "x86_64-windows-gnu")
    if not re.search(r"callq\s+bar\s+\.Ltmp\d+:\s+nop", asm):
        raise ValueError("WinEH padding displaced the statepoint return address")
    dag = ["-O0", "-global-isel=false", "-fast-isel=false"]
    for triple in ("x86_64-apple-darwin", "aarch64-apple-darwin"):
        mir = compile_ir(
            "DebugInfo/Generic/landingpad-phi-debug-value.ll",
            triple,
            *dag,
            "-stop-after=phi-node-elimination",
        )
        if not re.search(r"EH_LABEL[^\n]*\n\s*(%\d+):\w+ = COPY[^\n]*\n\s*DBG_VALUE \1,", mir):
            raise ValueError(f"{triple}: exception entry skipped the PHI copy")
    for triple in ("aarch64-apple-darwin", "x86_64-apple-darwin"):
        for fast in ("true", "false"):
            mir = compile_ir(
                "DebugInfo/AArch64/byval-dbg-value-address.ll",
                triple,
                "-O0",
                "-global-isel=false",
                "-fast-isel=" + fast,
                "-stop-after=finalize-isel",
            )
            # The entry poll and its continuation exercise DAG fallback and FastISel.
            locations = re.findall(
                r"DBG_VALUE %fixed-stack\.\d+, \$noreg, !\d+, !DIExpression\(DW_OP_deref\)", mir
            )
            if len(locations) != 2:
                raise ValueError(f"{triple} FastISel={fast}: incorrect byval stack location")


def check_native_pdb(llvm, lldb, env, root):
    suffix = ".exe" if os.name == "nt" else ""
    source = Path(__file__).parent / "tests/nativepdb-gaps.ll"
    subprocess.run(
        [
            llvm / "bin" / ("llc" + suffix),
            "-mtriple=x86_64-windows-msvc",
            "-O0",
            "-fast-isel=false",
            "-filetype=obj",
            source.resolve(),
            "-o",
            "gaps.obj",
        ],
        cwd=root,
        env=env,
        check=True,
    )
    subprocess.run(
        [
            llvm / "bin" / ("lld-link" + suffix),
            "-entry:main",
            "-subsystem:console",
            "-nodefaultlib",
            "-debug",
            "-base:0x140000000",
            "-out:gaps.exe",
            "gaps.obj",
        ],
        cwd=root,
        env=env,
        check=True,
    )
    # .text starts at RVA 0x1000. The second gap is the fourth nop
    # following a three-byte mov, with a live location on each side.
    for offset in (5, 6, 7):
        output = subprocess.check_output(
            [
                lldb / "bin" / ("lldb" + suffix),
                "--batch",
                root / "gaps.exe",
                "-o",
                f"image lookup -va {0x140001000 + offset:#x}",
            ],
            env=env,
            text=True,
            timeout=60,
        )
        if ('name = "tracked"' in output) != (offset != 6):
            raise ValueError(f"Incorrect NativePDB location at main+{offset}: {output}")
