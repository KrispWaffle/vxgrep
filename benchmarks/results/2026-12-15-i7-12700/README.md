# `vxgrep` (pure safe Vx, 0 `unsafe`) against `ripgrep 16.0.0`, on an Intel i7-12700, 2026-12-15

`vxgrep` is a ripgrep-compatible search tool written entirely in pure safe Vx (`packages/vx_grep/`, **0 `unsafe` blocks**, **0 `mlir!` blocks**, **0 `extern` functions**, **0 `unsafe impl`**, **0 C files**, **0 external regex crates**), enforced by `vxc --no-trusted-code vx_grep` and verified by `vxc --action audit`.

Every timed search workload below was checked against `ripgrep 16.0.0` for **exact exit-code and stdout equality** (byte-for-byte on single-file workloads, exact sorted-line equality on parallel `--sort none` directory walks). An additional 87-case differential verification suite (`packages/vx_grep/tests/verify_against_rg.py`) passed **87/87** byte-for-byte, and ThreadSanitizer (`--sanitize=thread`) reported **0 data races** on both the lock-free directory walker and parallel `pread` search.

## Headline results

- **Held-out unseen Rust crates corpus (`136 MiB`, `8,944` searched files on `ext4`, zero tuning on this corpus):**
  - Default threads (`-j 12`): **10/10 wins**, geometric mean **1.32×** (`1.07×–2.19×`). Literal scan `14.05 ms` vs `17.95 ms` (**1.28×**); `-n "pub struct "` (`23,475` lines) `23.39 ms` vs `34.49 ms` (**1.47×**); contextual regex `[A-Z]{6}_[0-9]{4}` `12.76 ms` vs `27.99 ms` (**2.19×**); pure no-literal Lazy DFA `[A-Z]{6}[0-9]{3}` `21.72 ms` vs `25.47 ms` (**1.17×**).
  - Single-threaded (`-j 1`): **6/6 wins**, geometric mean **1.56×** (`1.20×–3.16×`). Literal scan `42.50 ms` vs `56.59 ms` (**1.33×**); contextual regex `41.40 ms` vs `130.74 ms` (**3.16×**); pure no-literal Lazy DFA `131.59 ms` vs `186.30 ms` (**1.42×**).
- **204.1 MiB single real-code file (`214,016,130` bytes on `ext4`):**
  - Default threads (`-j 12`, per-file parallel `pread` in 256 KiB line-aligned chunks): **10/10 wins**, geometric mean **3.80×** (`1.81×–23.97×`), up to **18.0 GB/s** (`11.87 ms` vs `284.50 ms` on `[A-Z]{6}_[0-9]{4}`, **23.97×**; `24.25 ms` vs `280.89 ms` on pure Lazy DFA `[A-Z]{6}[0-9]{3}`, **11.58×**; `12.01 ms` vs `24.53 ms` on literal scan, **2.04×**). Peak RSS: **5.16 MiB** vs `rg`'s **210.16 MiB** (**40.8× less RAM**).
  - Single-threaded (`-j 1`, zero-copy `mmap`): **3/5 wins**, geometric mean **1.50×** (`0.59×–9.51×`). `vxgrep` wins on `icase` (`30.67 ms` vs `36.45 ms`, **1.19×**), `regex_ctx_class` (`29.37 ms` vs `279.31 ms`, **9.51×**), and `regex_pure_dfa` (`191.22 ms` vs `278.79 ms`, **1.46×**), and **loses** on single-core `lit_rare` (`30.74 ms` vs `24.35 ms`, **0.79×**) and 8-way `teddy_8` (`45.81 ms` vs `27.05 ms`, **0.59×**).
- **Vx repository (`54 MiB`, `5,505` searched files, `-j 6`) and 4× Vx repository (`216 MiB`, `22,020` searched files, `-j 12`):**
  - **11/11 wins** on Vx repo (`-j 6`, geomean **1.46×**, `1.12×–2.04×`) and **8/8 wins** on 4× Vx repo (`-j 12`, geomean **1.38×**, `1.21×–1.68×`).
