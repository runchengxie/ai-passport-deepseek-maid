# Offline C3 playback trials

[简体中文](replay-lab.zh-CN.md)

This is a temporary bench firmware and a separate authenticated server. The device plays automatically after every boot. Keep the speaker away from your ear. Use the [recovery procedure](recovery.md) before any device work. No live provider, microphone upload, agent connection or settings migration is required.

## Reproduce

Use the standalone WakeNet Wi-Fi variant on ESP-IDF 6.1.1. In a disposable build snapshot enable `CONFIG_LOCAL_REPLAY_LAB=y` and `CONFIG_LOCAL_PAGED_SPEECH_EXPERIMENT=y` alongside the performance monitor. Keep USB transport and idle clipping disabled. Do not use the generic merged binary. Preserve the original program and every additional application sector touched by the test, including padding. Check full backups, flash layout, asset compatibility, identity and application digests before each switch.

Use a dedicated LAN endpoint or temporarily stop the regular service for an isolated test on its configured port. Keep authentication and TLS settings unchanged. With the backend installed, start the following process before powering up the test program.

```sh
python -m passport_assistant.replay_lab --config "$SERVER_CONFIG" --pcm "$FIXTURE" --subtitle "$SUBTITLE"
```

For the wired comparison, use the [standalone USB variant](usb-transport.md) with the same two lab flags, console disabled and Wi-Fi off. Close the serial monitor. After flashing, start the bridge before the first request. Use the same files and `--reserve` on both transports. The USB process starts a loopback server with a random port and temporary token, needs no config file and exits on disconnect or timeout (five minutes maximum). Stop it with Ctrl+C before restoring the device.

```sh
python -m passport_assistant.replay_lab --usb-port "$SERIAL_DEVICE" --reserve --pcm "$FIXTURE" --subtitle "$SUBTITLE"
```

Both builds send one `device` record after a drained reply. Match by boot ID and round. Check `frames` against 192. `first_us` starts at device reply handling and ends immediately before the first driver write. `gap_us` is the longest interval between a write returning and the next call. `target`, `packets` and `wait_us` describe the requested queue depth, observed depth and time waiting. Missing reports are unknown. Round 5 is cancelled and has no drain report. USB TCP counters measure the host loopback only.

Run `python -m tools.replay_report "$SERVER_LOG" --device` on one boot. It counts replies with 192 packets sent and 192 writes returned. Round 5 reports only the number sent before interruption. USB has no console evidence of decoder counts or cancellation acknowledgment. The lab USB receiver reserves 2,048 bytes, versus 512 in the regular USB variant. Both keep 512 bytes for transmission.

Supply raw mono 16 kHz signed little-endian PCM16 (60 ms to 10 seconds) and a UTF-8 text file of up to 1,024 bytes. The server attenuates the audio, fades joins and repeats it to fill 192 packets of 60 ms. The LAN server expires after 15 minutes. Stop it after testing and restore the original device and service. The regular server rejects the lab messages. The lab server rejects recordings.

Local wake follows existing settings for 16 seconds. From seconds 16 to 31, enabled wake inference uses mean power after DC removal on 10 ms mono frames. Pass the first 100 frames. Each second, set the threshold to four times the lower power-of-two bucket boundary of the preceding 100 frames’ 20th percentile, with a minimum of 1024. Hold for 600 ms after a trigger. No pre-roll is used. Quiet speech and word beginnings may be lost. Wake is then suppressed until reboot. At about second 45 the device requests replay. The six rounds use relative sleeps, absolute deadlines, a one-packet lead, feedback, timed cancellation and retry. The last two use deadlines. Update the lab server first. New firmware declares `window=12` and reports every fourth output call in all rounds. Every mode pauses at 12 outstanding packets including transit, with a five-second timeout. Round four also adapts timing. Older firmware uses feedback only in round four. These are software observations before the hardware write. They cannot certify audible completion or I2S underruns.

Run `python -m tools.replay_report "$NUMERIC_LOG"` on a single boot with PassportTrace, PassportAudio and PassportLab records. The completion check requires 192 enqueues, decodes and returned writes plus a completed turn for each uninterrupted run, and a cancellation acknowledgment on round five. Treat enqueue gaps, decoder time and gaps between write calls separately. A gap includes scheduler delays. Do not infer sound quality from these logs.

