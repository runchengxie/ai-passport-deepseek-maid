# Whale and subtitle refresh experiment

[简体中文](render-profile.zh-CN.md)

The first controlled host experiment points to circular subtitle scrolling as a useful optimization target. Keep the five-fps whale and antialiased transparent edges while evaluating a default-off experiment that stops automatic subtitle scrolling on return to idle. Long replies remain available through the existing paginated reply review. This is not yet a measured device optimization or a higher-frame-rate release.

## Evidence recorded on 2026-12-11

The owner's ordinary `49b1135` program was identified byte-for-byte in a fresh verified 8 MiB backup. During a finite owner-operated session, two idle-state intervals reached 98–99% total CPU: LVGL used 44–45% and audio input about 45%. Later idle intervals reached 51% total CPU with LVGL near zero. Display-power state was not directly logged, so the interval difference alone cannot isolate animation from scrolling or establish power savings. The owner reported normal animation, continuous audio and successful interruption followed by another turn. These are finite interaction observations, not long-term stability acceptance. No frame presentation interval was measured.

The host probe uses actual pinned LVGL 9.5.0 and the production `CompanionFrames` reader, the existing 96×112 RGB565+A8 pack, scale 384, a 240×320 display and a four-row partial buffer. Each case advances 10 seconds of LVGL time with a long ASCII subtitle fixture. Three trials produced identical pixel-transfer counts; the table reports median host work time.

| Workload | Flushed pixels | Flush calls | Host work, µs |
|---|---:|---:|---:|
| Static character, clipped subtitle | 0 | 0 | 83 |
| Static character, scrolling subtitle | 3,781,380 | 4,560 | 71,362 |
| Five-fps animation, clipped subtitle | 1,276,800 | 1,400 | 36,986 |
| Five-fps animation, scrolling subtitle | 5,032,644 | 5,932 | 108,119 |
| Animation and scrolling, nearest sampling | 5,032,644 | 5,932 | 95,538 |

Initial display refresh is excluded. Animation cases load 50 frames. Decoder work took a median 1,819–1,941 µs across each animation case; it is a small portion of this host workload. Clipping the subtitle reduced transferred pixels by about 74.6% in this fixture. This does not establish a 74.6% reduction in device CPU, energy or SPI traffic. The synchronous host flush has no SPI latency, DMA contention, real font loading, audio or RTOS scheduling. Nearest sampling changes edge quality and is not enabled by the firmware experiment.

## Default-off device experiment

`CONFIG_LOCAL_IDLE_SUBTITLE_CLIP_EXPERIMENT` depends on the standalone C3 application and defaults to off. Enabled builds retain subtitle text but use clipping in idle. Speaking retains the existing circular scrolling behavior. Status transitions reapply the subtitle layout under the existing display lock. Menu and sleep retain their existing clipping behavior. The whale's asset format, scale, antialiasing and 200 ms frame timer are unchanged.

An actual-LVGL regression first failed because idle retained the scrolling animation. It now verifies animation cancellation, no further subtitle flushes after settling, content retention, speaking restart, 100 phase cycles, menu and sleep. Separate extracted production-status tests cover the flag enabled and disabled. Existing sleep regressions cover the default behavior.

Before adoption, compare same-source ordinary and experimental builds on the device, using the same long reply, brightness, wake mode and display timeout. Record steady-state idle and speaking CPU separately from transition intervals, internal heap/largest block, audio continuity and interruption/review behavior. Measure frame presentation intervals before increasing FPS. A fresh verified backup precedes each application-only write; preserve boot, partition table, NVS, identity and assets. Restore the ordinary application after acceptance experiments unless the owner selects the new behavior.

## Reproduction and retained records

Run `python tools/whale_refresh_probe.py --help`. Supply the pinned LVGL source, the library/config directory produced by `tools/lvgl_custom_draw_probe.py`, the WHALE02 pack and a fresh output directory under the owning data root. The tool checks the vendor tree and config against the library's retained report, generates its own Flash adapter, runs three trials and records hashes of the binary, library, fixture and source. Build the existing local standalone WakeNet variant with ESP-IDF 6.1.1; use the recorded experiment flag in a separate disposable build snapshot, never edit a shared build's generated configuration.

Private inputs, capture logs, backup and numeric reports remain outside Git. Task records are under `experiments/render-profile-20261211` in the AI Passport data root; the preceding physical capture is under `experiments/physical-baseline-20261211`. Do not upload logs containing conversation text. The task worktree belongs to the owner-assigned rendering investigation, starts from `6689391`, and can retire after reviewed integration and cleanup. SDK dependencies and retained data are independent of the worktree and must remain available for reproduction and recovery.