- **Startup & binary footprint:**
  - `tiny_file_hit`: `6.05 ms` vs `7.37 ms` (**1.22×**). `vxgrep` **loses** on `--version` (`5.66 ms` vs `3.79 ms`, **0.67×**) due to dynamic loading of `libvx_std_core.so`.
  - Stripped executable: **379.5 KiB** (`.text` `312.5 KiB`, `.eh_frame` `21.3 KiB`) + shared `libvx_std_core.so` (`1,179 KiB`) vs `rg 16.0.0` stripped **5,261 KiB** (`.text` `2,690 KiB`, `.eh_frame` `362.9 KiB`).
- **Overall across all 52 timed workloads:** **49/52 wins**, 3 losses (all shown in the tables below).

## Setup

### Shared by both programs

| Property | Value |
|---|---|
| Machine | 12th Gen Intel Core i7-12700 (8 P-cores / 16 threads + 4 E-cores = 20 logical CPUs, AVX2/BMI2/GFNI), 64 GiB RAM |
| OS / Kernel | Ubuntu Linux `6.8.0-51-generic` (`x86_64`, `glibc 2.39`) |
| CPU governor | `powersave` |
| Filesystem (binaries & all corpora) | Native Linux `ext4` (`/dev/sda4`); both binaries and `libvx_std_core.so` staged on `ext4` to avoid workspace NTFS-3G FUSE `ld.so` overhead |
| Resolved default thread count (`auto`) | Both `vxgrep` (`min(cpus, 12)`) and `rg` (`rg --debug`: `using 12 thread(s)`) resolve to **12 threads** |
| Timing method | Wall-clock process time (`time.perf_counter()`), 1 warmup + parity check followed by **7 alternating rounds** (`rg` then `vx`, then `vx` then `rg`), all runs kept in `runs.csv` |
| Output verification | Exact exit code + exact stdout match on every workload (`sorted(lines)` for parallel `--sort none`, byte-for-byte for single-file) |

### What differs between the two programs

| Property | `vxgrep` | `ripgrep 16.0.0` |
|---|---|---|
| Source & compiler | Pure safe Vx (`packages/vx_grep/`, 0 `unsafe`), `vxc 0.0.7` (`-O3 --no-trusted-code vx_grep --action emit-exe`, commit `fbea6e35f4` + working tree), `clang 22.1.8` | Rust release build via `cargo install ripgrep` (`ripgrep 16.0.0`, `features:-pcre2`, `simd(runtime):+SSE2,+SSSE3,+AVX2`) |
| Linking | Dynamically links `libvx_std_core.so` (`1.18 MiB`), `libffi.so.8`, `libm.so.6`, `libc.so.6`, `libgcc_s.so.1` (0 LLVM/MLIR libs via `--as-needed`) | Statically links Rust std + regex crates; dynamically links `libc.so.6`, `libgcc_s.so.1` |
| Binary size (unstripped / stripped) | `433,208 B` / `379,536 B` (+ `1,207,400 B` `libvx_std_core.so`) | `31,048,928 B` / `5,386,840 B` |
| `.text` / `.eh_frame` | `320,011 B` / `21,792 B` | `2,754,918 B` / `371,636 B` |
| Large single-file search (`-j > 1`) | Per-file parallel `pread` in 256 KiB line-aligned chunks (`5.16 MiB` peak RSS on 204 MiB) | Single-threaded `mmap` (`210.16 MiB` peak RSS on 204 MiB) |
| Large single-file search (`-j 1`) | Zero-copy `mmap` (`206.88 MiB` peak RSS on 204 MiB) | Single-threaded `mmap` (`209.69 MiB` peak RSS on 204 MiB) |
| Tuning vs test set | Thresholds tuned on `vx_repo`, `vx_repo_4x`, and `big_204mb`; **`crates_unseen` (`136 MiB`, `8,944` files) is a held-out unseen corpus** | Untuned stock release |

## Results

All times are **median (min–max) in milliseconds** across 7 alternating rounds. `Speedup = rg_median / vxgrep_median` (`> 1.00×` means `vxgrep` is faster).

