# Scoop Support

这里维护 [Scoop](https://github.com/scoop-lang/scoop) 工具链使用的 LLVM 23.1.8、Clang、LLD、LLDB、libunwind 和 compiler-rt。[补丁说明](patches/README.md) · [构建配置](scripts/release.toml) · [发布工作流](.github/workflows/release.yml)

## 发布内容

每个版本在 [GitHub Releases](https://github.com/scoop-lang/scoop-support/releases) 发布以下归档和一份 `SHA256SUMS`。压缩包的根就是对应的安装目录。

| 文件名 | 用途 |
| --- | --- |
| `llvm-<host>.tar.xz` | 宿主开发 SDK。含 LLVM／Clang 动态库、头文件、CMake exports、开发静态库、llvm-config、Clang、LLD、llc、LLVM 工具和许可。Linux 与 Windows 还带公共 unwind 头 |
| `lldb-<host>.tar.xz` | LLDB、lldb-dap、原生调试辅助程序、动态库、Python 绑定、`python-version.txt` 和许可 |
| `target-<triple>.tar.xz` | 目标所需的 `unwind/` 和／或 `profile/`，含头文件、静态库与许可 |

每个宿主的 LLVM SDK 都包含 AArch64、X86、ARM 和 WebAssembly 后端。ARMv7 Linux GNU 和 musl 硬浮点使用 `ld.lld`。WASI P1 使用 `wasm-ld`，P2 和 P3 使用与 wasi-sdk 35 配套的 `wasm-component-ld 0.5.31` 和同包的 `wasm-ld`。这五个交叉目标只在 `scripts/release.toml` 的 `llvm_cross_targets` 中声明，目标 C sysroot 由调用方提供，无需为它们发布下表中的运行库归档。

同一宿主的 LLVM 和 LLDB 分别解包到相邻的 `llvm/` 和 `lldb/`。发布作业使用 CPython 3.13。Scoop 打包时提供匹配主次版本的解释器、标准库及原生模块，并收集运行时依赖。Windows 运行开发版 LLDB 时应把 `llvm/bin` 和 Python 安装目录放入 PATH。

| 构建宿主 | 目标归档 | 静态库 |
| --- | --- | --- |
| `aarch64-apple-darwin` | `aarch64-apple-darwin`、`x86_64-apple-darwin` | compiler-rt profile |
| `x86_64-unknown-linux-gnu` | 同架构 GNU、musl | libunwind、compiler-rt profile |
| `aarch64-unknown-linux-gnu` | 同架构 GNU、musl | libunwind，musl 另含 compiler-rt builtins |
| `x86_64-pc-windows-gnullvm` | x64 MSVC UCRT、LLVM-MinGW UCRT 和 MSVCRT | 每种 CRT 单独构建 libunwind 和 compiler-rt profile |

Darwin 的展开库由系统提供。iOS 和鸿蒙沿用各自 SDK 的原生资源。LLVM-MinGW 的 Windows 宿主编译器与两种 CRT 开发资源直接使用上游预编译包。目标选择、最低部署版本和 CPU 与 Scoop 的 `compiler/target-data/targets.toml`、`scripts/release.toml` 保持一致。

## 本地构建

使用 Python 3.13、Git、CMake、Ninja、Clang/C++、SWIG 4 和 Python 开发文件。macOS 需要对应 Xcode，Linux 需要 musl-tools、patch、liblzma 和 ncurses 开发包，Windows 需要 x64 MSVC 开发环境和 Windows SDK。各平台安装命令见发布工作流。

```sh
python3 -m unittest discover -s scripts/tests
python3 scripts/build_release.py --jobs 4
python3 scripts/smoke.py
```

默认从固定上游地址获取原始归档。可用 `--download-dir` 或 `SCOOP_DOWNLOAD_DIR` 复用下载缓存，已有的 `llvm-project-23.1.8.src.tar.xz` 直接放在其下。源码展开、打补丁和增量编译都在 `--work-dir`（默认 `tmp/`）中完成，归档写入 `--output-dir`（默认 `dist/`）。musl 头文件可用 `--musl-include` 指定。

单独执行 `--part llvm` 可先生成宿主 SDK。后续在同类宿主用 `--part libraries` 从输出目录读取这个 SDK，构建 LLDB 和该宿主负责的目标库。用 `python3 scripts/smoke.py --dist 目录` 在新目录解包，运行 llvm-config、Clang、LLDB Python 并读取目标静态库。烟测用解包后的 Clang、LLD 及组件链接器检查两种 ARM 硬浮点 ELF 和三种 WASI 命令。WASI 测试使用固定 SDK 35 中的头文件及目标库。

从相邻的 Scoop 仓库使用本地产物：

```sh
cd ../scoop
export SCOOP_SUPPORT_DIR="$PWD/../scoop-support/dist"
LLVM_SYS_231_PREFIX=$(python3 scripts/prepare_support.py)
export LLVM_SYS_231_PREFIX
export RUSTFLAGS="-C link-arg=-Wl,-rpath,$LLVM_SYS_231_PREFIX/lib"
python3 scripts/checkout_libraries.py --only base
python3 scripts/package_toolchain.py --target aarch64-apple-darwin
```

上例适用于 Apple Silicon。其他环境的原生 SDK、目标选择及打包参数见 [Scoop 维护说明](https://github.com/scoop-lang/scoop/blob/main/scripts/README.md)。

## Linux 构建环境

x86_64 和 AArch64 的两个构建阶段都在 Ubuntu 22.04 容器中运行。LLVM、LLDB、Python 绑定和目标归档使用同一代系统头文件和库。容器内单独安装适用于 22.04 的 CPython 3.13，避免复用较新 runner 的解释器。Scoop 打包时也需要使用 22.04 的 Python 和共享库。

## 发布

PR 及手动运行 Release Scoop support 均可在四个宿主上构建并验证，仅上传 Actions artifacts。推送 `v*` 标签会在所有构建和烟测成功后发布 GitHub Release。标签按 LLVM 版本与补丁批次命名，例如 `v23.1.8-1`。补丁、构建基线、目标库或 Python 版本变化时使用新标签。发布完成后，在 Scoop 的 `scripts/release.toml` 更新 `support_tag`，需要时同步 `llvm`、LLVM-MinGW 和 Python 配置。工具链的发布版本独立演进。

构建脚本沿用 Scoop 的 MIT 或 Apache-2.0 许可。LLVM 项目各组件的上游许可随二进制归档交付。
