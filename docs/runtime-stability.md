# Runtime stability and repeatable stress

[简体中文](runtime-stability.zh-CN.md)

**The latest eight-hour ordinary-firmware capture failed stability acceptance: it contains a Store access fault and a subsequent ROM boot header. The corrupting writer is still unknown.** See the completed observation below.

At an earlier diagnostic checkpoint, the device passed three owner-operated live rounds, including interruption and the next reply, followed by a backend restart and another successful reply. The retained record contained 90 fixed heap-check entry markers, no exact integrity-abort detail and no retained panic/corrupt-heap header at that checkpoint. **The earlier restart was not reproduced in that short checkpoint; its cause remained unknown.** LIGHT poisoning and checks change timing, and a marker is printed before its check, so this is not proof of a permanent fix or of every check completing.

## Automated host experiment

The extended run used 100 independent batches of 1,000 mock turns, real host libopus and synthetic PCM. It read no private provider configuration and called no model.

| Observation | Result |
|---|---:|
| Turns | 100,000 |
| Completed replies / cancelled turns | 66,700 / 33,300 |
| Connections | 4,200 |
| Reconnects within batches / new links between batches | 4,100 / 99 |
| Provider generators finalized | 100,000 |
| Host capture / reply Opus decodes | 100,000 / 66,700 |
| Codec instances closed | 100 / 100 |
| Wall time in this run | 320.619 s |

This is unpaced host decode/transport stress, not continuous microphone input, repeated encoder stress, real-time C3 CPU measurement or device uptime acceptance. Each batch encodes its two synthetic packets once and decodes them through repeated turns. The run overlapped other host work, so its duration is not a controlled performance benchmark. No native/Python heap trend or target memory saving is inferred from these counts.

## Reproduce without paid providers

Use the existing test environment and choose a new external report filename. The tool accepts no remote service URL or provider configuration:

```sh
PYTHONPATH=backend python tools/voice_stress.py --cycles 1000 --batches 100 --with-codec \
  --output "$DATA_ROOT/ai-passport/experiments/my-stress.json"
```

`--cycles` is bounded to 1–1,000 and `--batches` to 1–100. Without `--with-codec`, packets remain protocol-only mocks. Every batch uses new local server/session/codec ownership; cancelled-generation late output and stale controls/audio are rejected. Within-batch and between-batch links are reported separately.

For an explicitly selected private diagnostic log:

```sh
python tools/analyze_heap_checks.py "$PRIVATE_SERIAL_LOG" \
  --output "$DATA_ROOT/ai-passport/experiments/my-heap-report.json"
```

The exported report includes only known stage/label pairs and numeric counts, never raw speech, tokens, stack memory or arbitrary log text. Overlong records are bounded. Concurrent tasks can interleave markers, so adjacent stages cannot establish which earlier check passed or which writer damaged memory. An exact abort-detail count of zero can also mean the relevant detail was not retained.

## Remaining physical work

Repeat longer interactive runs and controlled reconnect/cancel cycles under ordinary timing. Continue using the checked backup/app-only workflow for diagnostic swaps. USB physical unplug/replug, sustained target heap/stack behavior and power/battery measurements remain separate acceptance tasks. See [current device status](validation-status.md), [USB recovery](usb-transport.md), [renderer experiments](deep-runtime-lab.md) and the [custom wake request](wake-word-request.md).

## Current-source follow-up and background observation

The combined revision completed another 5,000 host mock turns (five batches of 1,000): 3,335 completed replies, 1,665 cancellations, 210 connections and 205 within-batch reconnects. All mock generators finalized and all five codec instances released. This uses host libopus and synthetic PCM, reusing pre-encoded input within each batch; it is not target encoder or microphone stress.

The eight-hour capture used source `1f45bfd`. Display lifecycles and the [controlled sleep CPU comparison](display-sleep.md) are verified. **The eight-hour ordinary-firmware observation completed, but stability acceptance failed:** the retained capture contains one Store access fault followed by a ROM boot header. It ran for 28,800.016 seconds, retained 8,430,359 bytes and 5,748 heartbeat records, and passed capture-integrity verification. Capture completion is not a stability pass.

Exact-build symbols place the fault in TLSF free-list operations (`remove_free_block` / `block_locate_free` / `tlsf_malloc`). The final three pre-fault heap samples had 108,308, 108,308 and 108,176 free internal bytes, a 43,520-byte historical minimum and a 90,112-byte largest free block. This does not look like simple exhaustion, but does not identify a corrupting writer or exclude a transient allocation problem. No heap-check markers were expected in this ordinary build. Earlier short diagnostic successes do not override this failure.

Capture and completion analysis run as separate transient user services from stable external release paths, independent of task worktrees. Raw logs remain private and are not committed/uploaded; they may contain conversation text printed by the badge. Capture is bounded to eight hours/128 MiB with no reconnect. Unplug, cancellation or insufficient heartbeats are visible and cannot count as full observation. Physical serial open/close can have driver control-line effects; PTYs cannot prove reset-free hardware behavior.