### 1. Held-out unseen Rust crates corpus (`136 MiB`, `8,944` files, `ext4`) — default threads (`-j 12`)

**10/10 wins**, geometric mean **1.32×** (`1.07×–2.19×`).

| Workload | Pattern / Flags | `vxgrep` (ms) | `rg 16.0.0` (ms) | Speedup | Lines |
|---|---|---:|---:|---:|---:|
| `lit_rare` | `NONEXISTENT_NEEDLE_XYZ_999` | 14.05 (11.08–21.45) | 17.95 (14.98–33.28) | **1.28×** | 0 |
| `lit_common` | `unsafe fn` | 21.99 (16.56–24.80) | 25.82 (22.47–33.65) | **1.17×** | 5,792 |
| `lit_lineno` | `-n "pub struct "` | 23.39 (20.36–33.19) | 34.49 (24.77–45.49) | **1.47×** | 23,475 |
| `icase` | `-i atomicordering` | 15.54 (11.75–22.45) | 20.79 (17.12–27.63) | **1.34×** | 5 |
| `teddy_4` | 4-way alternation | 18.60 (14.30–20.31) | 23.03 (18.88–34.52) | **1.24×** | 705 |
| `teddy_8` | 8-way alternation | 19.59 (16.36–25.83) | 21.03 (17.77–23.81) | **1.07×** | 3,019 |
| `regex_inner` | `[a-z]+_or_else\(` | 16.06 (14.57–19.92) | 19.59 (16.42–34.25) | **1.22×** | 476 |
| `regex_ctx_class` | `[A-Z]{6}_[0-9]{4}` | 12.76 (11.09–16.74) | 27.99 (20.55–41.47) | **2.19×** | 290 |
| `regex_iso_date` | `[0-9]{4}-[0-9]{2}-[0-9]{2}` | 22.30 (18.29–28.51) | 27.96 (23.61–39.07) | **1.25×** | 3,088 |
| `regex_pure_dfa` | `[A-Z]{6}[0-9]{3}` | 21.72 (20.34–28.99) | 25.47 (24.49–32.85) | **1.17×** | 125 |

### 2. Held-out unseen Rust crates corpus (`136 MiB`, `8,944` files, `ext4`) — single-threaded (`-j 1`)

**6/6 wins**, geometric mean **1.56×** (`1.20×–3.16×`).

| Workload | Pattern / Flags | `vxgrep` (ms) | `rg 16.0.0` (ms) | Speedup | Lines |
|---|---|---:|---:|---:|---:|
| `lit_rare` | `NONEXISTENT_NEEDLE_XYZ_999` | 42.50 (39.28–48.99) | 56.59 (54.84–75.07) | **1.33×** | 0 |
| `icase` | `-i atomicordering` | 40.99 (39.56–44.60) | 61.03 (59.46–67.32) | **1.49×** | 5 |
| `teddy_8` | 8-way alternation | 52.49 (49.68–57.82) | 63.22 (61.95–70.73) | **1.20×** | 3,019 |
| `regex_inner` | `[a-z]+_or_else\(` | 42.77 (40.43–48.20) | 57.59 (56.22–65.79) | **1.35×** | 476 |
| `regex_ctx_class` | `[A-Z]{6}_[0-9]{4}` | 41.40 (40.18–43.22) | 130.74 (126.29–135.38) | **3.16×** | 290 |
| `regex_pure_dfa` | `[A-Z]{6}[0-9]{3}` | 131.59 (130.39–133.32) | 186.30 (183.44–191.95) | **1.42×** | 125 |

### 3. 204.1 MiB single real-code file (`214,016,130` bytes, `ext4`) — default threads (`-j 12`)

**10/10 wins**, geometric mean **3.80×** (`1.81×–23.97×`). `vxgrep` splits large single files across workers with line-aligned 256 KiB `pread` chunks (`5.16 MiB` peak RSS), while `rg` searches single files on 1 thread via `mmap` (`210.16 MiB` peak RSS).