Subtitles advance about every two seconds, including while idle after playback. A menu, new message or power saving interrupts or pauses paging.

## Transport and gate comparison

Run `python -m tools.replay_report "$NUMERIC_LOG" --server "$SERVER_LOG"` to match by boot and round. Missing or duplicate matches are rejected. Host `max_credit_us` measures the longest wait for space. `max_yield_us` includes framing and the asynchronous send call. The TCP retransmission delta and maximum sampled smoothed round-trip time use the same Linux connection and may be unavailable elsewhere. TCP retransmissions do not measure Wi-Fi retries.

Device `receive_gap_us` measures gaps at the WebSocket audio callback. `dispatch_us` measures the longest subsequent wait until main-task handling. Clocks are unsynchronized and maxima may refer to different packets. Do not subtract them to infer one-way latency. The test stores no audio payloads.

Run `python -m tools.compare_wake_gates "$FIXTURE"` with g++ to compile the firmware gate directly. Each case starts with two seconds of matching background before counting frames retained by each gate. Divisor zero means background only. Retention does not measure wake recognition accuracy.

## Earlier observations, 2026-12-13 (only round four capped)

On one ESP32-C3, the first relative run returned 192 writes, yet the maximum output gap was 555 ms. The following deadline run filled the 20-packet decoder queue and stopped. Maximum host packet generation gap was 74 ms, device enqueue gap 2,841 ms and output gap 2,558 ms. A separate boot failed at transport setup. These observations do not locate the stall within Wi-Fi, transport or scheduling. The feedback trial now pauses at 12 outstanding packets and times out after five seconds without space. This limit only applies to round four.

In two boots, 5-second windows ending near 11 and 16 seconds showed 68–69% CPU with wake enabled, including 45% for audio input. Near 26 and 31 seconds with wake suppressed and animation active, total CPU was 20–21% and free internal heap increased by about 29 KB. This short comparison does not measure power or wake accuracy.

## Offline follow-ups

