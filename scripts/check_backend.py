"""Exercise the original WinEH and SelectionDAG reproducers on every host."""

import os
import re
import subprocess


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
    mir = compile_ir(
        "DebugInfo/AArch64/byval-dbg-value-address.ll",
        "aarch64-apple-darwin",
        *dag,
        "-stop-after=finalize-isel",
    )
    if not re.search(
        r"DBG_VALUE %fixed-stack\.\d+, \$noreg, [^\n]*DIExpression\(DW_OP_deref\)", mir
    ):
        raise ValueError("byval address would be dereferenced twice")
