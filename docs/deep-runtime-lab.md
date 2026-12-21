# Remaining low-level runtime work

[简体中文](deep-runtime-lab.zh-CN.md)

Task-owned input PCM reuse is already merged. A [default-off bounded renderer](bounded-whale-renderer.md) now connects the real scene to a checked Flash draw unit: exact host scenes and both C3 configurations compile successfully. Default rendering retains the full source buffer; target measurements now show about 30 KiB more free heap but excessive awake CPU, so it remains off; audio acceptance remains open. Earlier multi-hour logs are mostly-idle observations, not a complete interactive stress or power test.

## Audio: reduce allocation churn without transferring ownership

Production source `fbbecd9` changes only `AudioInputTask` under `CONFIG_LOCAL_STANDALONE`. Both existing engines borrow/copy Feed input synchronously; the input task now retains its vector between native10 ms reads, clears it before each read, and releases it on observed engine inactivity or task exit. The rvalue interface remains valid for a future consuming engine. Testing PCM still moves into its own queue; resampling still replaces its vector; generation checks, queue limits, codec stack, priorities and formats are unchanged. Legacy behavior is unchanged.

The probe compiles the actual `AudioInputTask`, `ReadAudioData` and `LiteAudioEngine::Feed` methods against deterministic single-thread stubs. Across100 active intervals of100 native mono reads:

| PCM scratch observation | Before | Candidate |
|---|---:|---:|
| Allocations | 10,000 | 100 |
| Cumulative allocated payload bytes | 3,200,000 | 32,000 |
| Peak live payload bytes | 320 | 320 |
| Live payload after inactive stop/task exit | 0 | 0 |

This is99% fewer scratch allocations in that host workload, **not**99% less CPU or RAM. Allocation metadata, SDK state and the application's other buffers are excluded. Stereo peaks at640 bytes; a consuming engine, testing transfer and resampling retain their previous allocation behavior. Tests also exercise failed reads, rejected generations, wake-only processing, disable-during-Feed, active stop and the legacy path.

There is a bounded retention caveat: if another task disables processing after the input task's final event check but before its blocking wait,320 bytes (native mono) can remain until the existing input-stop request wakes it. The existing15-second audio power timeout/1-second timer governs that path. No new timer or lock ordering was introduced. This is retention, not a claimed leak or new fixed idle reservation.

```sh
python tools/audio_input_reuse_probe.py --output "$EXPERIMENT/audio/new-result.json"
python tools/audio_input_reuse_probe.py --legacy --output "$EXPERIMENT/audio/new-legacy-result.json"
```

Outputs are exclusive. Source hashes identify the extracted methods and stubs. A second concurrent or resampling-heavy workload still needs separate target evidence.

## Output PCM pool: ownership boundary identified, not installed

A queue-depth-only pool would be undersized. PCM can simultaneously belong to the Lite aggregation vector, encode queue, codec worker, playback queue and hardware output worker. Cancellation clears queued buffers while an output write still owns its in-flight buffer; decoder failure, queue eviction and resampling have other release paths. Frame/channel/rate changes also change required capacity.

The next pool design needs leases tied to an epoch, an explicit release acknowledgement including in-flight output, capacity rules, failure fallback and release before WakeNet rearm. Retaining several60 ms blocks during wake idle could consume the heap restored by the earlier codec lifetime optimization. No static reserve or output return pool is added on the strength of a generic host pool benchmark. The current implementation proves the smaller task-owned input reuse first.

## Renderer: exact sampled kernel proof

The probe extracts and compiles coordinate mapping, RGB565A8 sampling and normal/full-opacity RGB565 masked blend loops from the exact pinned LVGL source. The candidate changes source loads to a two-row RLE cache, preserving original dimensions, pivot and global clipped-area calculations. It does not substitute a row image through `get_area`, flatten alpha or switch to nearest-neighbor.

For the real200-frame WHALE02 pack, the tested matrix compares400,800 transform calls and154,848,000 final composited RGB565 pixels exactly. Matrix: scale384, zero rotation, pivots `(0,0)/(48,56)/(17,39)`, clip insets0/1/13, chunk heights1/4/7/168 and a global-coordinate gradient background. The final bounded/provenance run took about8.30 seconds on the host; this is not C3 timing.

| Experimental storage | Bytes | Evidence |
|---|---:|---|
| Current full source frame | 32,256 | Existing96×112 RGB565+A8 production buffer |
| Two decoded source rows | 576 | Exact element count |
| Full reader/cursor/cache workspace | 1,272 | Host `sizeof` |
| Same workspace declarations | 1,184 | C3 toolchain cross-compiled `sizeof` object |
| Separate transformed output row | 432 |144-pixel RGB565+A8 row |

