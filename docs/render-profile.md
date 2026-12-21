# Whale and subtitle refresh experiment

[简体中文](render-profile.zh-CN.md)

The first controlled host experiment points to circular subtitle scrolling as a useful optimization target. Keep the five-fps whale and antialiased transparent edges while evaluating a default-off experiment that stops automatic subtitle scrolling on return to idle. Long replies remain available through the existing paginated reply review. A finite same-source device comparison also reduced post-reply idle CPU. The experiment remains default-off; speaking CPU and intermittent audio pops remain unresolved. No higher-frame-rate release is claimed.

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

Initial display refresh is excluded. Animation cases load 50 frames. Decoder work took a median 1,742–1,857 µs across each animation case; it is a small portion of this host workload. Clipping the subtitle reduced transferred pixels by about 74.6% in this fixture. This does not establish a 74.6% reduction in device CPU, energy or SPI traffic. The synchronous host flush has no SPI latency, DMA contention, real font loading, audio or RTOS scheduling. Nearest sampling changes edge quality and is not enabled by the firmware experiment.

## Finite device comparison

Ordinary and opt-in builds from `b3d4a5295748848fabfe3f6d4e0b16ed8fdc9909` compiled with ESP-IDF 6.1.1. App sizes were 2,353,280 and 2,353,312 bytes. Each application-only installation followed a new full verified 8 MiB backup; full expected-Flash verification confirmed all other regions unchanged. An initial installation attempt stopped before writing because settings had changed after a reboot. A fresh backup without an intervening boot resolved that prerequisite without weakening the guard.

| Observation | Ordinary | Idle clipping experiment |
|---|---:|---:|
| First four idle-endpoint intervals after reply transition: total CPU | 98–99% | 83–84% |
| LVGL in those intervals | 44–45% | 30–31% |
| Audio input in those intervals | 45–46% | 45% |
| Speaking-endpoint intervals: total CPU | 91–94% (2 samples) | 90–94% (3 samples) |
| Largest observed gap between output calls | 128,733 µs | 278,803 µs |

The four post-reply samples span approximately 20 seconds after the sampled speaking-to-idle transition. State endpoints match; hidden within-interval transitions are not ruled out. Responses and network delivery were not byte-identical controlled inputs, and there was one turn per firmware in this pair. These ranges are observations, not a general speedup estimate. The owner confirmed that the experimental subtitle stopped, but sentence-internal pops remained. Five-fps character playback was not increased; actual presentation cadence was not measured. After a fresh verified backup, the accepted ordinary `49b1135` application was restored app-only and the full expected Flash image verified. The owner's current settings were retained.

### Audio pops remain open

The owner reported pops at maximum volume with a full battery and USB connected, and reproduced them around half volume on both ordinary and experimental builds. This excludes maximum-volume-only distortion as a sufficient explanation; it does not rule out hardware or source-audio artifacts. Numeric playback logs show the output-call gaps above, with no retained decode-full records or transport/decode rejection counters in these captures. These are rate-limited observations, not proof of zero failures.

The board uses ES8311 at 16 kHz and six 240-frame I2S DMA descriptors. Their nominal capacity is 90 ms. The measured 128.7/278.8 ms call gaps therefore justify investigating buffer starvation, but no direct I2S underrun counter or acoustic timestamp was captured. Do not identify a particular pop's cause from those maxima alone. No software PCM amplification is present in this codec's Write path. Backend packet pacing currently waits 60 ms after yielding a 60 ms packet; upstream jitter and consumer work still need to be measured separately from decoding/output scheduling. Bounded prebuffering and deadline-based pacing are follow-up candidates, not installed fixes. The subtitle experiment leaves speaking scrolling and audio code unchanged, so its idle savings must not be described as an audio fix.

## Default-off device experiment

`CONFIG_LOCAL_IDLE_SUBTITLE_CLIP_EXPERIMENT` depends on the standalone C3 application and defaults to off. Enabled builds retain subtitle text but use clipping in idle. Speaking retains the existing circular scrolling behavior. Status transitions reapply the subtitle layout under the existing display lock. Menu and sleep retain their existing clipping behavior. The whale's asset format, scale, antialiasing and 200 ms frame timer are unchanged.

An actual-LVGL regression first failed because idle retained the scrolling animation. It now verifies animation cancellation, no further subtitle flushes after settling, content retention, speaking restart, 100 phase cycles, menu and sleep. Separate extracted production-status tests cover the flag enabled and disabled. Existing sleep regressions cover the default behavior.

Before adoption, compare same-source ordinary and experimental builds on the device, using the same long reply, brightness, wake mode and display timeout. Record steady-state idle and speaking CPU separately from transition intervals, internal heap/largest block, audio continuity and interruption/review behavior. Measure frame presentation intervals before increasing FPS. A fresh verified backup precedes each application-only write; preserve boot, partition table, NVS, identity and assets. Restore the ordinary application after acceptance experiments unless the owner selects the new behavior.

## Reproduction and retained records

Run `python tools/whale_refresh_probe.py --help`. Supply the pinned LVGL source, the library/config directory produced by `tools/lvgl_custom_draw_probe.py`, the WHALE02 pack and a fresh output directory under the owning data root. The tool checks the vendor tree and config against the library's retained report, generates its own Flash adapter, runs three trials and records hashes of the binary, library, fixture and source. Build the existing local standalone WakeNet variant with ESP-IDF 6.1.1; use the recorded experiment flag in a separate disposable build snapshot, never edit a shared build's generated configuration.

Private inputs, capture logs, backup and numeric reports remain outside Git. Task records are under `experiments/render-profile-20261211` in the AI Passport data root; the preceding physical capture is under `experiments/physical-baseline-20261211`. Do not upload logs containing conversation text. The task worktree belongs to the owner-assigned rendering investigation, starts from `6689391`, and can retire after reviewed integration and cleanup. SDK dependencies and retained data are independent of the worktree and must remain available for reproduction and recovery.
