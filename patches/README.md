# LLVM 22.1.8

Scoop pins LLVM and libunwind to LLVM 22.1.8. Obtain the unmodified upstream source archive from:

https://github.com/llvm/llvm-project/releases/download/llvmorg-22.1.8/llvm-project-22.1.8.src.tar.xz

Upstream SHA-256: `922f1817a0df7b1489272d18134ee0087a8b068828f87ac63b9861b1a9965888`.

The default source directory is `tmp/inputs/llvm-project-22.1.8.src/`. The archive and expanded source are build inputs and are not committed. Host LLVM uses an out-of-source build. Its preparation script applies `patches/llvm-windows-statepoint-return-pc.patch` to the selected external source tree: X86 statepoint labels precede WinEH NOP padding so stack maps contain actual return PCs. Every host that emits Windows objects needs this fix. The libunwind preparation script separately applies `patches/llvm-libunwind-eh-index-miss.patch` to its external build copy, leaving its upstream input unchanged.

Binary packages carry the installed host libraries and target libunwind artifacts. LLVM's Apache-2.0-with-LLVM-exception licenses accompany the binary archives.

The host LLVM recipe also applies `patches/llvm-dsymutil-section-relocations.patch`.
Local Mach-O debug relocations select mappings by section and object address, so
an adjacent section's end symbol cannot replace the intended start symbol at the
same address. This keeps x86_64 TLS locations on their descriptors when producing
dSYM bundles; compiler DWARF and native TLS storage remain standard.

`patches/llvm-byval-debug-values.patch` keeps a byval argument's fixed-stack
address direct when lowering `dbg.value`. Its DWARF expression already accounts
for dereferencing that address. This prevents AArch64 aggregate parameters from
using their first field as an extra pointer; generated program code is unchanged.

`patches/llvm-landingpad-debug-values.patch` places SelectionDAG's leading debug
values after machine block labels. PHI elimination can then put its destination
copies before those debug values while keeping them after the landing-pad label.
Otherwise exception dispatch skips the copies and reads stale stack values.

The Linux AArch64 DWARF TLS patch backports LLVM's [debug info emission](https://github.com/llvm/llvm-project/commit/8e20a6dc866c54683f801d1ca041c6b3ba302485), [MC encoding](https://github.com/llvm/llvm-project/commit/60c102036acf1508b66b1c3e29ffba10d21a6645), [LLD relocation](https://github.com/llvm/llvm-project/commit/14ce208a45eb0673f8b28409eec0628ad809923b), and [object reader](https://github.com/llvm/llvm-project/commit/fa136df3e74c1fd0b838352484aa38c471d21cbd) changes. This SDK enables the location on Linux and uses the LLVM 22 assembler's `@DTPREL` spelling for its ELF data relocation.

The paired ELF linker also implements the GNU linker script `(READONLY)` output-section attribute used by the static musl layout. It clears SHF_WRITE on that output section after merging its inputs. This preserves the existing read-only load segment for statically relocated metadata.

`scripts/build_windows_unwind.py` builds each Windows target's static libunwind from this source. For the Microsoft target, `patches/llvm-libunwind-msvc-seh.patch` adds an explicit clang-cl x64 static Level-I SEH build option. It preserves exception metadata on the C unwinding functions and disables C++ exceptions and RTTI within libunwind. It does not provide an Itanium C++ ABI on MSVC targets or replace VCRuntime's C++ exception handler. The patch is applied only to the preparation work directory; Microsoft objects use `/MD`, and MinGW objects use the selected CRT prefix.

The host SDK also includes Clang headers, clang-cpp, resource headers and debug-file
tools. `scripts/build_lldb.py` builds Python-enabled LLDB and applies
`patches/lldb-scoop-source-names.patch` to its own source copy. This local
compatibility patch preserves Scoop source names without dropping exact linkage
names. The patch also covers PDB selection and Linux thread-local variables.