The workspace includes two256-byte readers, cursors, cache and metadata. FILE internals, call stack, LVGL allocator/display buffers and existing transformed strips are excluded; an existing four-row144-wide RGB565A8 strip adds1,728 bytes. The C3 object was not executed, and uses declarations with experimental exception-capable helpers, not a production adapter. No target heap savings have been realized by this proof. A first attempt to compile the entire host harness for C3 hit a host `int`/target `int32_t` template mismatch; the retained declarations-only object avoids claiming host harness portability.

```sh
python tools/lvgl_row_render_probe.py --lvgl "$PINNED_LVGL" \
  --pack "$WHALE_PACK" --output-dir "$EXPERIMENT/render/new-run"
LVGL_ROW_PROBE_BINARY="$EXPERIMENT/render/new-run/probe" python -m pytest tests/test_lvgl_row_render_probe.py
```

The artifact directory must be new. The report pins pack, helper, generated source and vendor hashes. Bounds reject malformed/truncated streams, invalid cache history/x/y and packs larger than8 MiB. Local full validation supplies the generated binary; CI skips only artifact-dependent pack tests when that external vendor build is unavailable.

### Exactness boundary and next integration

This proves sampled transform/blend equivalence in the stated matrix, not the entire LVGL scene/draw dispatcher. The normal software fallback blend is tested; rotation, recoloring, additional masks, reduced object opacity, optimized assembly blends, arbitrary display strides and complete object-bound geometry remain outside the proof.

The safe insertion point is checked source access inside the pinned RGB565A8 transform, keeping its original relative area and strip endpoints. Replace experimental exceptions with explicit failure handling; define cache reset/ownership across new frames, invalidation fragments and draw ordering; preserve border behavior and fallback after decode failure. Then measure C3 stack/allocator peaks, maximum draw time and display/audio concurrency. Production `CompanionScene` and its full-frame buffer remain unchanged until those checks pass.

## Multi-hour evidence and remaining physical work

`tools/analyze_soak.py` analyzed a retained7,787,991-byte device log (SHA256 `9ad66df4a31309ffc24efccc7aac23ab7b7bd31c187c730f098b2d88443f1b0f`). Its source is the preceding display-fix firmware, not the new input-reuse candidate. There were5,316 heap samples over7h23m49.410s; the maximum heap-sample interval was5,070 ms, with no intervals above the explicit6,000 ms gap threshold. Decreasing-timestamp boundaries were not observed; that does not prove no reboot or no lost log.

Observed free internal heap reached50,036 bytes, largest free block34,816 bytes, and historical heap minimum44,396 bytes. First/last heap values were79,812/83,572; this is not a leak estimate because workload changed. Codec/output/LVGL stack minima were4,740/1,268/2,688 bytes. Seven strict remote-alert records were observed; other known fault counters were zero. Fifteen reserved records were malformed/unrecognized. Most intervals were state3, which also includes waiting, so do not call the whole window active stress or pure standby.

```sh
python tools/analyze_soak.py "$SERIAL_LOG" --output-dir "$EXPERIMENT/soak/new-report"
```

The report retains bounded numeric observations, source digests, epochs, gaps and resource ranges without exporting raw log text. Capture gaps, clock reset/wrap ambiguity and unrecognized records remain visible.