| Workload | Pattern / Flags | `vxgrep` (ms) | `rg 16.0.0` (ms) | Speedup | `vxgrep` GB/s | Lines |
|---|---|---:|---:|---:|---:|---:|
| `lit_rare` | `NONEXISTENT_NEEDLE_XYZ_999` | 12.01 (11.69–12.50) | 24.53 (22.53–30.30) | **2.04×** | 17.8 | 0 |
| `lit_rare_n` | `-n NONEXISTENT_NEEDLE_XYZ_999` | 13.98 (11.87–14.83) | 25.58 (22.50–29.08) | **1.83×** | 15.3 | 0 |
| `lit_matches_n` | `-n lookup_or_zero` | 12.20 (11.39–12.61) | 34.22 (33.24–34.92) | **2.80×** | 17.5 | 108 |
| `icase` | `-i nonexistent_needle_xyz_999` | 12.00 (11.44–12.47) | 36.71 (33.59–37.57) | **3.06×** | 17.8 | 0 |
| `teddy_8` | 8-way alternation | 15.66 (12.12–17.67) | 28.36 (23.36–29.96) | **1.81×** | 13.7 | 0 |
| `regex_inner` | `[a-z]+_NEEDLE_XYZ_999\(` | 12.34 (11.40–19.26) | 28.36 (24.55–34.91) | **2.30×** | 17.3 | 0 |
| `regex_ctx_class` | `[A-Z]{6}_[0-9]{4}` | 11.87 (11.75–12.15) | 284.50 (277.08–286.60) | **23.97×** | 18.0 | 0 |
| `regex_iso_date` | `[0-9]{4}-[0-9]{2}-[0-9]{2}` | 11.98 (11.59–12.64) | 88.48 (85.34–94.32) | **7.38×** | 17.9 | 0 |
| `regex_pure_dfa` | `[A-Z]{6}[0-9]{3}` | 24.25 (23.34–25.19) | 280.89 (276.74–284.94) | **11.58×** | 8.8 | 0 |
| `count_common` | `-c lookup_or_zero` | 12.51 (11.68–14.38) | 28.54 (23.32–33.01) | **2.28×** | 17.1 | 1 |

### 4. 204.1 MiB single real-code file — single-threaded (`-j 1`, zero-copy `mmap`)

**3/5 wins**, geometric mean **1.50×** (`0.59×–9.51×`). Both tools run 1 thread over `mmap`.

| Workload | Pattern / Flags | `vxgrep` (ms) | `rg 16.0.0` (ms) | Speedup | Lines |
|---|---|---:|---:|---:|---:|
| `lit_rare` | `NONEXISTENT_NEEDLE_XYZ_999` | 30.74 (24.24–32.37) | 24.35 (21.51–31.16) | 0.79× | 0 |
| `icase` | `-i nonexistent_needle_xyz_999` | 30.67 (23.29–31.67) | 36.45 (32.36–44.09) | **1.19×** | 0 |
| `teddy_8` | 8-way alternation | 45.81 (37.63–50.88) | 27.05 (23.14–38.50) | 0.59× | 0 |
| `regex_ctx_class` | `[A-Z]{6}_[0-9]{4}` | 29.37 (24.11–33.37) | 279.31 (277.83–282.87) | **9.51×** | 0 |
| `regex_pure_dfa` | `[A-Z]{6}[0-9]{3}` | 191.22 (187.55–195.27) | 278.79 (277.03–281.60) | **1.46×** | 0 |

### 5. Vx repository (`54 MiB`, `5,505` files, `-j 6`) and 4× Vx repository (`216 MiB`, `22,020` files, `-j 12`)

- **Vx repo (`-j 6`):** **11/11 wins**, geometric mean **1.46×** (`1.12×–2.04×`).
- **4× Vx repo (`-j 12`):** **8/8 wins**, geometric mean **1.38×** (`1.21×–1.68×`).

