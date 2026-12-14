# Rust USB experiments

[简体中文](rust-usb.zh-CN.md)

Keep the Python bridge as the default. The isolated Rust bridge is worth further desktop trials for its smaller process footprint. The C3 experiment demonstrates interoperability. It adds code size and has no demonstrated playback advantage.

## Reproduce without hardware

Use Linux, stable Rust with rustfmt and Clippy, a C++23 compiler, and the existing Python environment with websockets 15.0.1. Set `CARGO_TARGET_DIR` to an absolute task-specific directory outside the checkout.

```sh
rustup target add riscv32imc-unknown-none-elf
bash rust/check.sh
```

The script checks the bounded [protocol](../rust/protocol/src/lib.rs), host C++ ABI, cross-build, and a Linux PTY echo test with two link IDs. The PTY test uses a random loopback port and a disposable token. It checks corrupt frames, the maximum payload, stale link rejection and TTY restoration. The timing loop sends 2,000 synthetic 160-byte binary messages one at a time. It measures round trips through the PTY, bridge, and WebSocket echo server. CPU time and final resident memory cover the bridge process alone.

The separate [esp-hal and Embassy probe](../rust/standalone/src/lib.rs) compiles an async C3 USB reader and a fixed four-slot queue for PAT1 audio. The caller selects a link and turn, polls reads and drains the queue on one executor. Full queues reject new packets. A compile-time 10 KiB ceiling covers the decoder and queue object only. Stack, future storage and the executor are extra. This library has no board entry point, audio output, display or wake support. Never attach this driver alongside the ESP-IDF driver.

## Optional device trial

Read the [recovery guide](recovery.md) and [replay procedure](replay-lab.md). Use only the C3 USB replay build with the 2 KiB RX ring and ESP-IDF 6.1.1. After running the script, add this CMake argument to the disposable build:

```sh
-DPASSPORT_RUST_ARCHIVE="$CARGO_TARGET_DIR/riscv32imc-unknown-none-elf/release/libpassport_c3.a"
```

Rebuild the archive after source changes. Verify `passport_encode` and `passport_kind` in the link map. Use a fresh build directory without this option for the C++ baseline. Rust encodes outbound APU1/UL2 and validates inbound UL2. C++ retains outer stream decoding, CRC checks on receive, tasks and drivers. The static library uses no allocator. Its panic path calls ESP-IDF abort.

Start the following before the first automatic request, with the serial monitor closed:

```sh
PYTHONPATH=backend python -m passport_assistant.replay_lab --reserve \
  --usb-port "$SERIAL_DEVICE" --passportd "$CARGO_TARGET_DIR/release/passportd" \
  --pcm "$FIXTURE" --subtitle "$SUBTITLE"
```

Use only a trusted executable. The launcher passes a temporary token through stdin. The Rust child accepts UL2 only, connects to loopback on a fresh hello, and uses a five-second I/O deadline. It serializes both directions, so a stalled write can delay reads. It does not support production config, TLS, or legacy bare APU1. Automatic reopening is opt-in. Stop with Ctrl+C after round 6. Repeat without `--passportd` after reboot for Python. Compare each boot separately with `tools.replay_report --device`. Restore the original application after testing.

## Measurements on 2026-12-14

Two PTY runs on one Linux host each measured Python before Rust. Rust bridge RSS was 2,960–3,012 KiB versus 27,076–27,112 KiB for Python. Rust used 70 and 90 ms of CPU time versus 440 and 490 ms. Median round trips were 115 and 183 µs versus 294 and 398 µs. Both still need the Python replay server. Process savings cannot be extrapolated to whole-service memory.

Source `2a5ffbf`, Rust 1.100.1. The C++ image occupied 2,183,536 bytes and the mixed image 2,197,408 bytes. One C3 ran the mixed image with Rust first and Python after reboot. Both used the same 11.52 s fixture and 240-byte subtitle. Each returned 192 writes on all five uninterrupted replies. Round 5 stopped after 67 sends on both. Times in milliseconds run from device reply handling to the first driver call, with maximum gaps between successive writes.

| Round | Rust first | Python first | Rust max gap | Python max gap |
| --- | ---: | ---: | ---: | ---: |
| 1 | 125.920 | 121.254 | 5.554 | 5.558 |
| 2 | 22.429 | 22.437 | 6.917 | 25.729 |
| 3 | 103.020 | 30.476 | 0.355 | 0.354 |
| 4 | 22.433 | 22.433 | 17.312 | 58.239 |
| 6 | 23.652 | 23.644 | 4.119 | 3.788 |

Four-packet prefill took 80.5 and 7.9 ms in round 3. Both waited about 1.1 ms in round 6. Sequential runs cannot establish causality. Audible onset, energy and long-term stability were not measured.

## Resident replay and recovery, 2026-12-14

Add `--watch` to the USB command above to keep the fixed replay service and Rust bridge alive until Ctrl+C or SIGTERM. The default limit remains five minutes. Use a dedicated replay device and a stable serial path. Never share the port with a regular Wi-Fi console or monitor. On device absence, serial failure or backend closure, the bridge reopens the port after 250 ms, doubling the delay to a maximum of eight seconds. It requires a fresh device hello. Partial frames, old link IDs and requests are discarded. Permissions are unchanged. The interrupted conversation does not resume.

To stage a Linux user service, first run the build script. Use a stable Python environment with the project dependencies installed. All paths must be absolute. Choose a new stable directory outside the checkout for `LAB_RELEASE`. The bundle copies the binary and replay modules and references the interpreter, audio and subtitle files. No keys are copied. Staging does not install, start or enable a service.

```sh
python -m tools.stage_passportd --target "$LAB_RELEASE" \
  --binary "$CARGO_TARGET_DIR/release/passportd" --port "$SERIAL_DEVICE" \
  --pcm "$FIXTURE" --subtitle "$SUBTITLE"
systemd-analyze --user verify "$LAB_RELEASE/passportd-lab.service"
```

In a PTY trial one process started without a device, handled node replacement and backend closure and established three sessions with zero stale uploads. A separate trial started the staged program and stopped it after the first audio packet. TTY settings were restored. The unit passed user service syntax verification. No service was enabled. Physical unplug, soak testing and permission loss remain unverified.

## Offline voice and desk demos

`bash rust/check.sh` also exercises a subset of [MOSS-Live playback receipts](https://platform.moss.cn/docs/reference/moss-live/) assuming negotiated mono 16 kHz PCM16. Synthetic audio travels through a PTY, Rust, loopback WebSocket and real Opus codecs. A virtual speaker stopped at 30 ms confirms one 20 ms chunk and reports 10 ms within the next. A second turn completes. No cloud, acoustic timing or full duplex was tested.

Run `cargo run --locked --manifest-path rust/standalone/Cargo.toml --example desk` for four synthetic tasks. Select 1–4, simulate a local choice with y or n, revise with r, reconnect with c and quit with q. Only a visible waiting revision accepts one choice. Reconnecting clears old cards. The state machine cross-builds for C3. The interactive example is host-only and never contacts agents.
