# Runtime refactoring: current decisions

[简体中文](runtime-refactoring.zh-CN.md)

Prioritize the unexplained allocator fault over a wholesale rewrite. The [completed eight-hour capture](runtime-stability.md) failed stability acceptance; exact-build symbols identify where damage surfaced, not who caused it.

| Area | Source evidence | Decision and remaining verification |
|---|---|---|
| Input PCM ownership | `AudioInputTask` retains its scratch vector; engines synchronously consume/copy input, with generation validation around reads. Existing host probes exercise consuming engines, cancellation, failures and release. | Keep task ownership. A shared pool is not needed to obtain this existing reduction in allocations. |
| Output ownership | Queue entries move into codec/output workers; cancellation changes playback generation and clears queued work. In-flight output remains worker-owned. | Do not recycle queued and in-flight PCM by queue depth alone. A future pool needs explicit leases and all release paths, including partial/failing I/O and resampling. |
| Codec teardown | `PrepareWakeResources` posts a request; the codec worker closes SDK handles outside the queue mutex and acknowledges release. Decoder accesses use their mutex. | Preserve asynchronous teardown. Queue-empty alone must not authorize destroying active encoder/decoder handles. |
| WakeNet lifetime | Lite feed, enable, resource release and recreation share `wake_word_mutex_`; feed finishes before destruction can acquire it. | No demonstrated feed/destructor overlap in this path. The legacy reference-returning last-word accessor remains an audit item; the standalone runtime ignores the callback's word and schedules a copied arm token/timestamp, so this is not evidence for the observed idle crash. |
| Cancellation | Capture/playback generations and bounded application work reject stale work. Existing stress includes late output from a cancelled provider. | Extend physical repeated cancel/reconnect acceptance; host protocol tests cannot establish driver or vendor-library safety. |
| Display scheduling | Sleep clips the label and pauses the scene. Controlled matched capture reduced total CPU by about 44.9 percentage points in its sleep window. | Keep the ordinary renderer. The experimental renderer saves heap but has excessive awake CPU. Sleep CPU is not battery measurement or peak voice CPU. |
| Stack sizing | Observed 24,576-byte Opus stack had only 4,740 bytes remaining in the earlier sample. | Do not reduce to 16 KiB. More complete worst-case measurements are needed before resizing. |
| Fault localization | Ordinary long capture has no diagnostic heap-entry markers. | Add the default-off five-second low-priority heap boundary; next diagnostic evidence must be compared with ordinary timing. It is instrumentation, not a corruption fix. |

This is a source-level ownership audit backed by existing host regressions and named target observations, not a race-freedom proof. No new buffer pool, stack reduction, driver replacement or vendor-library patch is installed. See [audio architecture](../firmware/main/audio/README.md), [allocation experiments](deep-runtime-lab.md) and [runtime diagnostics](runtime-stability.md).

The previously requested response-length policy, clearer localized errors, subtitle review and startup diagnostics remain separate user-experience work. They do not substitute for resolving this stability failure. Custom wake-model training remains deferred; physical power acceptance needs measurement equipment.

## Linked-size follow-up, 2026-12-07

The reviewed reply-UX source (`49b1135`) ordinary build is 2,353,280 bytes, 2,480 bytes larger than ordinary `10ee96e`; static DRAM remains 107,734 bytes. The 0x340000 app partition has 1,054,592 bytes remaining. Static DRAM is not free runtime heap: retained review text and worker allocations are dynamic.

Machine-readable `esp_idf_size --archives` results show 261,859 linked bytes for LVGL (including 480 static DRAM), 198,665 for the audio-codec library, and 15,788 combined for MQTT/outbox/utils. MCP-server and UDP-protocol objects have no mentions in this map; that observation is not proof for every build or indirect equivalent. Archive totals are neither guaranteed removable space nor runtime heap use. Removing the entire MQTT group could recover at most this observed group contribution before replacement/interface costs, not hundreds of KiB. A network factory/dependency experiment is needed before claiming any saving. The small bounded opportunity does not justify mixing a network rewrite into the unresolved heap-corruption investigation.

Private source/config-bound artifacts: `voice-ux-20261207/ordinary-archives-v1.json` and `archive-summary-v1.json`. Existing animation/layout and input-scratch improvements remain in place; output pooling, stack reductions and enabling the high-CPU experimental renderer remain deferred pending target evidence.
