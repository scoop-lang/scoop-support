"""Host and target settings for native support archives."""

import platform
import tomllib

from build_support import RELEASE_CONFIG

with RELEASE_CONFIG.open("rb") as source:
    RELEASE = tomllib.load(source)

TARGETS = RELEASE["targets"]
HOSTS = RELEASE["hosts"]
PROFILING_TARGETS = tuple(
    name
    for name, target in TARGETS.items()
    if target["os"] in ("darwin", "windows") or target["arch"] == "x86_64"
)
WINDOWS_TARGETS = tuple(name for name, target in TARGETS.items() if target["os"] == "windows")
LLVM_CROSS_TARGETS = RELEASE["llvm_cross_targets"]
_LLVM_COMPONENT_BY_ARCH = {
    "aarch64": "AArch64",
    "x86_64": "X86",
    "armv7": "ARM",
    "wasm32": "WebAssembly",
}


def llvm_target_components(targets=None):
    """Return LLVM build components for the architectures used by current targets."""
    if targets is None:
        targets = (*TARGETS.values(), *LLVM_CROSS_TARGETS.values())
    components = []
    for target in targets:
        architecture = target["arch"]
        try:
            component = _LLVM_COMPONENT_BY_ARCH[architecture]
        except KeyError as error:
            raise ValueError(
                f"no LLVM component for target architecture {architecture!r}"
            ) from error
        if component not in components:
            components.append(component)
    return tuple(components)


def linux_compiler_builtins(target):
    """Select the packaged compiler support archive when the libc needs it."""
    definition = TARGETS[target]
    if definition["arch"] == "aarch64" and definition["native_environment"] == "LinuxMusl":
        return "libclang_rt.builtins-aarch64.a"
    return None


def native_configuration(target):
    return {
        key: TARGETS[target][key]
        for key in ("os", "arch", "native_environment", "llvm_triple", "native_rust_target")
    }


def host_definition(rust_target):
    return next(host for host in HOSTS if host["rust_target"] == rust_target)


def native_target_for_host(rust_target):
    matches = [
        name for name, target in TARGETS.items() if target["native_rust_target"] == rust_target
    ]
    if len(matches) != 1:
        raise ValueError(f"host {rust_target!r} does not select exactly one native target")
    name = matches[0]
    return name, native_configuration(name)


def current_host(system=None, machine=None):
    system = system or platform.system()
    machine = (machine or platform.machine()).lower()
    return next(
        (host for host in HOSTS if host["system"] == system and machine in host["machines"]),
        None,
    )