The generated recorder passed eight real-PTY cases covering duration/size limits, cancellation, disconnect, empty data, changed device binding, existing readers and CLI signals. The numeric finalizer has six cases for complete/cancelled/empty/unfinished/tampered input and retry after staged-write failure. It freezes one bounded byte prefix, distinguishes observed counts from stale producer counters, atomically publishes complete reports, and checks capture integrity/numeric records/known fault headers, **never automatically accepting stability**. These are externally generated experiment artifacts: producer hashes and firmware source labels are separate, and caller labels are not device attestation.

The external `display-lifecycle-20261206` directory retains `cpu-comparison.json`, the completed `soak-8h-v1` capture and `soak-8h-report-v1` report. The bounded observer/finalizer have stopped. Raw logs remain private.

The follow-up diagnostic source adds stage `400:monitor_periodic` to the existing five-second low-priority performance monitor, outside suspended scheduling and audio/UI tasks. It uses the existing default-off `LOCAL_HEAP_CHECKS` switch: ordinary firmware remains unchecked, and diagnostic checks change timing. This can detect damage during idle periods, which interaction-only boundaries miss; it cannot guarantee detection before a crash or identify the writer. The heap-report tool now exports only fixed panic/corrupt-heap/ROM-header counts; zero never automatically accepts stability, and printed headers are observations rather than authenticated reset counts.

Root cause, repeat ordinary-timing long-run acceptance, and physical power/battery measurements remain open.

## Follow-up offline verification

The 2026-12-07 follow-up completed 10 independent host batches of 1,000 turns with real libopus and synthetic PCM: 6,670 replies, 3,330 cancellations, 420 connections, 410 within-batch reconnects and nine boundaries between independent batches. All 10,000 generators finalized and all ten codec instances released. Each batch encodes two packets once, then repeats decodes; this is not repeated microphone/encoder stress, target memory measurement or device uptime acceptance. Wall time was 54.728 seconds while firmware compilation ran concurrently, so it is not a controlled speed comparison. Private numeric output is retained under `runtime-safety-20261207/host-stress-v1.json`. See the [ownership audit and refactoring decisions](runtime-refactoring.md).

## Finite diagnostic follow-up, 2026-12-07

The already merged `10ee96e` LIGHT/periodic-check build completed a deliberately stopped 315.002-second observation: 62 heap heartbeats, 173 heap-check entry markers, no retained panic/corrupt-heap/ROM-boot header or exact integrity-abort detail. The owner confirmed three offline fixed-reply turns, interruption and a subsequent full reply, screen sleep and visual restoration. Terminal settings were restored. Entry counts do not prove every check completed; the observer ended by signal and this is not a 600-second or eight-hour pass.

Two fresh full 8 MiB backups/readback checks protected the diagnostic installation and ordinary `10ee96e` restoration. Only the app was written; identity/settings/assets were preserved. The original live backend resumed. Private artifacts remain in `periodic-heap-device-20261207`. The earlier allocator corruption remains unresolved. See [reply and troubleshooting controls](voice-ux.md) for the separate user-experience changes.

## Current diagnostic observation, 2026-12-07

The owner authorized an eight-hour current-source diagnostic. Source `e570b9a` compiled with LIGHT poisoning and periodic stage400 checks; app size is2,356,624 bytes. A fresh full8MiB backup and flash verification preceded app-only installation; boot/table/NVS/CardID/assets were preserved and checked. The bounded recorder started at2026-12-07 10:38:46UTC (18:38:46 China time). **This run is in progress, not a stability pass.**

The first frozen prefix retained76 periodic entry markers and no known panic/corrupt-heap/ROM header. Entries do not prove checks completed. Numeric baselines are retained under `stability-followup-20261207/baseline-v1`, alongside references to the ordinary49b1135 short idle sample and failed1f45bfd long capture. Different workloads and poisoning settings prevent a speedup or reliability comparison.

Independent bounded user services record and finalize from retained release paths, without task-worktree dependencies or automatic provider calls. For a complete28800-second capture, the reviewed completion workflow generates a private numeric report, makes a fresh verified full backup, and attempts guarded app-only restoration of accepted ordinary49b1135. Incomplete capture, source mismatch or failed prerequisites stop the workflow for manual review; no reconnect loop or automatic stability acceptance is provided. Private state is in `stability-followup-20261207/completion.json`; the final report and actual restoration must be inspected after completion. Cancellation or unplugging can leave the diagnostic installed.

Offline server integration now covers unavailable503, timeout and rejected credentials: each sends a safe fixed error, hides arbitrary exception text, and permits a successful next turn on the same connection. This does not replace physical failure-message or reconnect acceptance. No speculative firmware fix was made.
