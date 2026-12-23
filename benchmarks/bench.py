#!/usr/bin/env python3
"""Policy-compliant benchmark harness comparing vxgrep against ripgrep 16.0.0.

Follows docs/benchmarking_policy.md:
  - Alternating rounds (rg/vx, vx/rg, ...) after warmup
  - Exact stdout + exit code verification on every workload
  - All runs preserved in runs.csv (median, min, max, geometric mean, win counts)
  - CPU idle check before each workload and load/idle recording per run
  - Peak RSS measurement via /usr/bin/time -v
  - Includes a held-out unseen corpus (/home/user1/.cargo/registry/src)
"""

import csv
import math
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import time


def read_cpu_stat():
    with open("/proc/stat", "r") as f:
        parts = f.readline().split()
    vals = [int(x) for x in parts[1:]]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    total = sum(vals)
    return idle, total


def sample_cpu_idle(window_s=0.25):
    i1, t1 = read_cpu_stat()
    time.sleep(window_s)
    i2, t2 = read_cpu_stat()
    dt = max(1, t2 - t1)
    return 100.0 * (i2 - i1) / dt


def wait_for_idle(min_idle=85.0, max_wait_s=10.0):
    deadline = time.monotonic() + max_wait_s
    idle = sample_cpu_idle(0.2)
    while idle < min_idle and time.monotonic() < deadline:
        idle = sample_cpu_idle(0.3)
    return idle


def load_1m():
    try:
        return os.getloadavg()[0]
    except OSError:
        return -1.0


