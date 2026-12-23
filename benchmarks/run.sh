#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VX_DIR="${VX_DIR:-/media/user1/38EE734A3AF5BE2C/Vx/Vx/t3-5033e58d-7713911f040f2479}"
RG_BIN="${RG_BIN:-/tmp/rg-baseline/bin/rg}"
STAGE_DIR="${STAGE_DIR:-/tmp/vxgrep_stage}"
OUT_DIR="${OUT_DIR:-$REPO_ROOT/benchmarks/results/2026-12-15-i7-12700}"
ROUNDS="${ROUNDS:-7}"

cd "$REPO_ROOT"
if [ -f "$VX_DIR/config.local" ]; then
  # shellcheck disable=SC1091
  source "$VX_DIR/config.local"
fi

mkdir -p "$STAGE_DIR"
cp "$VX_DIR/target/release/libvx_std_core.so" "$STAGE_DIR/libvx_std_core.so"

VX_RUNTIME_LIB_DIR="$STAGE_DIR" "$VX_DIR/target/release/vxc" -O3 \
  --package vx_grep="$REPO_ROOT/src" \
  --no-trusted-code vx_grep \
  "$REPO_ROOT/src/main.vx" \
  --action emit-exe \
  -o "$STAGE_DIR/vxgrep"

python3 "$REPO_ROOT/benchmarks/bench.py" \
  "$VX_DIR" "$RG_BIN" "$STAGE_DIR/vxgrep" "$OUT_DIR" "$ROUNDS"