| Corpus / Threads | Workload | `vxgrep` (ms) | `rg 16.0.0` (ms) | Speedup | Lines |
|---|---|---:|---:|---:|---:|
| `vx_repo_j6` | `lit_rare` | 7.86 (6.87–9.65) | 11.56 (10.47–14.20) | **1.47×** | 0 |
| `vx_repo_j6` | `lit_matches` | 12.76 (8.52–17.53) | 18.34 (12.41–23.84) | **1.44×** | 61 |
| `vx_repo_j6` | `icase` | 12.17 (9.27–14.68) | 18.07 (13.17–22.80) | **1.48×** | 790 |
| `vx_repo_j6` | `teddy_4` | 9.16 (7.81–12.64) | 12.28 (10.93–19.02) | **1.34×** | 525 |
| `vx_repo_j6` | `teddy_8` | 11.40 (7.54–15.84) | 12.81 (11.69–23.03) | **1.12×** | 637 |
| `vx_repo_j6` | `regex_inner` | 10.29 (7.33–14.80) | 13.38 (10.53–18.38) | **1.30×** | 36 |
| `vx_repo_j6` | `regex_ctx_class` | 8.45 (7.68–9.83) | 17.26 (16.09–23.19) | **2.04×** | 4 |
| `vx_repo_j6` | `regex_iso_date` | 8.30 (7.91–11.13) | 14.17 (12.99–19.52) | **1.71×** | 323 |
| `vx_repo_j6` | `regex_pure_dfa` | 13.18 (12.02–16.06) | 17.83 (17.13–18.19) | **1.35×** | 238 |
| `vx_repo_j6` | `count_c` | 14.50 (6.97–18.82) | 25.35 (21.74–34.85) | **1.75×** | 3,723 |
| `vx_repo_j6` | `files_only` | 14.77 (7.96–16.41) | 18.87 (12.42–19.69) | **1.28×** | 5,505 |
| `vx_repo_4x_j12` | `lit_rare` | 16.95 (14.08–20.96) | 21.58 (17.55–29.94) | **1.27×** | 0 |
| `vx_repo_4x_j12` | `lit_matches` | 21.18 (19.41–28.01) | 25.58 (21.00–40.92) | **1.21×** | 244 |
| `vx_repo_4x_j12` | `icase` | 21.42 (17.43–27.00) | 32.90 (25.73–35.46) | **1.54×** | 3,160 |
| `vx_repo_4x_j12` | `teddy_8` | 22.84 (15.36–31.46) | 28.83 (20.77–39.02) | **1.26×** | 2,548 |
| `vx_repo_4x_j12` | `regex_inner` | 20.60 (15.35–31.60) | 25.96 (24.10–40.84) | **1.26×** | 144 |
| `vx_repo_4x_j12` | `regex_ctx_class` | 19.30 (14.19–24.25) | 31.78 (25.51–52.87) | **1.65×** | 16 |
| `vx_repo_4x_j12` | `regex_pure_dfa` | 29.77 (26.23–31.01) | 36.77 (31.66–40.97) | **1.24×** | 952 |
| `vx_repo_4x_j12` | `count_c` | 25.56 (23.14–28.15) | 43.04 (29.99–52.31) | **1.68×** | 14,892 |

### 6. Startup & peak RSS

| Metric | `vxgrep` | `rg 16.0.0` | Ratio |
|---|---:|---:|---:|
| Startup `--version` (ms) | 5.66 (4.91–5.94) | 3.79 (3.25–4.16) | 0.67× |
| Tiny single-file hit (`-n`, ms) | 6.05 (3.12–6.50) | 7.37 (6.36–7.57) | **1.22×** |
| Peak RSS: `big_204mb` (`-j 12`) | **5.16 MiB** | 210.16 MiB | **40.76× less RAM** |
| Peak RSS: `big_204mb` (`-j 1`) | 206.88 MiB | 209.69 MiB | 1.01× |
| Peak RSS: `crates_unseen` (`-j 12`) | 11.72 MiB | 8.44 MiB | 0.72× |

## Where the gain comes from

Each major optimization was measured individually against the previous build during development:

