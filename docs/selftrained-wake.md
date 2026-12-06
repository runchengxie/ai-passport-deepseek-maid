# Training our own wake word

[简体中文](selftrained-wake.zh-CN.md)

We can train **你好肥鱼** ourselves. An official custom **WakeNet9s** model is a way to preserve the current inference interface. The open route is OHF microWakeWord training → quantized streaming TFLite model → TFLite Micro plus the matching audio frontend. It requires a separate runtime adapter and C3 validation; a TFLite file cannot replace `wn9_data`. The installed phrase remains **你好小智**. No official request has been submitted.

## What is established

The [OHF training framework](https://github.com/OHF-Voice/micro-wake-word/tree/4665173cd35f1cff9a61e06fc427f124766c488e) is Apache-2.0. Its [notebook](https://github.com/OHF-Voice/micro-wake-word/blob/4665173cd35f1cff9a61e06fc427f124766c488e/notebooks/basic_training_notebook.ipynb) generates/augments examples, trains a nonstreaming model, then exports a quantized streaming model. Its default synthetic voice is English; that recipe does not demonstrate Mandarin pronunciation or recognition quality. The authors warn that a basic notebook run usually does not produce a usable detector. Choosing the phrase is a small part of collecting suitable positive samples, similar-sounding negatives and ambient speech, tuning false accepts, and testing held-out speakers.

Code licensing does not establish training-data rights. The notebook warns that its mixed augmentation datasets restrict the default recipe to personal noncommercial use. Select and record the rights for every voice, positive/negative corpus, room response and noise dataset before training or redistributing a new model. No training datasets or audio recordings were downloaded for this experiment, and no TensorFlow installation or training was performed.

[ESPHome runtime source](https://github.com/esphome/esphome/tree/884448b9ff45dc98ecaa1ec7c6fd701fb8623f4b/esphome/components/micro_wake_word) accepts ESP32 configurations, defaults its inference task to no core affinity, and checks explicit core 1 against dual-core capability. That is evidence against a blanket “C3 cannot run microWakeWord” claim, not a performance guarantee for this board. This revision selects `esp-tflite-micro 1.4.1`, `esp-nn 1.5.0` and `esp-micro-speech-features 1.2.3`. [ESP-NN selection code](https://github.com/espressif/esp-nn/blob/9f16d67ff3fd238976f39904f8afcd8f6a1f43f6/include/esp_nn.h) provides generic optimization/ANSI paths for targets outside the specialized S3/P4 kernels. The C3 lacks those chips' vector acceleration; generic kernels still require measurement.

## Reproducible public baseline

Only **Okay Nabu**, an existing English model, was obtained for structural/runtime feasibility. The [model repository](https://github.com/esphome/micro-wake-word-models/tree/40ff33f57f8fc6ad71a75ef085abbf742495b225) explicitly applies Apache-2.0 to both weights and manifests. Its LICENSE and NOTICE are retained beside the downloaded files. This baseline is not a trained 你好肥鱼 model.

| Static observation | Result |
| --- | --- |
| Model source revision | `40ff33f57f8fc6ad71a75ef085abbf742495b225` |
| Model bytes | 60,264 |
| Model SHA-256 | `0689abe1912a95a3318a0d8cb2e67bad0cbcfe3e24dd6e050c75debddfb6f891` |
| Manifest SHA-256 | `6dd65604f70fe5ea9d1af73a7bf239529d1fbabc363807f45d2b22ce464ddbed` |
| Main input | int8 `[1, 3, 40]` |
| Main output | uint8 `[1, 1]` |
| Main graph | 94 tensors; 55 operators |
| Distinct builtin operator codes | 13 |
| Published tensor arena setting | 26,080 bytes; upstream manifest value, not measured here |

The graph requires CALL_ONCE, VAR_HANDLE, RESHAPE, READ_VARIABLE, CONCATENATION, STRIDED_SLICE, ASSIGN_VARIABLE, CONV_2D, DEPTHWISE_CONV_2D, SPLIT_V, FULLY_CONNECTED, LOGISTIC and QUANTIZE. Stateful variables require their own allocator; arena bytes omit feature extraction, task stacks, queues, audio buffers, resource-variable storage, and the rest of the application. Flash model size is not runtime memory.

On Linux, the inventory tool needs only Python; it neither imports TensorFlow nor runs model code:

```sh
python tools/inspect_tflite.py /path/to/okay_nabu.tflite \
  --output "$DATA_ROOT/ai-passport/experiments/<task>/inventory.json"
```

It accepts a local regular file up to 4 MiB and a total of 16,384 vector entries, bounds offsets, rejects final-component symlinks, and refuses an existing output. It inventories the schema subset needed here; it is not an authenticity check, full FlatBuffer verifier, operator compatibility test or license validator. Ancestor directories must be trusted. `tensor_arena_bytes` deliberately remains null and `runtime_verified` false.

Retained experiment directory: `DATA_ROOT/ai-passport/experiments/selftrained-wake-20261206/`. `sources.json` records pinned URLs, sizes and hashes; `models/` retains weights/manifest/license/notice; `training-source/` is the pinned public training checkout; `esphome/` and `esp-nn/` retain inspected public sources. `inventory.json`, `c3-harness/`, `c3-build-bench.log` and `pytest-final.log` hold generated evidence outside Git. The model manifest can be reproduced from the pinned repository path `models/v2/okay_nabu.json`; verify the hashes above before inspecting or embedding it.

## C3 runtime acceptance

The isolated harness registers the 13 baseline operator types and embeds only the public baseline, using ESP-IDF 6.1.1 and the two exact runtime dependencies above. When run, it requests a 65,536-byte probe arena and 16,384-byte variable arena; those are test ceilings, not measured requirements. It has no microphone frontend, wake decision, Wi-Fi, animation or application adapter. The ESP32-C3 build completed successfully; this confirms compilation/linking of the selected resolver and kernels, not successful inference. The revised probe copies the product's 8 MiB partition CSV (factory at `0x10000`, identity at `0x356000`), configures 160 MHz and an 8 KiB main-task stack. The program is written to perform 20 synthetic zero-feature invocations with a 30 ms yield between calls, logs allocation/arena/heap/timing values, frees its arenas, and ends with `DONE`. Quantized zeros are not measured acoustic silence. Its application contains no NVS, erase, provisioning, eFuse, GPIO, microphone or network operations. Device execution remains a separately reviewed, backed-up app-only benchmark; do not use generated bootloader/partition/merged-image flash commands.

A successful compile establishes symbol/kernel availability for that target. On-device `AllocateTensors`/`Invoke`, required arena, repeated streaming latency, scheduling, and total heap/largest block are separate tests. Host structure and manifest metadata cannot establish them. Then benchmark 16 kHz feature extraction and the streaming detector alongside the real alpha animation, with busy-state inhibition and allocate/free transitions matching the existing local wake policy. Preserve button fallback. Train the desired Mandarin phrase only after this runtime budget is established, then compare false accepts/misses, speakers, near/far distance, noise and cancel/rearm behavior using the [acceptance brief](wake-word-request.md).

## C3 compile record

The isolated probe compiled with `CONFIG_NN_OPTIMIZED=y`. Compile commands select TFLM's `kernels/esp_nn/conv.cc`, `depthwise_conv.cc` and `fully_connected.cc`; ESP-NN 1.5.0 maps C3 convolution/depthwise to generic optimized C and fully connected to ANSI C. The dependency lock identifies esp-nn with component hash `55d167047662a4dc5cc67981581d5e5a98bdca5be80253921dbc526130ff5317`, and esp-tflite-micro with `bdb2625ed976d5b861177cdc295abc6738724f84f4c7c60fc58c721d2b30bed6`.

- Probe application binary: **300,928 bytes**, SHA-256 `bb36735d81743d3c45420161cc2d3e5ddfe6453f3b1b7d410174c8780265d288`.
- Linker DRAM-region usage: **45,393 bytes**, including 34,898 bytes of executable text, 5,951 data and 4,544 BSS. This is a tiny standalone application, not the product application.
- The dynamically requested 65,536 + 16,384 arena bytes are excluded from static RAM usage. No allocation, invocation, CPU or recognition result is claimed.
- `build-evidence.json` pins the probe sources, generated SDK configuration, dependency lock, ELF/map/binary and inventory hashes. `c3-size.txt` retains the map report; `c3-image-info.txt` confirms C3/8 MiB image headers and valid checksums. The active SDK configuration is `sdkconfig.bench`. `create-wake-harness.py` retains the generator outside Git (`--model` and `--directory`, refusing existing destinations); all seven generated source/model files reproduced byte-for-byte. Rebuild the retained project with the existing IDF environment and its explicit configuration; do not run its generated flash command.

```sh
probe_dir="$DATA_ROOT/ai-passport/experiments/selftrained-wake-20261206/c3-harness"
idf.py -C "$probe_dir" -D SDKCONFIG="$probe_dir/sdkconfig.bench" build
```

## Host validation record

Source worktree starts at `23b9756`. Offline inspector regressions: **12 passed**, including malformed offsets, field widths crossing object boundaries, truncation, unsupported schema, excessive/aggregate vector bounds, symlink and directory rejection. Full repository suite with localhost socket access: **421 passed, 13 skipped**. Vendor unittest suite: **83 run, 27 skipped, OK**. A restricted-sandbox full run initially had 26 localhost bind failures (391 passed, 13 skipped); rerunning with the required socket access passed. These are host validations, not wake recognition or C3 timing measurements.