Still require interactive wake/reply/cancel cycles, a60-second capture limit, abrupt Wi-Fi loss/recovery and target acceptance of the allocation change. Current-device captures and any guarded installation are retained separately under `DATA_ROOT/ai-passport/experiments/deep-runtime-20261206`. The owner has no current meter; use the [existing power matrix and CSV tool](optimization-follow-up.md#power-reproducible-measurement-no-runtime-estimate) when equipment is available. No battery runtime or power reduction is inferred here.

## Build and device record

Source3c1beff:331 local tests (pinned artifact enabled), vendor83 total/27 skipped passed; independent review found no blocking issues. Both affected C3 variants built. The guarded app-only write/readback passed after a fresh full backup, with unchanged NVS/CardID. App2,350,288 bytes (+96), staticDRAM107,734 unchanged, assets4,062,178 unchanged. Only the input allocation change is installed. The owner confirmed normal voice operation; the trace includes a cancellation acknowledgment and a subsequent completed reply. The first device limit attempt disconnected after approximately36 seconds; no Wi-Fi disconnect reason was recorded, so this remains unresolved. A separate real-time host loopback reached recording_timeout at60.021 seconds and retried successfully with35 reply frames. This does not validate device/Wi-Fi continuity. The live backend/model/voice configuration has not changed.

## Checked cache follow-up

`FrameSampleCache` now provides explicit sticky failure results without exceptions. Invalid/out-of-history reads leave caller outputs unchanged; truncated/trailing streams fail. Value-returning adapters preserve the pinned sampler expressions, but the caller must reject `Failed()` before blending. Reader I/O errors still require the owning Flash reader's explicit status check.

The actual200-frame matrix again matches154,848,000 composited pixels. The checked workspace is1280 bytes on the host. C3 no-exceptions compilation instantiated read/finish with a stub reader and measured1188 bytes for matching workspace declarations; this is neither executed Flash I/O nor target peak RAM. The separate output row remains432 bytes. The generator now hashes the checked header, and malformed-input tests run against the newly generated binary.

Pinned LVGL9.5.0 exposes `LV_DRAW_SW_IMAGE` through `LV_DRAW_SW_ASM_CUSTOM_INCLUDE`; this is a possible integration route without editing vendor source. It is not activated. A custom source decoder must not allow an opaque token into the stock untransformed pixel paths. Prove decoder ordering, fixed transform invariants, clipping, per-fragment cursor reset, failure blanking, cache invalidation and lifetime through queued draw tasks first. The existing32,256-byte production source buffer remains in use; no device heap savings are claimed.

## Actual decoder dispatch investigation (2026-12-06)

The proposed software-image hook is too late to protect opaque sources: in pinned
LVGL 9.5.0 `lv_draw_sw_img.c:img_draw_core`, untransformed RGB565A8, copy,
recolor-only and radius-only branches precede `LV_DRAW_SW_IMAGE`. Keep the
32,256-byte production buffer. No production renderer change or heap saving is
claimed.

`tools/lvgl_custom_draw_probe.py` now compiles all 463 actual vendor C sources,
without editing them, and runs a 16×16 RGB565 headless display with four-line
partial buffers. A real proprietary-format descriptor carries an actual one-byte
experiment payload; it never claims to contain RGB565A8 pixels. A registered
`LV_IMAGE_FLAGS_CUSTOM_DRAW` decoder supplies no decoded buffer. Successful
opens close after synchronous callbacks; callbacks submit copied fill descriptors.
Failed opens and missing registration leave the scene blank, scene deletion
stops callbacks, and a normal RGB565 image still uses the built-in renderer.
The host config uses `LV_OS_NONE`; deferred/threaded strip ownership is not proven.

The experiment rejects naive use of LVGL scale 384 on this custom source:
80 of256 pixels differ from the stock solid-red reference. The custom branch in
`lv_draw_image.c` intersects each layer buffer with the untransformed image before
calculating transformed geometry, then clips to original object coordinates.
This loses the expanded margins across partial buffers. Passing the pinned
sampling-kernel proof alone would not catch this dispatcher defect.

A small runnable alternative exposes the final 12×12 extent at LVGL scale 256 and
positions it at the transformed origin `(2,2)`. Its solid-fill result equals the
stock8×8 scale 384 image exactly (zero differing pixels). This proves final-extent
dispatch geometry only, not the whale kernel, pivot matrix or alpha composition.
The next adapter must retain original 96×112 dimensions, scale and pivot privately,
render synchronously in its own draw unit with bounded workspace, and reject
unsupported opacity/masks/transforms safely. Reusing one strip through queued
image tasks remains unsafe until task completion owns that strip. Per-pixel fill
tasks are suitable for this tiny geometry probe, not a proposed C3 renderer.

Reproduce with `python tools/lvgl_custom_draw_probe.py --lvgl "$PINNED_LVGL"
--output-dir "$EXPERIMENT/custom-draw-dispatch"`, then set
`LVGL_CUSTOM_DRAW_PROBE_BINARY` to its `probe` for pytest. The report records
vendor-tree, harness, runner and config hashes. GCC reports one existing vendor
`lv_string_clib.c` const-discard warning; vendor sources are unchanged.

## Opt-in draw unit now connected to the scene

The later investigation delivers a working alternative to both rejected hooks:
`CONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT` (default off) registers a dedicated
synchronous draw unit and keeps native96×112/scale 384 image task geometry.
The real 200-frame host experiment matches410 complete scenes/17,633,280 pixels;
the actual scene's default/experimental four-mode outputs also match. Static
workspace owns the readers/cache/output row; source leases prevent updates while
tasks use the view. The normal firmware still retains its full source buffer.
See [bounded renderer acceptance](bounded-whale-renderer.md) for source lifetime,
unsupported paths, repeated Flash validation costs, diagnostics and remaining C3
acceptance. Host allocation evidence is not a target RAM/timing claim.

## Later result entry points

The sections above retain historical experiment scope. See current [bounded-renderer device results](bounded-whale-renderer.md), the ordinary renderer's [sleep/lifecycle fix and controlled CPU comparison](display-sleep.md), and [current-source runtime observation](runtime-stability.md). An unfinished observation is not a stability pass.