- Run `python -m tools.wake_gate_probe "$FIXTURE"` to test 10 ms energy windows with 300 ms pre-roll and 600 ms hangover. A single welcome clip padded with six seconds of silence retained 226–231 of 806 windows. Test quiet speech and noise before considering firmware changes.
- Run `python -m tools.whale_delta_probe "$PACK"` to count reusable frames. Across 200 transitions in four reference clips including loop closures, none changed less than 1% of pixels. Exact frame skipping would save no work on this pack.
- `tools/desk_events.py` accepts synthetic JSON lines such as `{"source":"codex","slot":0,"revision":7,"state":"waiting"}` and emits `0 7 1`. Slots 0–1 are for Codex and 2–3 for Hermes. There is no control path.
- `tools/moss_playout_probe.py` models [MOSS-Live receipts](https://platform.moss.cn/docs/reference/moss-live/) with simulated sample positions. Hardware playback position is still required. Never substitute queue or write counters. Run `python -m pytest tests/test_offline_exploration.py` for examples.

## Isolated feedback trial

A repeat also overflowed in round two. Use `--short-warmup` on the server to send only 12 packets in each of rounds 1–3. This deliberately cannot pass the full-run completeness check. On one such boot, feedback returned all 192 writes with peak decoder depth 6/20, maximum decode time 8.47 ms, enqueue gap 917 ms and output gap 845 ms. It showed four pages covering 86 of 250 ASCII bytes. A cancellation in round five was acknowledged in about 300 ms. The deadline retry in round six filled the decoder queue again. The different network conditions and warm-up lengths preclude ranking the modes. Keep feedback experimental and test transport stalls and actual sound separately.


## Offline integration checks

Run `python -m tools.desk_events --cards < "$SNAPSHOTS" > "$SUBTITLE"` to turn up to 256 simulated snapshots into one English test subtitle using the newest revision per slot. No live job access or task text is involved. Use the file as the subtitle above.

Run `python -m tools.moss_playout_probe "$FIXTURE"` to simulate a pure audio session explicitly configured for PCM16 at 16 kHz. It repacks 20 ms chunks into 60 ms Opus packets. After local decoding an ideal media clock advances receipts, excluding final padding. Codec delay, transport and physical playback are not modeled. Do not forward these receipts to a live server.

Run `python -m tools.wake_gate_probe "$FIXTURE" --stress` to model the earlier fixed gate without pre-roll. Reducing the welcome clip amplitude to 1/64 suppressed all 206 frames. With seed 3, uniform noise at peak 400 passed 405/1000 frames, while peak 450 passed every frame. These are digital amplitudes, not sound pressure levels. Keep the fixed threshold experimental pending labeled quiet, distant and noisy wake trials.

## Windowed replay on 2026-12-13

One ESP32-C3 ran ESP-IDF 6.1.1, firmware source `f37fa83`. The first boot had a transport error before playback. The second completed all six rounds. Both boots reported zero skipped frames out of 1,250 observed wake frames each. CPU was about 68% around seconds 11 and 16 with ordinary wake, and 68–69% around seconds 21 and 26 with the gate. The display also dimmed when wake stopped, so power savings cannot be isolated.

| Round | Returned writes | Peak decoder depth (capacity 20) | Max enqueue gap (ms) | Max output gap (ms) |
| --- | ---: | ---: | ---: | ---: |
| 1 Relative | 192 | 3 | 2567 | 2437 |
| 2 Deadline | 192 | 1 | 813 | 810 |
| 3 One-packet lead | 192 | 2 | 511 | 327 |
| 4 Feedback | 192 | 1 | 348 | 250 |
| 6 Retry after cancellation | 192 | 1 | 411 | 316 |

Round five took about 2.1 seconds to acknowledge cancellation. The five full trials avoided overflow. Network conditions may change even within one boot. This cannot rank pacing strategies or establish continuous sound. Measure network transit, buffering and hardware playout clocks separately.

The 240-byte ASCII subtitle contained four simulated jobs and explanatory text. Rounds one and six logged 12 pages totaling 240 bytes each. The final page appeared about 10.9 seconds after round six drained. Later requests or cancellation interrupted other rounds. UI calls cannot establish physical readability. Three pages advanced after the cancellation acknowledgment in round five. A subsequent host-tested fix stops automatic paging on cancellation while preserving manual review. The device results precede that fix.

## Adaptive gate and timing trials, 2026-12-13

On one C3 running `d452d4f`, a six-round run completed with 960 returned writes across the five full replies. Round five acknowledged cancellation after about 50 ms with no subsequent page before the next reply. No speaker recording was made.

| Round | TCP retransmits | Peak sampled smoothed RTT (ms) | Max credit wait (ms) | Max callback gap (ms) | Max dispatch (ms) | Max output gap (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Relative | 2 | 475 | 577 | 640 | 1.8 | 632 |
| Deadline | 1 | 333 | 106 | 226 | 2.4 | 78 |
| Early packet | 2 | 206 | 365 | 434 | 7.3 | 270 |
| Feedback | 2 | 334 | 116 | 569 | 6.1 | 397 |
| Retry | 0 | 796 | 888 | 950 | 3.5 | 915 |

The longest gap occurred without a TCP retransmission during that reply. Main-task dispatch and decode each stayed below 8 ms in these full replies. Investigate transport and feedback timing first. The counters cannot isolate radio conditions or prove that one stage caused the delay.

To compare refill schedules, add `--reserve` to the server command with window-capable firmware. Rounds 1, 3 and 6 wait 30 ms after sending if fewer than nine packets are outstanding, otherwise 60 ms. Rounds 2, 4 and 5 use deadlines. The 12-packet cap remains. Outstanding counts include network transit and are not a direct measure of buffered audio. This option excludes short warm-up.

The welcome clip at 1/64 amplitude retained 192/206 frames with the adaptive gate after silent calibration, versus zero with the fixed gate. With uniform noise of peak 450 the adaptive gate suppressed both background alone and the quiet clip mixed into it. Synthetic single-sample impulses spaced 500 ms apart kept all 1,000 frames open with the 600 ms hold. No microphone waveform was retained to confirm whether such impulses occurred on the device.

Across four boots, the first 1,250 reported frames per boot included 0, 45, 5 and 125 skipped frames (175/5,000, or 3.5%). The two 5-second windows ending near seconds 11 and 16 averaged 68.6% CPU with ordinary wake. Windows ending near seconds 21 and 26 averaged 67.4% with adaptive gating. The short sequential samples lack controlled background sound and wake labels. Keep this gate off in ordinary use.

The three subsequent boots intended for `--reserve` all failed at connection setup before any replay request reached the handler. A local unauthenticated WebSocket handshake received the expected HTTP 401. This does not establish device reachability. Faster refill passed host tests only. A device comparison remains open.

## Connection and startup buffer trial

Use the same lab build with `--reserve`. Run `python -m tools.replay_report "$NUMERIC_LOG" --link-only` to inspect setup even after a fault. The normal report still rejects faulty boots.

- `upgrade_ok` covers TCP establishment and WebSocket upgrade together. A failed connect reports an error category and the numeric native code. In the pinned ESP TCP implementation a native socket timeout is distinct from a WebSocket handshake timeout (zero native code). `hello_done` measures the subsequent application handshake.
- Only the lab connection worker retries once, after 1.2 seconds, for selected native TCP connection errors. It checks for cancellation before each attempt. No retry follows a refused upgrade, an application handshake error or an interrupted request. Never infer that a sent request is safe to repeat.
- Round 3 waits for four packets across the compressed and PCM queues. Round 6 targets two if round 3 completed 192 writes with a maximum gap below 60 ms, six for larger or equal gaps, and four without a complete reference. Both waits have a 160 ms limit. The condition wait releases the queue mutex. Decoder reset or shutdown interrupts it. No buffer is added to the heap. Round 1 uses the same faster refill schedule without this wait. `prefill_wait_us` measures the wait and `first_write_ms` measures the interval between reply start and the first output callback, not time to audible speech.

For an independent cloud check, see [MOSS-Live speech check](moss-session.md).

Run `python -m tools.moss_loopback` with the backend installed. This local WebSocket fixture drops a stream between context and binary data, then tests an independent stream of synthetic silence. It models a subset of [MOSS-Live audio events](https://platform.moss.cn/docs/reference/moss-live/) after negotiation. Receipts use a simulated clock. No live API authentication, audio capture or provider calls occur.

### Bench results, 2026-12-14

Firmware `82abb4d`, ESP-IDF 6.1.1, one C3. The first boot upgraded in 712 ms and completed the application handshake in 283 ms. The sender produced 16 packets and received cumulative feedback for four. It waited five seconds for more credit and stopped. The device logged a 31.6-second gap between output calls and a remote alert. The second boot reported a WebSocket upgrade timeout (native code zero, total connection attempt 27,036 ms). These are different failure stages. Neither measurement identifies the physical cause.

A subsequent lab-only change expires an active reply after eight seconds without audio, checked on the main tick and before accepting a late audio packet. It invalidates the turn instead of resuming old playback. The threshold allows the five-second sender timeout and three seconds for an alert. This is a software deadline and cannot interrupt a blocked main task. The earlier physical runs did not include this change.

The third boot of the same firmware completed all six rounds with `--reserve`. TCP plus upgrade took 1,243 ms, application handshake 242 ms. All five full replies logged 192 enqueues, decodes and writes each. Round 5 acknowledged cancellation in about 90 ms. Neither successful boot required automatic reconnection. The retry success path was exercised with simulated errors on the host.

| Round | First output callback (ms) | Prefill (ms) | Max output gap (ms) | Max callback arrival gap (ms) |
| --- | ---: | ---: | ---: | ---: |
| 1 Faster refill | 100 | — | 179.6 | 422 |
| 2 Deadline | 140 | — | 5.4 | 128 |
| 3 Faster refill + four packets | 140 | 14 | 1.2 | 207 |
| 4 Deadline | 100 | — | 71.3 | 128 |
| 6 Faster refill + four packets | 160 | 31 | 879.1 | 1222 |

Round 6 included three TCP retransmissions and a 1,132 ms wait for credit. Four 60 ms packets cannot cover a full second of lost arrivals. Arrival conditions differed across rounds. This single run cannot establish a preferred mode. Software output gaps do not certify audible playback.

### USB and Wi-Fi comparison, 2026-12-14

Use the larger USB receive ring for further bench work. On one C3, the 512-byte USB build (`8b94231`) returned 190, 192, 189, 190 and 192 writes for rounds 1, 2, 3, 4 and 6. The sender produced 192 packets each time. Round 3 had a maximum gap of just 0.35 ms despite the short count. Round 6 correctly fell back to four packets. These counters cannot locate where the missing frames were lost.

With the 2,048-byte USB ring (`b155570`), all four uninterrupted replies before the host bridge process ended during the first trial reached 192 writes. There was no round 6 report. A separate reboot completed the sequence below. The comparison uses the same 11.52 s fixture, 240-byte subtitle, paged display and `--reserve`. Round 5 was deliberately interrupted. All times are on the device, in milliseconds.

| Connection and boot | Round | Target | Writes | First write | Max gap |
| --- | ---: | ---: | ---: | ---: | ---: |
| USB 2 KiB | 1 | 0 | 192 | 112.9 | 5.24 |
| USB 2 KiB | 2 | 0 | 192 | 102.7 | 20.88 |
| USB 2 KiB | 3 | 4 | 192 | 97.4 | 0.365 |
| USB 2 KiB | 4 | 0 | 192 | 22.5 | 39.81 |
| USB 2 KiB | 6 | 2 | 192 | 23.8 | 3.88 |
| Wi-Fi A | 1 | 0 | 192 | 707.5 | 1656.25 |
| Wi-Fi A | 2 | 0 | 192 | 363.2 | 1918.86 |
| Wi-Fi A | 3 | 4 | 192 | 3959.5 | 7197.54 |

On USB, round 6 started 73.6 ms sooner than round 3. Its longest gap increased by 3.5 ms. The rounds were sequential, so the measurements do not isolate the causal effect of queue depth.

Wi-Fi A used the same firmware source as the first USB test. Round 3 waited only 17 ms for prefill. Its longest receive gap was 7,404 ms, with up to 3.6 ms for main-task dispatch and 6.7 ms for a decode. The host recorded six TCP retransmissions. Round 4 stopped after 12 sends and five seconds without credit. The device reported `media_timeout`. Rounds 5 and 6 did not run.

The minimum reported internal free heap on Wi-Fi A was 61,104 bytes. Wi-Fi B failed to connect after 18.25 seconds (native error 113). It never entered playback. Neither boot evaluated the adaptive round on Wi-Fi. Investigate delivery and credit delays before spending more RAM on playback queues. These sequential trials on one device do not establish a general transport ranking or audible quality. The regular firmware remains unchanged.

### Wi-Fi C, 2026-12-14

One more boot of the same Wi-Fi application (`8b94231`) completed all six rounds with the same files and `--reserve`. Five replies each recorded 192 receptions, enqueues, decodes and returned writes. Round 5 acknowledged cancellation after 98 ms. The prior failures remain relevant.

| Round | Prefill target | First write ms | Max write gap ms | Max receive gap ms | Max credit wait ms | TCP retransmissions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 0 | 117.0 | 354.1 | 457.0 | 354.5 | 1 |
| 2 | 0 | 106.4 | 496.3 | 563.7 | 410.9 | 2 |
| 3 | 4 | 134.3 | 0.8 | 145.6 | 51.4 | 0 |
| 4 | 0 | 113.1 | 8.6 | 130.1 | 0.1 | 0 |
| 6 | 2 | 124.2 | 4.2 | 199.8 | 95.1 | 1 |

Use `python -m tools.replay_report "$NUMERIC_LOG" --server "$SERVER_LOG"` to inspect each round. A host timer samples every 50 ms. When all 12 credits are in use, `full_tcp_pending`, `full_tcp_clear` and `full_tcp_unknown` count samples with nonzero, zero or unavailable Linux TCP unacknowledged segment counts. `progress_age_ms` is the largest sampled time since the last advancing device progress message or the first send. `full_at_frame` is the sender count then. `loop_lag_us` measures maximum timer lateness. Older logs omit these fields.

All 95 full-window observations had outstanding TCP data. Maximum host timer lateness was 4 ms. These are correlated samples, not independent failures. TCP data can be outstanding during normal playback. Round 3 also had ten such samples. The longer stalls warrant investigating delivery and acknowledgment timing. These counters cannot distinguish radio loss from receiver scheduling or locate the missing acknowledgment. The prefill trials had different arrival gaps, so retain the current defaults.
