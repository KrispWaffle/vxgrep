# vxgrep

A ripgrep-compatible code search tool written entirely in pure safe [Vx](https://github.com/vx-lang/vx) (**0 `unsafe` blocks**, **0 `mlir!` blocks**, **0 `extern` functions**, **0 C files**, **0 external regex crates**), compiler-enforced via `vxc --no-trusted-code vx_grep`.

## Highlights

- **Pure safe SIMD prefilters (`src/prefilter.vx`)**: 64-byte AVX2 rare-byte-pair literal scans (exact and ASCII `-i`), zero-copy 1/2/3-byte rare-offset Slim Teddy (`lookup_or_zero` / `vpshufb`), `memchr2`/`memchr3`/range/nibble-bitmap scans, and contextual anchor-byte SIMD prefiltering (`PF_BYTE_CTX_*`).
- **Pre-multiplied 4×-unrolled Lazy DFA + PikeVM (`src/regex_ast.vx`, `src/regex_engine.vx`)**: flat-arena HIR, pre-multiplied DFA transition offsets, bounded PikeVM for `-o` spans, lazy quantifiers, and word boundaries.
- **Lock-free `--sort none` work-stealing walker (`src/walker.vx`, `src/glob.vx`)**: built on Vx's `std::sync::work_queue` (0 `Mutex` in `--sort none`), thread-local LIFO execution, demand-driven bottom-of-stack stealing, 64-byte-padded per-worker wake words, single-FFI RCU small-file reads, and copy-on-write `Arc<IgnoreRules>` respecting `.gitignore` (`--require-git`), `.ignore`, and `.rgignore`.
- **Per-file parallel `pread` (`src/search.vx`)**: splits large files across workers in 256 KiB line-aligned chunks (`5.16 MiB` peak RSS on a 204 MiB file vs `rg`'s `210.16 MiB`).

## Build & Install

Requires a Vx toolchain with the `stdlib` folder/file I/O primitives (`VX_DIR` defaults to the local Vx checkout in `Makefile`):

```bash
make build      # builds build/vxgrep with -O3 --no-trusted-code vx_grep
make test       # runs unit tests (test_prefilter.vx, test_regex.vx)
make audit      # runs vxc --action audit --no-trusted-code vx_grep
make verify     # runs 87-case byte-for-byte differential suite against ripgrep 16.0.0
make install    # installs vxgrep + libvx_std_core.so into ~/.local/{bin,lib}
```

Override `VX_DIR` if your Vx checkout lives elsewhere:

```bash
make VX_DIR=/path/to/Vx build
```

## Benchmarks vs `ripgrep 16.0.0`

Full 7-round alternating benchmark report on Intel i7-12700 / Linux 6.8 (`ext4`, **49/52 wins** with 100% verified output parity, including a held-out unseen 136 MiB / 8,944-file Rust crates corpus):
- [benchmarks/results/2026-12-15-i7-12700/README.md](benchmarks/results/2026-12-15-i7-12700/README.md)
- Re-run with `make bench`.