1. **Linux `--as-needed` link order in `src/jit.rs`:** Dropping unused `libmlir_c_runner_utils` / `libmlir_runner_utils` / `libvx_mlir_shims` eliminated loading `libLLVM.so.22.1`, `libMLIR.so.22.1`, `libz3.so.4`, and `libicudata.so`, cutting bare executable startup by **~15.9 ms** (`16.67 ms` -> `~0.75 ms` native).
2. **Immediate `Folder` close + single-FFI lock-free RCU `open+read+close` (`File::read_head_slice`):** Closing directory fds immediately after `getdents64` eliminated Linux kernel `dir_fd->f_count` atomic bouncing across worker threads and kept open fds within Linux's 64-fd inline `fd_array`, cutting `vx_repo_4x -j 12` from `79.83 ms` to `20.33 ms` (**-59.5 ms**, `3.93×`).
3. **Lock-free `std::sync::work_queue` + thread-local LIFO + demand-driven stealing + padded per-worker wake words:** Replacing a central ticket `Mutex` + eager queue pushing eliminated both lock convoys and glibc cross-thread `free()` arena contention, cutting `vx_repo_4x -j 4` from `56.6 ms` to `23.5 ms` (**-33.1 ms**).
4. **Per-file parallel `pread` (256 KiB line-aligned chunks) + single 8 KiB binary check:** Replaced single-threaded 204 MiB scanning (`~28–31 ms` mmap / `87.9 ms` `read_to_end`), cutting `big_204mb -j 12` literal search to **`12.01 ms`** (**17.8 GB/s**) while cutting peak RSS from `210 MiB` to **`5.16 MiB`**.
5. **Pre-multiplied 4×-unrolled Lazy DFA (`dfa_step_fast`):** Removing per-byte `IMUL` and state-flag lookups cut pure single-threaded Lazy DFA runtime on 204 MiB (`[A-Z]{6}[0-9]{3}`) to **`191.22 ms`** vs `rg`'s `278.79 ms` (**1.46× faster** single-core).
6. **64-byte AVX2 contextual anchor-byte prefilter (`PF_BYTE_CTX_*`):** Checking adjacent byte classes (`prev_bm` / `next_bm`) inline in AVX2 cut `[A-Z]{6}_[0-9]{4}` on 204 MiB from `188 ms` (`-j 1`) / `23.4 ms` (`-j 12`) to **`29.37 ms`** (`-j 1`, **9.51×** vs `rg`) and **`11.87 ms`** (`-j 12`, **23.97×** vs `rg`).
7. **Zero-call inner SIMD loops & 3-byte rare-offset Slim Teddy (`PF_TEDDY3`):** Kept SIMD vectors pinned in YMM/XMM registers with zero stack reloads, and picked the 3 rarest byte positions across `0..min_len` to skip shared literal prefixes.

## Limits

- **Regex feature scope:** `vxgrep` supports standard ASCII/UTF-8 literals, character classes, quantifiers (greedy and lazy), alternations, anchors (`^`, `$`, `\A`, `\z`), ASCII word boundaries (`\b`, `\B`), and inline flags (`(?i)`, `(?s)`, `(?m)`). It does not yet implement full Unicode character property classes (`\p{L}`), PCRE2 backreferences/lookarounds, or multiline (`-U`) regexes.
- **Unmeasured features:** Compressed file search (`-z`), colorized TTY formatting, memory-mapped huge files > 2 GiB (internal slice indexing is `i32` per chunk; files > 2 GiB work via parallel 256 KiB `pread` chunks, though single-threaded `mmap` caps at `i32` length), and cold page-cache (disk-bound) searches were not measured here.
- **Single-core AVX2 Teddy width:** Vx's safe `lookup_or_zero` SIMD primitive currently operates on `<16 x u8>` (128-bit `vpshufb`), whereas `rg`'s `aho-corasick` uses 256-bit AVX2 `vpshufb`, explaining the single-core `big_204mb -j 1` `teddy_8` loss (`0.59×`).
- **Governor:** Runs used Linux's default `powersave` governor (Intel P-state turbo ramp), which introduces run-to-run variance on short `< 20 ms` runs; alternating rounds and 7-run medians mitigate bias.

## Reproduce

```bash
./benchmarks/vx_grep/run.sh
```

Raw per-run timings are stored in [runs.csv](runs.csv), full machine and build details in [env.txt](env.txt), and suite summaries in [logs/summary.txt](logs/summary.txt).
