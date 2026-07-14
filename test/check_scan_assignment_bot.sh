#!/usr/bin/env bash
set -euo pipefail

export BINDGEN_EXTRA_CLANG_ARGS="-I/usr/lib/gcc/x86_64-linux-gnu/13/include -I/usr/include"
cargo check --manifest-path rust_upi_bot/Cargo.toml
