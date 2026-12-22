# LLVM 23.1.8

Scoop pins LLVM and libunwind to LLVM 23.1.8. Obtain the unmodified upstream source archive from:

https://github.com/llvm/llvm-project/releases/download/llvmorg-23.1.8/llvm-project-23.1.8.src.tar.xz

Upstream SHA-256: `3c29e3e3f31b01df916fabbbf3590bb1901e6e88f96daa1891f9722a33916433`.

The default source directory is `tmp/inputs/llvm-project-23.1.8.src/`. The archive and expanded source are build inputs and are not committed. Host LLVM uses an out-of-source build. Its preparation script applies `patches/llvm-windows-statepoint-return-pc.patch` to the selected external source tree: X86 statepoint labels precede WinEH NOP padding so stack maps contain actual return PCs. Every host that emits Windows objects needs this fix. The libunwind preparation script separately applies `patches/llvm-libunwind-eh-index-miss.patch` to its external build copy, leaving its upstream input unchanged.

Binary packages carry the installed host libraries and target libunwind artifacts. LLVM's Apache-2.0-with-LLVM-exception licenses accompany the binary archives.

The host LLVM recipe also applies `patches/llvm-dsymutil-section-relocations.patch`.
Local Mach-O debug relocations select mappings by section and object address, so
an adjacent section's end symbol cannot replace the intended start symbol at the
same address. This keeps x86_64 TLS locations on their descriptors when producing
dSYM bundles; compiler DWARF and native TLS storage remain standard.

`patches/llvm-byval-debug-values.patch` keeps a byval argument's fixed-stack
address direct when lowering `dbg.value`. Its DWARF expression already accounts
for dereferencing that address. This prevents AArch64 aggregate parameters from
using their first field as an extra pointer. FastISel also uses the assigned
frame index for a byval argument rather than a temporary address register
that can expire at the first breakpoint. Generated instructions are unchanged.

`patches/llvm-landingpad-debug-values.patch` places SelectionDAG's leading debug
values after machine block labels. PHI elimination can then put its destination
copies before those debug values while keeping them after the landing-pad label.
Otherwise exception dispatch skips the copies and reads stale stack values.

LLVM 23 provides the AArch64 TLS debug relocation and LLD support upstream.
Scoop enables `-aarch64-emit-debug-tls-location` when emitting Linux AArch64 objects.

The paired ELF linker also implements the GNU linker script `(READONLY)` output-section attribute used by the static musl layout. It clears SHF_WRITE on that output section after merging its inputs. This preserves the existing read-only load segment for statically relocated metadata.

`scripts/build_windows_unwind.py` builds each Windows target's static libunwind from this source. For the Microsoft target, `patches/llvm-libunwind-msvc-seh.patch` adds an explicit clang-cl x64 static Level-I SEH build option. It preserves exception metadata on the C unwinding functions and disables C++ exceptions and RTTI within libunwind. It does not provide an Itanium C++ ABI on MSVC targets or replace VCRuntime's C++ exception handler. The patch is applied only to the preparation work directory; Microsoft objects use `/MD`, and MinGW objects use the selected CRT prefix.

The host SDK also includes Clang headers, clang-cpp, resource headers and debug-file
tools. `scripts/build_lldb.py` builds Python-enabled LLDB and applies
`patches/lldb-scoop-source-names.patch` to its own source copy. This local
compatibility patch preserves Scoop source names without dropping exact linkage
names. The patch also covers PDB selection and Linux thread-local variables.
NativePDB resolves every CodeView location gap relative to the start of
its definition range. Advancing the base per gap let stopped callers show
a managed reference from before the last moving collection.

LLVM 23's DWARF parser already distinguishes a source function name from an
unmangled linkage name. Its POSIX loader also handles the AArch64 glibc DTV
offset. Those two hunks are retired. The patch retains the static executable
TLS path, source-name indexing, frame variables and native PDB handling.
The static-only clang-cl SEH patch no longer alters the shared unwind target.
compiler-rt still overrides the MSVC CRT in the profile subdirectory, so the
private build copy selects MultiThreadedDLL for that archive.
