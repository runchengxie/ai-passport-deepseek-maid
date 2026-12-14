#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${CARGO_TARGET_DIR:?Set an absolute external Cargo build directory}"
export PYTHONPATH="$PWD/backend:$PWD"
(
  cd rust
  cargo fmt --all --check
  cargo test --locked
  cargo clippy --locked --all-targets -- -D warnings
  cargo build --locked --release -p passportd -p passport-c3
  cargo build --locked --release --target riscv32imc-unknown-none-elf -p passport-c3
)
c++ -std=c++23 -Wall -Wextra -Werror -DPASSPORT_RUST_WIRE=1 -Ifirmware/main rust/c3/ffi_test.cc \
  "$CARGO_TARGET_DIR/release/libpassport_c3.a" -ldl -lpthread -o "$CARGO_TARGET_DIR/ffi-test"
"$CARGO_TARGET_DIR/ffi-test"
python -m tools.rust_bridge_probe "$CARGO_TARGET_DIR/release/passportd"
python -m tools.passportd_recovery "$CARGO_TARGET_DIR/release/passportd"
python -m tools.passportd_service_probe "$CARGO_TARGET_DIR/release/passportd"
python -m tools.moss_gateway_probe "$CARGO_TARGET_DIR/release/passportd"
(
  cd rust/standalone
  cargo fmt --check
  cargo test --locked --all-targets
  cargo build --locked --release --target riscv32imc-unknown-none-elf
  cargo clippy --locked --release --target riscv32imc-unknown-none-elf -- -D warnings
)
