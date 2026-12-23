SHELL := /usr/bin/env bash

VX_DIR ?= /media/user1/38EE734A3AF5BE2C/Vx/Vx/t3-5033e58d-7713911f040f2479
VXC ?= $(VX_DIR)/target/release/vxc
VX_RUNTIME_LIB_DIR ?= $(VX_DIR)/target/release
RG ?= $(shell command -v rg 2>/dev/null || echo /tmp/rg-baseline/bin/rg)
PREFIX ?= $(HOME)/.local
OPT ?= -O3

BUILD_DIR := build
BIN := $(BUILD_DIR)/vxgrep

.PHONY: all build test audit verify bench install clean

all: build

build: $(BIN)

$(BIN): src/*.vx
	@mkdir -p $(BUILD_DIR)
	@if [ -f "$(VX_DIR)/config.local" ]; then source "$(VX_DIR)/config.local"; fi; \
	VX_RUNTIME_LIB_DIR="$(VX_RUNTIME_LIB_DIR)" "$(VXC)" $(OPT) \
		--package vx_grep=src \
		--no-trusted-code vx_grep \
		src/main.vx \
		--action emit-exe \
		-o "$(BIN)"

test:
	@if [ -f "$(VX_DIR)/config.local" ]; then source "$(VX_DIR)/config.local"; fi; \
	VX_RUNTIME_LIB_DIR="$(VX_RUNTIME_LIB_DIR)" "$(VXC)" $(OPT) \
		--package vx_grep=src \
		--no-trusted-code vx_grep \
		tests/test_prefilter.vx \
		--action run-jit && \
	VX_RUNTIME_LIB_DIR="$(VX_RUNTIME_LIB_DIR)" "$(VXC)" $(OPT) \
		--package vx_grep=src \
		--no-trusted-code vx_grep \
		tests/test_regex.vx \
		--action run-jit

audit:
	@if [ -f "$(VX_DIR)/config.local" ]; then source "$(VX_DIR)/config.local"; fi; \
	"$(VXC)" \
		--package vx_grep=src \
		--no-trusted-code vx_grep \
		src/main.vx \
		--action audit

verify: build
	python3 tests/verify_against_rg.py "$(RG)" "$(abspath $(BIN))"

bench:
	VX_DIR="$(VX_DIR)" RG_BIN="$(RG)" ./benchmarks/run.sh

install:
	@mkdir -p "$(PREFIX)/bin" "$(PREFIX)/lib"
	cp "$(VX_RUNTIME_LIB_DIR)/libvx_std_core.so" "$(PREFIX)/lib/libvx_std_core.so"
	@if [ -f "$(VX_DIR)/config.local" ]; then source "$(VX_DIR)/config.local"; fi; \
	VX_RUNTIME_LIB_DIR="$(PREFIX)/lib" "$(VXC)" $(OPT) \
		--package vx_grep=src \
		--no-trusted-code vx_grep \
		src/main.vx \
		--action emit-exe \
		-o "$(PREFIX)/bin/vxgrep"
	@echo "Installed $(PREFIX)/bin/vxgrep"

clean:
	rm -rf $(BUILD_DIR)
