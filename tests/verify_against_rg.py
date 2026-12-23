#!/usr/bin/env python3
"""Differential verification harness: compares vxgrep byte-for-byte against ripgrep 16."""

import os
import shutil
import subprocess
import sys
import tempfile

RG = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "/tmp/rg-baseline/bin/rg")
VXGREP = os.path.abspath(sys.argv[2] if len(sys.argv) > 2 else "./build/vxgrep")
REPO_DIR = os.path.abspath(sys.argv[3] if len(sys.argv) > 3 else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run_cmd(binary, args, stdin_bytes=None, cwd=None):
    p = subprocess.run(
        [binary] + args,
        input=stdin_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=cwd,
    )
    return p.returncode, p.stdout, p.stderr


def check_case(name, args, stdin_bytes=None, cwd=None, check_stdout=True, unordered_lines=False):
    rc_rg, out_rg, err_rg = run_cmd(RG, args, stdin_bytes=stdin_bytes, cwd=cwd)
    rc_vx, out_vx, err_vx = run_cmd(VXGREP, args, stdin_bytes=stdin_bytes, cwd=cwd)

    ok = True
    reasons = []
    if rc_rg != rc_vx:
        ok = False
        reasons.append(f"exit code rg={rc_rg} vs vxgrep={rc_vx}")
    if check_stdout:
        cmp_rg = sorted(out_rg.splitlines(keepends=True)) if unordered_lines else out_rg
        cmp_vx = sorted(out_vx.splitlines(keepends=True)) if unordered_lines else out_vx
        if cmp_rg != cmp_vx:
            ok = False
            rg_lines = cmp_rg if unordered_lines else out_rg.splitlines(keepends=True)
            vx_lines = cmp_vx if unordered_lines else out_vx.splitlines(keepends=True)
            reasons.append(f"stdout differs (rg {len(rg_lines)} lines / {len(out_rg)}B vs vx {len(vx_lines)} lines / {len(out_vx)}B)")
            for i in range(min(len(rg_lines), len(vx_lines))):
                if rg_lines[i] != vx_lines[i]:
                    reasons.append(f"  first diff at line {i+1}:")
                    reasons.append(f"    rg: {rg_lines[i][:140]!r}")
                    reasons.append(f"    vx: {vx_lines[i][:140]!r}")
                    break
            else:
                if len(rg_lines) != len(vx_lines):
                    idx = min(len(rg_lines), len(vx_lines))
                    extra = rg_lines[idx] if len(rg_lines) > len(vx_lines) else vx_lines[idx]
                    who = "rg" if len(rg_lines) > len(vx_lines) else "vx"
                    reasons.append(f"  extra line at {idx+1} in {who}: {extra[:140]!r}")
    if ok:
        print(f"  PASS  {name}")
        return True
    print(f"  FAIL  {name}: " + "; ".join(reasons))
    if err_vx:
        print(f"        vx stderr: {err_vx[:200]!r}")
    return False


def main():
    failures = 0
    total = 0

    def test(name, args, stdin_bytes=None, cwd=REPO_DIR, check_stdout=True, unordered_lines=False):
        nonlocal failures, total
        total += 1
        if not check_case(
            name,
            args,
            stdin_bytes=stdin_bytes,
            cwd=cwd,
            check_stdout=check_stdout,
            unordered_lines=unordered_lines,
        ):
            failures += 1

    print(f"Verifying {VXGREP} against {RG} in {REPO_DIR}")
    print("\n=== 1. Repository tests ===")
    repo_cases = [
        ("whole_repo_files_sorted", ["--files", "--sort", "path"]),
        ("whole_repo_files_sortr", ["--files", "--sortr", "path"]),
        ("subdir_files_parent_gitignore", ["--files", "--sort", "path", "tests"]),
        ("literal_single_dir", ["--sort", "path", "lookup_or_zero", "src"]),
        ("literal_with_lineno", ["--sort", "path", "-n", "lookup_or_zero", "src"]),
        ("literal_single_file", ["-n", "lookup_or_zero", "src/prefilter.vx"]),
        ("literal_single_file_H", ["-H", "-n", "lookup_or_zero", "src/prefilter.vx"]),
        ("literal_dir_I", ["--sort", "path", "-I", "lookup_or_zero", "src"]),
        ("literal_single_byte", ["--sort", "path", "-c", "@", "src"]),
        ("literal_icase", ["--sort", "path", "-i", "-n", "atomicordering", "src"]),
        ("smart_case_lower", ["--sort", "path", "-S", "-c", "prefilterhit", "src"]),
        ("smart_case_upper", ["--sort", "path", "-S", "-c", "PrefilterHit", "src"]),
        ("fixed_strings_meta", ["--sort", "path", "-F", "-n", "Vec<u8>::new()", "src"]),
        ("teddy_alternation_4", ["--sort", "path", "-n", "AtomicI64|Mutex|WorkReceiver|PrefilterHit", "src"]),
        ("teddy_alternation_icase", ["--sort", "path", "-i", "-c", "prefilter|workreceiver|ignorerules", "src"]),
        ("multi_e_patterns", ["--sort", "path", "-n", "-e", "lookup_or_zero", "-e", "find_byte_from", "src"]),
        ("anchored_start_lit", ["--sort", "path", "-n", "^import core::", "src"]),
        ("anchored_end_lit", ["--sort", "path", "-n", "return 0;$", "src"]),
        ("word_bound_flag_w", ["--sort", "path", "-w", "-c", "pos", "src"]),
        ("word_bound_regex", ["--sort", "path", "-n", r"\bfind_byte_from\b", "src"]),
        ("line_regexp_x", ["--sort", "path", "-x", "-n", "import core::slice;", "src"]),
        ("regex_prefix_lit", ["--sort", "path", "-n", r"pub fn [a-z_]+\(", "src"]),
        ("regex_inner_lit", ["--sort", "path", "-n", r"[a-z]+_or_zero\(", "src"]),
        ("regex_class_upper", ["--sort", "path", "-n", r"\b[A-Z][A-Z0-9_]{8,}\b", "src"]),
        ("regex_struct_enum", ["--sort", "path", "-n", r"^(struct|enum)\s+[A-Z][A-Za-z0-9_]*", "src"]),
        ("contextual_byte_both_range", ["--sort", "path", "-n", r"[A-Z]{6}_[0-9]{4}", "."]),
        ("contextual_byte_iso_date", ["--sort", "path", "-n", r"[0-9]{4}-[0-9]{2}-[0-9]{2}", "benchmarks"]),
        ("contextual_byte_icase", ["--sort", "path", "-i", "-n", r"[A-Z]{6}_[0-9]{4}", "."]),
        ("pure_dfa_no_literal", ["--sort", "path", "-n", r"[A-Z]{5}[0-9]{2}", "src"]),
        ("teddy_8way_exact", ["--sort", "path", "-n", "AtomicI64|Mutex|WorkReceiver|PrefilterHit|lookup_or_zero|to_bitmask|read_head_slice|FileBatch", "."]),
        ("contextual_byte_next_only", ["--sort", "path", "-n", r"_[0-9]{4}", "."]),
        ("count_c", ["--sort", "path", "-c", "return", "src"]),
        ("count_matches", ["--sort", "path", "--count-matches", "return", "src"]),
        ("files_with_matches_l", ["--sort", "path", "-l", "to_bitmask", "src"]),
        ("files_without_match", ["--sort", "path", "--files-without-match", "lookup_or_zero", "src"]),
        ("only_matching_o_lit", ["--sort", "path", "-o", "-n", "lookup_or_zero", "src"]),
        ("only_matching_o_regex", ["--sort", "path", "-o", "-n", r"pub fn [a-z_]+", "src"]),
        ("only_matching_lazy", ["-o", "-n", r"a.*?b", "src/bytes.vx"]),
        ("only_matching_greedy", ["-o", "-n", r"a.*b", "src/bytes.vx"]),
        ("invert_match_v_c", ["--sort", "path", "-v", "-c", "fn ", "src"]),
        ("max_count_m2", ["--sort", "path", "-m", "2", "-n", "pub fn", "src"]),
        ("context_A2_B1", ["-A", "2", "-B", "1", "-n", "pub fn find_byte2", "src/prefilter.vx"]),
        ("context_C2_multi_hunk", ["-C", "2", "-n", "pub fn new", "src/glob.vx"]),
        ("byte_offset_b", ["-b", "-n", "lookup_or_zero", "src/prefilter.vx"]),
        ("column_flag", ["--column", "lookup_or_zero", "src/prefilter.vx"]),
        ("glob_include", ["--sort", "path", "-g", "*.vx", "-c", "pub fn", "."]),
        ("glob_exclude", ["--sort", "path", "-g", "!*tests*", "-c", "pub fn", "."]),
        ("type_py", ["--sort", "path", "-t", "py", "-c", "def ", "."]),
        ("type_not_py", ["--sort", "path", "-T", "py", "-c", "pub fn", "."]),
        ("max_depth_1", ["--files", "--sort", "path", "-d", "1", "."]),
        ("max_depth_2", ["--files", "--sort", "path", "-d", "2", "."]),
        ("quiet_match", ["-q", "lookup_or_zero", "src/prefilter.vx"]),
        ("quiet_nomatch", ["-q", "definitely_not_here_xyz987", "src/prefilter.vx"]),
        ("explicit_dot_path", ["--sort", "path", "-l", "lookup_or_zero", "."]),
        ("threads_1_sorted", ["-j", "1", "--sort", "path", "-n", "lookup_or_zero", "src"]),
        ("threads_8_sorted", ["-j", "8", "--sort", "path", "-n", "lookup_or_zero", "src"]),
        ("exit_nomatch", ["no_such_token_ever_99999", "src/prefilter.vx"]),
        ("exit_bad_regex", ["[unclosed", "src/prefilter.vx"]),
        ("exit_missing_path", ["foo", "/nonexistent_vxgrep_path_99999"]),
    ]
    for name, args in repo_cases:
        test(name, args, check_stdout=(not name.startswith("exit_bad") and not name.startswith("exit_missing")))

    test("parallel_sort_none_repo", ["-j", "8", "-n", "lookup_or_zero", "."], unordered_lines=True)
    test("parallel_sort_none_count", ["-j", "8", "-c", "pub fn", "src"], unordered_lines=True)

    print("\n=== 2. Stdin & -f pattern file tests ===")
    stdin_data = b"alpha 123\nbeta 456\ngamma ALPHA\nfoo bar baz\nno newline at end"
    test("stdin_literal", ["-n", "alpha"], stdin_bytes=stdin_data)
    test("stdin_icase", ["-i", "-n", "alpha"], stdin_bytes=stdin_data)
    test("stdin_explicit_dash", ["-n", "beta", "-"], stdin_bytes=stdin_data)
    test("stdin_no_trailing_nl", ["-n", "newline"], stdin_bytes=stdin_data)
    test("stdin_count", ["-c", "a"], stdin_bytes=stdin_data)

    print("\n=== 3. Large file (parallel pread > 512 KiB) & edge-case temp dir tests ===")
    tmpdir = tempfile.mkdtemp(prefix="vxgrep_verify_")
    try:
        big_path = os.path.join(tmpdir, "big.txt")
        with open(big_path, "wb") as f:
            for i in range(120000):
                if i == 4000:
                    f.write(b"LONG_" + b"x" * 10000 + b"BOUNDARY_NEEDLE_4000" + b"y" * 10000 + b"\n")
                elif i % 3731 == 0:
                    f.write(f"line_{i:06d} special_TARGET_{i} alpha_beta_gamma\n".encode())
                elif i % 5003 == 0:
                    f.write(f"line_{i:06d} handler_fn({i % 9999:04d}) end_mark\n".encode())
                else:
                    f.write(f"line_{i:06d} ordinary text padding for realistic line length\n".encode())
            f.write(b"final_line_without_nl special_TARGET_LAST")

        test("big_pread_literal", ["special_TARGET_", big_path])
        test("big_pread_literal_lineno", ["-n", "special_TARGET_", big_path])
        test("big_pread_literal_H_n", ["-H", "-n", "special_TARGET_", big_path])
        test("big_pread_long_boundary_line", ["-n", "BOUNDARY_NEEDLE_4000", big_path])
        test("big_pread_count", ["-c", "special_TARGET_", big_path])
        test("big_pread_icase_lineno", ["-i", "-n", "special_target_", big_path])
        test("big_pread_teddy_lineno", ["-n", "BOUNDARY_NEEDLE_4000|special_TARGET_LAST|end_mark", big_path])
        test("big_pread_regex_inner_lineno", ["-n", r"handler_fn\([0-9]{4}\)", big_path])
        test("big_pread_contextual_j1", ["-j", "1", "-n", r"[A-Z]{6}_[0-9]{4}", big_path])
        test("big_pread_contextual_j8", ["-j", "8", "-n", r"[A-Z]{6}_[0-9]{4}", big_path])
        test("big_pread_pure_dfa", ["-j", "4", "-n", r"[A-Z]{6}[0-9]{3}", big_path])
        test("big_pread_only_matching", ["-o", "-n", r"special_TARGET_[0-9A-Z]+", big_path])
        test("big_pread_files_with_matches", ["-l", "special_TARGET_LAST", big_path])
        test("big_pread_nomatch", ["NEVER_EXISTS_IN_BIG_FILE_XYZ", big_path])

        patfile = os.path.join(tmpdir, "pats.txt")
        with open(patfile, "wb") as f:
            f.write(b"BOUNDARY_NEEDLE_4000\nspecial_TARGET_LAST\n")
        test("pattern_file_f", ["-n", "-f", patfile, big_path])

        tree = os.path.join(tmpdir, "tree")
        os.makedirs(os.path.join(tree, ".git"))
        os.makedirs(os.path.join(tree, "sub", "deep"))
        os.makedirs(os.path.join(tree, "ignored_dir"))
        os.makedirs(os.path.join(tree, ".hidden_dir"))
        with open(os.path.join(tree, ".gitignore"), "w") as f:
            f.write("*.tmp\nignored_dir/\n!keep.tmp\n")
        with open(os.path.join(tree, "sub", ".gitignore"), "w") as f:
            f.write("*.skip\n!sub_keep.skip\n")
        with open(os.path.join(tree, "sub", ".ignore"), "w") as f:
            f.write("!override.tmp\n")
        for rel, content in [
            ("a.txt", b"needle here\n"),
            ("drop.tmp", b"needle here\n"),
            ("keep.tmp", b"needle here\n"),
            ("ignored_dir/x.txt", b"needle here\n"),
            (".hidden_file", b"needle here\n"),
            (".hidden_dir/h.txt", b"needle here\n"),
            ("sub/ok.txt", b"needle here\n"),
            ("sub/drop.skip", b"needle here\n"),
            ("sub/sub_keep.skip", b"needle here\n"),
            ("sub/override.tmp", b"needle here\n"),
            ("sub/deep/d.txt", b"needle here\n"),
            ("bin.dat", b"needle \x00 binary\n"),
        ]:
            with open(os.path.join(tree, rel), "wb") as f:
                f.write(content)
        os.symlink(os.path.join(tree, "a.txt"), os.path.join(tree, "link_to_a.txt"))

        test("tree_default_ignore", ["--sort", "path", "-n", "needle", "."], cwd=tree)
        test("tree_hidden", ["--sort", "path", "-.", "-n", "needle", "."], cwd=tree)
        test("tree_no_ignore", ["--sort", "path", "--no-ignore", "-n", "needle", "."], cwd=tree)
        test("tree_uu", ["--sort", "path", "-uu", "-n", "needle", "."], cwd=tree)
        test("tree_follow_L", ["--sort", "path", "-L", "-n", "needle", "."], cwd=tree)
        test("tree_files_only", ["--files", "--sort", "path"], cwd=tree)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    print(f"\nSummary: {total - failures}/{total} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