def run_once(exe, args):
    t0 = time.perf_counter()
    p = subprocess.run([exe] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    t1 = time.perf_counter()
    return (t1 - t0) * 1000.0, p.returncode, p.stdout, p.stderr


def measure_peak_rss_kb(exe, args):
    p = subprocess.run(
        ["/usr/bin/time", "-v", exe] + args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    m = re.search(rb"Maximum resident set size \(kbytes\):\s*(\d+)", p.stderr)
    return int(m.group(1)) if m else -1


def geom_mean(vals):
    if not vals:
        return 1.0
    return math.exp(sum(math.log(v) for v in vals) / len(vals))


def collect_env(repo_root, out_dir, rg_bin, vx_bin, vx_lib_dir):
    def cmd_out(cmd):
        try:
            p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            return p.stdout.strip()
        except Exception as e:
            return f"<error: {e}>"

    cpu_model = ""
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    cpu_model = line.split(":", 1)[1].strip()
                    break
    except OSError:
        pass

    gov = ""
    try:
        with open("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor") as f:
            gov = f.read().strip()
    except OSError:
        gov = "unknown"

    mem_total = ""
    try:
        with open("/proc/meminfo") as f:
            mem_total = f.readline().strip()
    except OSError:
        pass

    # Stripped sizes for fair comparison
    stage_tmp = os.path.join(vx_lib_dir, "size_check")
    os.makedirs(stage_tmp, exist_ok=True)
    vx_strip = os.path.join(stage_tmp, "vxgrep_stripped")
    rg_strip = os.path.join(stage_tmp, "rg_stripped")
    shutil.copy2(vx_bin, vx_strip)
    shutil.copy2(rg_bin, rg_strip)
    subprocess.run(["strip", vx_strip], check=True)
    subprocess.run(["strip", rg_strip], check=True)

    vx_size = os.path.getsize(vx_bin)
    vx_strip_size = os.path.getsize(vx_strip)
    rg_size = os.path.getsize(rg_bin)
    rg_strip_size = os.path.getsize(rg_strip)
    vx_so = os.path.join(vx_lib_dir, "libvx_std_core.so")
    vx_so_size = os.path.getsize(vx_so) if os.path.exists(vx_so) else 0

    vx_sections = cmd_out(["readelf", "-SW", vx_bin])
    rg_sections = cmd_out(["readelf", "-SW", rg_strip])

    # Resolve rg default thread count on a directory
    rg_debug = cmd_out([rg_bin, "--debug", "NONEXISTENT_XYZ", "/tmp/vxgrep_ext4_repo"])
    rg_threads_line = next(
        (l for l in rg_debug.splitlines() if "using " in l and "thread" in l), "unknown"
    )

    lines = [
        f"date_utc: {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}",
        f"hostname: {platform.node()}",
        f"os: {platform.platform()}",
        f"kernel: {cmd_out(['uname', '-a'])}",
        f"cpu_model: {cpu_model}",
        f"cpu_logical: {os.cpu_count()}",
        f"cpu_governor: {gov}",
        f"memory: {mem_total}",
        f"git_commit: {cmd_out(['git', '-C', repo_root, 'rev-parse', 'HEAD'])}",
        f"git_branch: {cmd_out(['git', '-C', repo_root, 'rev-parse', '--abbrev-ref', 'HEAD'])}",
        f"vxc_version: {cmd_out([os.path.join(repo_root, 'target/release/vxc'), '--version'])}",
        f"vxgrep_version: {cmd_out([vx_bin, '--version'])}",
        f"rg_version: {cmd_out([rg_bin, '--version'])}",
        f"clang_version: {cmd_out(['clang', '--version']).splitlines()[0]}",
        f"rg_auto_threads: {rg_threads_line}",
        f"vxgrep_auto_threads: min(logical_cpus, 12) = {min(os.cpu_count() or 1, 12)}",
        f"vxgrep_size_bytes: {vx_size} (stripped: {vx_strip_size}), libvx_std_core.so: {vx_so_size}",
        f"rg_size_bytes: {rg_size} (stripped: {rg_strip_size})",
        "",
        "=== df -T ===",
        cmd_out(["df", "-T", repo_root, "/tmp", "/home/user1/.cargo/registry/src"]),
        "",
        "=== ldd vxgrep ===",
        cmd_out(["ldd", vx_bin]),
        "",
        "=== ldd rg ===",
        cmd_out(["ldd", rg_bin]),
        "",
        "=== vxgrep sections (.text / .eh_frame) ===",
        "\n".join(l for l in vx_sections.splitlines() if any(k in l for k in ["Name", ".text", ".eh_frame"])),
        "",
        "=== rg stripped sections (.text / .eh_frame) ===",
        "\n".join(l for l in rg_sections.splitlines() if any(k in l for k in ["Name", ".text", ".eh_frame"])),
    ]
    shutil.rmtree(stage_tmp, ignore_errors=True)
    with open(os.path.join(out_dir, "env.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    return {
        "vx_size": vx_size,
        "vx_strip_size": vx_strip_size,
        "vx_so_size": vx_so_size,
        "rg_size": rg_size,
        "rg_strip_size": rg_strip_size,
    }


def main():
    repo_root = os.path.abspath(sys.argv[1])
    rg_bin = os.path.abspath(sys.argv[2])
    vx_bin = os.path.abspath(sys.argv[3])
    out_dir = os.path.abspath(sys.argv[4])
    rounds = int(sys.argv[5]) if len(sys.argv) > 5 else 7

    os.makedirs(os.path.join(out_dir, "logs"), exist_ok=True)
    vx_lib_dir = os.path.dirname(vx_bin)

    print(f"Recording environment into {out_dir}/env.txt ...")
    size_info = collect_env(repo_root, out_dir, rg_bin, vx_bin, vx_lib_dir)

    crates_dir = "/home/user1/.cargo/registry/src"
    ext4_repo = "/tmp/vxgrep_ext4_repo"
    big_repo = "/tmp/vxgrep_big_repo"
    big_file = "/tmp/vxgrep_bench_200mb.txt"

    # Define all benchmark suites.
    # Tuple: (suite, name, args, ordered_stdout)
    workloads = [
        # --- Suite 1: Held-out unseen Rust crates corpus (136 MiB / 9,662 files, ext4), default threads (12) ---
        ("crates_unseen_j12", "lit_rare", ["-j", "12", "NONEXISTENT_NEEDLE_XYZ_999", crates_dir], False),
        ("crates_unseen_j12", "lit_common", ["-j", "12", "unsafe fn", crates_dir], False),
        ("crates_unseen_j12", "lit_lineno", ["-j", "12", "-n", "pub struct ", crates_dir], False),
        ("crates_unseen_j12", "icase", ["-j", "12", "-i", "atomicordering", crates_dir], False),
        ("crates_unseen_j12", "teddy_4", ["-j", "12", "AtomicUsize|MutexGuard|RwLockReadGuard|Condvar", crates_dir], False),
        ("crates_unseen_j12", "teddy_8", ["-j", "12", "AtomicUsize|MutexGuard|RwLockReadGuard|Condvar|HashMap|BTreeMap|VecDeque|BinaryHeap", crates_dir], False),
        ("crates_unseen_j12", "regex_inner", ["-j", "12", r"[a-z]+_or_else\(", crates_dir], False),
        ("crates_unseen_j12", "regex_ctx_class", ["-j", "12", r"[A-Z]{6}_[0-9]{4}", crates_dir], False),
        ("crates_unseen_j12", "regex_iso_date", ["-j", "12", r"[0-9]{4}-[0-9]{2}-[0-9]{2}", crates_dir], False),
        ("crates_unseen_j12", "regex_pure_dfa", ["-j", "12", r"[A-Z]{6}[0-9]{3}", crates_dir], False),

        # --- Suite 2: Held-out unseen Rust crates corpus, single-threaded (-j 1) ---
        ("crates_unseen_j1", "lit_rare", ["-j", "1", "NONEXISTENT_NEEDLE_XYZ_999", crates_dir], False),
        ("crates_unseen_j1", "icase", ["-j", "1", "-i", "atomicordering", crates_dir], False),
        ("crates_unseen_j1", "teddy_8", ["-j", "1", "AtomicUsize|MutexGuard|RwLockReadGuard|Condvar|HashMap|BTreeMap|VecDeque|BinaryHeap", crates_dir], False),
        ("crates_unseen_j1", "regex_inner", ["-j", "1", r"[a-z]+_or_else\(", crates_dir], False),
        ("crates_unseen_j1", "regex_ctx_class", ["-j", "1", r"[A-Z]{6}_[0-9]{4}", crates_dir], False),
        ("crates_unseen_j1", "regex_pure_dfa", ["-j", "1", r"[A-Z]{6}[0-9]{3}", crates_dir], False),

        # --- Suite 3: Vx repo mirror (54 MiB / 5,505 files, ext4), -j 6 and -j 12 ---
        ("vx_repo_j6", "lit_rare", ["-j", "6", "NONEXISTENT_NEEDLE_XYZ_999", ext4_repo], False),
        ("vx_repo_j6", "lit_matches", ["-j", "6", "lookup_or_zero", ext4_repo], False),
        ("vx_repo_j6", "icase", ["-j", "6", "-i", "atomicordering", ext4_repo], False),
        ("vx_repo_j6", "teddy_4", ["-j", "6", "AtomicI64|MutexGuard|WorkReceiver|FoldHasher", ext4_repo], False),
        ("vx_repo_j6", "teddy_8", ["-j", "6", "AtomicI64|MutexGuard|WorkReceiver|FoldHasher|lookup_or_zero|to_bitmask|read_head_slice|FileBatch", ext4_repo], False),
        ("vx_repo_j6", "regex_inner", ["-j", "6", r"[a-z]+_or_zero\(", ext4_repo], False),
        ("vx_repo_j6", "regex_ctx_class", ["-j", "6", r"[A-Z]{6}_[0-9]{4}", ext4_repo], False),
        ("vx_repo_j6", "regex_iso_date", ["-j", "6", r"[0-9]{4}-[0-9]{2}-[0-9]{2}", ext4_repo], False),
        ("vx_repo_j6", "regex_pure_dfa", ["-j", "6", r"[A-Z]{6}[0-9]{3}", ext4_repo], False),
        ("vx_repo_j6", "count_c", ["-j", "6", "-c", "fn main", ext4_repo], False),
        ("vx_repo_j6", "files_only", ["-j", "6", "--files", ext4_repo], False),

        # --- Suite 4: 4x Vx repo mirror (216 MiB / 22,020 files, ext4), default threads (-j 12) ---
        ("vx_repo_4x_j12", "lit_rare", ["-j", "12", "NONEXISTENT_NEEDLE_XYZ_999", big_repo], False),
        ("vx_repo_4x_j12", "lit_matches", ["-j", "12", "lookup_or_zero", big_repo], False),
        ("vx_repo_4x_j12", "icase", ["-j", "12", "-i", "atomicordering", big_repo], False),
        ("vx_repo_4x_j12", "teddy_8", ["-j", "12", "AtomicI64|MutexGuard|WorkReceiver|FoldHasher|lookup_or_zero|to_bitmask|read_head_slice|FileBatch", big_repo], False),
        ("vx_repo_4x_j12", "regex_inner", ["-j", "12", r"[a-z]+_or_zero\(", big_repo], False),
        ("vx_repo_4x_j12", "regex_ctx_class", ["-j", "12", r"[A-Z]{6}_[0-9]{4}", big_repo], False),
        ("vx_repo_4x_j12", "regex_pure_dfa", ["-j", "12", r"[A-Z]{6}[0-9]{3}", big_repo], False),
        ("vx_repo_4x_j12", "count_c", ["-j", "12", "-c", "fn main", big_repo], False),

        # --- Suite 5: 204.1 MiB single real-code file (ext4), default threads (-j 12, parallel pread) ---
        ("big_204mb_j12", "lit_rare", ["-j", "12", "NONEXISTENT_NEEDLE_XYZ_999", big_file], True),
        ("big_204mb_j12", "lit_rare_n", ["-j", "12", "-n", "NONEXISTENT_NEEDLE_XYZ_999", big_file], True),
        ("big_204mb_j12", "lit_matches_n", ["-j", "12", "-n", "lookup_or_zero", big_file], True),
        ("big_204mb_j12", "icase", ["-j", "12", "-i", "nonexistent_needle_xyz_999", big_file], True),
        ("big_204mb_j12", "teddy_8", ["-j", "12", "NONEXISTENT_A1|NONEXISTENT_B2|NONEXISTENT_C3|NONEXISTENT_D4|NONEXISTENT_E5|NONEXISTENT_F6|NONEXISTENT_G7|NONEXISTENT_H8", big_file], True),
        ("big_204mb_j12", "regex_inner", ["-j", "12", r"[a-z]+_NEEDLE_XYZ_999\(", big_file], True),
        ("big_204mb_j12", "regex_ctx_class", ["-j", "12", r"[A-Z]{6}_[0-9]{4}", big_file], True),
        ("big_204mb_j12", "regex_iso_date", ["-j", "12", r"[0-9]{4}-[0-9]{2}-[0-9]{2}", big_file], True),
        ("big_204mb_j12", "regex_pure_dfa", ["-j", "12", r"[A-Z]{6}[0-9]{3}", big_file], True),
        ("big_204mb_j12", "count_common", ["-j", "12", "-c", "lookup_or_zero", big_file], True),

        # --- Suite 6: 204.1 MiB single real-code file (ext4), single-threaded (-j 1, zero-copy mmap) ---
        ("big_204mb_j1", "lit_rare", ["-j", "1", "NONEXISTENT_NEEDLE_XYZ_999", big_file], True),
        ("big_204mb_j1", "icase", ["-j", "1", "-i", "nonexistent_needle_xyz_999", big_file], True),
        ("big_204mb_j1", "teddy_8", ["-j", "1", "NONEXISTENT_A1|NONEXISTENT_B2|NONEXISTENT_C3|NONEXISTENT_D4|NONEXISTENT_E5|NONEXISTENT_F6|NONEXISTENT_G7|NONEXISTENT_H8", big_file], True),
        ("big_204mb_j1", "regex_ctx_class", ["-j", "1", r"[A-Z]{6}_[0-9]{4}", big_file], True),
        ("big_204mb_j1", "regex_pure_dfa", ["-j", "1", r"[A-Z]{6}[0-9]{3}", big_file], True),

        # --- Suite 7: Startup / minimal invocation latency ---
        ("startup", "version_flag", ["--version"], False),
        ("startup", "tiny_file_hit", ["-n", "lookup_or_zero", os.path.join(ext4_repo, "stdlib/core/simd.vx")], True),
    ]

    csv_path = os.path.join(out_dir, "runs.csv")
    summary_rows = []

    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["suite", "workload", "round", "order", "program", "wall_ms", "exit_code", "out_bytes", "out_lines", "idle_pct", "load_1m"])

        for suite, name, args, ordered in workloads:
            idle_before = wait_for_idle(min_idle=80.0, max_wait_s=5.0)
            # Warmup + strict output parity check
            _, rrc, rout, rerr = run_once(rg_bin, args)
            _, vrc, vout, verr = run_once(vx_bin, args)
            if name != "version_flag":
                if rrc != vrc:
                    raise SystemExit(f"EXIT CODE MISMATCH on {suite}/{name}: rg={rrc} vx={vrc}\nrg_err={rerr}\nvx_err={verr}")
                if ordered:
                    if rout != vout:
                        raise SystemExit(f"ORDERED STDOUT MISMATCH on {suite}/{name}: rg={len(rout)}B vx={len(vout)}B")
                else:
                    if sorted(rout.splitlines()) != sorted(vout.splitlines()):
                        raise SystemExit(
                            f"UNORDERED STDOUT MISMATCH on {suite}/{name}: rg={len(rout.splitlines())}L vx={len(vout.splitlines())}L"
                        )

            rg_times = []
            vx_times = []
            for r in range(rounds):
                pair = [("rg", rg_bin, rg_times), ("vxgrep", vx_bin, vx_times)] if r % 2 == 0 else [("vxgrep", vx_bin, vx_times), ("rg", rg_bin, rg_times)]
                order_tag = "rg_first" if r % 2 == 0 else "vx_first"
                for prog, exe, bucket in pair:
                    ms, rc, out, _ = run_once(exe, args)
                    bucket.append(ms)
                    w.writerow([
                        suite,
                        name,
                        r + 1,
                        order_tag,
                        prog,
                        f"{ms:.3f}",
                        rc,
                        len(out),
                        len(out.splitlines()),
                        f"{idle_before:.1f}",
                        f"{load_1m():.2f}",
                    ])

            rm = statistics.median(rg_times)
            vm = statistics.median(vx_times)
            ratio = rm / vm
            out_lines = len(vout.splitlines())
            summary_rows.append({
                "suite": suite,
                "workload": name,
                "vx_med": vm,
                "vx_min": min(vx_times),
                "vx_max": max(vx_times),
                "rg_med": rm,
                "rg_min": min(rg_times),
                "rg_max": max(rg_times),
                "ratio": ratio,
                "lines": out_lines,
                "args": " ".join(args),
            })
            print(
                f"[{suite:17s}] {name:16s}  vx={vm:7.2f}ms ({min(vx_times):6.2f}..{max(vx_times):6.2f})  "
                f"rg={rm:7.2f}ms ({min(rg_times):6.2f}..{max(rg_times):6.2f})  speedup={ratio:5.2f}x  lines={out_lines}",
                flush=True,
            )

    # Peak RSS comparison on 204 MiB single file and 136 MiB unseen crates corpus
    rss_rows = []
    for label, args in [
        ("big_204mb_j12_lit_rare", ["-j", "12", "NONEXISTENT_NEEDLE_XYZ_999", big_file]),
        ("big_204mb_j1_lit_rare", ["-j", "1", "NONEXISTENT_NEEDLE_XYZ_999", big_file]),
        ("crates_unseen_j12_lit_rare", ["-j", "12", "NONEXISTENT_NEEDLE_XYZ_999", crates_dir]),
    ]:
        vx_rss = measure_peak_rss_kb(vx_bin, args)
        rg_rss = measure_peak_rss_kb(rg_bin, args)
        rss_rows.append((label, vx_rss, rg_rss))
        print(f"[RSS] {label:28s}  vx={vx_rss/1024:.2f} MiB  rg={rg_rss/1024:.2f} MiB  ratio={rg_rss/max(1, vx_rss):.2f}x", flush=True)

    # Save machine-readable summary log
    summary_log = os.path.join(out_dir, "logs", "summary.txt")
    with open(summary_log, "w") as f:
        suites_seen = []
        for row in summary_rows:
            if row["suite"] not in suites_seen:
                suites_seen.append(row["suite"])
        for s in suites_seen:
            srows = [r for r in summary_rows if r["suite"] == s]
            ratios = [r["ratio"] for r in srows]
            wins = sum(1 for x in ratios if x > 1.0)
            f.write(
                f"\n=== {s} ({wins}/{len(srows)} wins, geomean {geom_mean(ratios):.2f}x, "
                f"range {min(ratios):.2f}x..{max(ratios):.2f}x) ===\n"
            )
            for r in srows:
                f.write(
                    f"  {r['workload']:16s}  vx={r['vx_med']:7.2f}ms ({r['vx_min']:6.2f}-{r['vx_max']:6.2f})  "
                    f"rg={r['rg_med']:7.2f}ms ({r['rg_min']:6.2f}-{r['rg_max']:6.2f})  "
                    f"ratio={r['ratio']:5.2f}x  lines={r['lines']}\n"
                )
        f.write("\n=== Peak RSS ===\n")
        for label, vx_rss, rg_rss in rss_rows:
            f.write(f"  {label:28s}  vx={vx_rss} KiB ({vx_rss/1024:.2f} MiB)  rg={rg_rss} KiB ({rg_rss/1024:.2f} MiB)\n")
        f.write("\n=== Sizes ===\n")
        for k, v in size_info.items():
            f.write(f"  {k}: {v}\n")

    print(f"\nDone! Wrote {csv_path} and {summary_log}")


if __name__ == "__main__":
    main()
