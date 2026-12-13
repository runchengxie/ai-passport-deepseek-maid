# C3 speech pages and audio timing

[简体中文](c3-lab.zh-CN.md)

2026-12-13. Prioritize hardware comparisons of paged subtitles and deadline pacing. Both experiments default off. These host results leave the device and running services unchanged. Audio pops, heap corruption and battery life remain open. The baseline was `a1247b5`. Local results belong under `DATA_ROOT/ai-passport/experiments/c3-lab-20261213`.

## Display

Repeat the [refresh probe](render-profile.md) with the same arguments. Three runs of actual LVGL 9.5.0 produced identical pixel counts over ten simulated seconds with a long ASCII fixture and synchronous four-row buffer.

| Scenario | Pixels flushed | Reduction from first row |
|---|---:|---:|
| 5 fps, circular scroll | 5,032,644 | — |
| 5 fps, page every 3 seconds if available | 1,316,604 | 73.8% |
| 2.5 fps, stationary text | 638,400 | 87.3% |

Add `CONFIG_LOCAL_PAGED_SPEECH_EXPERIMENT=y` to the standalone C3 WakeNet variant in a disposable build snapshot with the previous idle clipping experiment disabled. ESP-IDF 6.1.1 built a 2,353,888-byte application. Compact combined assets would occupy 4,062,178 bytes. Never flash the generic merged image. Follow the [backup and recovery procedure](recovery.md) for hardware trials.

During speech, a status update advances the page after at least three seconds. Speech pages flatten newlines to spaces. Manual review retains original line breaks within its 1,024-byte limit. Pages do not track spoken words and playback may end before the last page. The idle interval changes from 200 to 400 ms, slowing the motion. Other phases retain 200 ms. Host pixel counts cannot predict device CPU or power.

## Assets

Run `python -m tools.whale_delta_probe "$WHALE_PACK"` on the WHALE02 pack. Across 200 frames in four clips including each wraparound, per-clip mean RGB565 or alpha changes cover 27.69–43.08% of pixels. One bounding box covers 75.37–80.32% and 8×8 tiles cover 63.80–68.29%. These source areas exclude scaling, antialiasing margins and tile overhead.

The pack occupies 2,608,098 bytes. Level 1 zlib estimates were 2,194,452 bytes for independent frames and 1,896,055 for XOR deltas with a key every ten frames. Nearest-neighbor 1.5× scaling gave 2,964,527 and 2,648,204 bytes respectively. Estimates include the existing index size and verify every reconstructed frame. Nearest sampling changes quality. Keep the current assets pending device memory, decode and seeking tests.

## Audio

Run `PYTHONPATH=backend python -m tools.playback_probe`. The consumer waits 3 ms per real Opus packet over 50 silent 60 ms frames. In one host run, the last packet's offset from the first plus 2,940 ms fell from +268.53 to +0.79 ms. On an isolated offline backend, set `PASSPORT_LAB_PACING=deadline` for monotonic pacing or `lead60` for one extra startup packet. Unset it for normal behavior. Sending ahead does not guarantee device prebuffering. A simulated 150 ms stall after packet 20 still left a roughly 151 ms maximum gap in both experiments.

Vary one factor per device trial. Replay identical offline audio with normal timing and each alternative, then compare display modes separately at fixed brightness, volume and wake settings. Record underruns, queue depths and pop timestamps. Check interruption, reconnect, review, minimum heap, CPU and power. Direct underrun counters and event correlation remain future work.

## Desk mode and MOSS-Live

`python -m pytest tests/test_c3_lab.py` exercises hold-to-talk with the actual turn controller. Early release cancels connection and stale releases cannot submit a new turn. Four read-only slots coalesce events, defer notifications during playback or sleep and discard stale state on reconnect. Inputs are synthetic with no agent connection or physical button registration. Existing settings allow wake-off and long OK still opens settings.

The [MOSS-Live API](https://platform.moss.cn/docs/reference/moss-live/) supports requesting 16 kHz mono PCM16 output through media.configure. Check the negotiated result. Offline tests only exercise 60 ms Opus and 20 ms PCM chunk conversion. Live use requires continuous upstream timing, playback receipts and interruption handling. Start with half duplex since device echo cancellation is disabled. No cloud connection or recording upload was made.
