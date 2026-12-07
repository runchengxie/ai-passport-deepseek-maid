# Validation status

[简体中文](validation-status.zh-CN.md)

The owner has confirmed normal Wi-Fi live answers, voice and automatic submission after the current test cycle. USB fixed-reply recording, automatic submission, 60-second timeout/retry, long reply and interruption also passed. **An earlier allocator fault and another Store access fault in the completed eight-hour capture remain under investigation.** These bounded checks are not extended reliability or battery acceptance.

## Device checks, 2026-12-06

| Check | Evidence |
|---|---|
| USB recording/automatic submit/fixed reply | Owner confirmed; 2 completed backend replies |
| USB 60-second limit and retry | Backend interval 60.000576s; fresh hello and completed retry; owner confirmed |
| USB long reply and interruption | Cancellation acknowledgment and subsequent completed reply; backend send interval 16.688513s, owner separately confirmed playback |
| Wi-Fi 60-second limit and retry | Backend interval 60.000339s; owner confirmed timeout and reply; earlier 40-second interruption did not recur in this run |
| Wi-Fi live conversation after test | Owner confirmed answer, voice and automatic submission normal; original service/model/voice settings retained |
| USB incomplete-frame / physical replug | Owner confirmed fixed replies after malformed framing and again after unplug/replug, restored host serial access and explicit bridge restart; no seamless-reconnect claim |
| Flash safeguards | Fresh full 8 MiB backups before each change; only 0x10000 application written/verified; bootloader, table, NVS and CardID compared unchanged before boot; assets preserved |

The initial USB/Wi-Fi comparison used build source c9f729e is an ancestor of merged PR21. USB app 2,175,936 bytes, ordinary Wi-Fi app 2,350,336 bytes, assets 4,062,178 bytes each. Log/network configurations differ, so these are build sizes, not proof of runtime efficiency gains. The device has returned to Wi-Fi; temporary offline servers/USB bridges were stopped and the original live service restored.

## Open stability investigation

A retained serial record contains a Store access fault in the heap allocator during a later capture after the backend switch. Symbolization reaches LVGL glyph-draw allocation, which identifies where damaged heap metadata was detected, not where it was corrupted. There was a reboot and the subsequent live interaction worked. No corrupting write or permanent fix has been established. The earlier 40-second interruption's root cause is also unproven.

The numeric record has two separate timestamp epochs; do not join them into a reboot-free soak result. In the first epoch, 94 heap samples cover 465.380 s: observed free internal heap minimum 47,724 bytes, historical minimum 42,536 bytes and largest block minimum 32,768 bytes. Twelve samples with listening state at both endpoints report 69–79% CPU. State 3 also includes waiting, so its 52–85% samples are not a pure standby benchmark. A separate post-reset epoch has 10 samples and different resource ranges. No power/runtime estimate follows from this short mixed workload.

The later source-verified 6bc8ce9 diagnostic app enabled optional integrity probes and LIGHT heap poisoning. The owner confirmed three live rounds including interruption/next reply, then another normal reply after a backend restart. At that checkpoint, 90 stage-entry markers and no retained integrity-abort/panic/corrupt-heap headers were observed. The original fault did not recur; diagnosis changes timing and does not establish a fix. See [repeatable stress and diagnostic evidence](runtime-stability.md). Ordinary production timing should not change on the strength of a guessed cause.

## Remaining work

- The [opt-in bounded renderer](bounded-whale-renderer.md) now has real scene/lifecycle integration, exact host pixels and C3 ON/OFF builds. Default rendering still allocates the 32,256-byte source. Physical heap/stack and timing samples now show about 30 KiB free-heap gain but 96–100% awake CPU after optimization. Keep the experiment off; audio/visual concurrency remains open. See the renderer record for exact sample scope.
- Extended interactive stress, seamless USB reconnection, target USB heap/stack, power measurements and battery life. Physical unplug/replug recovery with restored host permissions and an explicit bridge restart passed the bounded check described in the USB record.
- A compatible WakeNet9s model for “你好肥鱼”. The current installed wake word remains “你好小智”; no training request or purchase has been submitted.

See [USB details](usb-transport.md), [runtime experiments](deep-runtime-lab.md), [performance](performance-analysis.md) and [recovery](recovery.md). Raw logs, backups, credentials and device identity stay outside the repository.

Self-trained wake-word work is deferred at the owner's request; no official wake-word request has been submitted.

## Screen-off subtitle check

The [subtitle sleep fix](display-sleep.md) is installed. The owner confirmed a fixed 108-character subtitle, approximately 30-second screen sleep and normal text/whale restoration on wake. The original live service is restored and temporary fixtures are stopped. The later matched window measured total CPU means 96%→51.083% and LVGL 40.333%→0%; initialization/menu boundary regressions are now covered. Power remains unmeasured.

## Follow-up observation (completed, 2026-12-07)

The eight-hour ordinary-firmware capture completed (28,800.016 seconds; 5,748 heartbeat records), but recorded one Store access fault and a subsequent ROM boot header. **Stability acceptance failed.** Exact-build symbols place detection inside TLSF allocation; they do not identify the corrupting writer. See [runtime stability](runtime-stability.md) for scope, final heap samples and private artifact references, and the [refactoring audit](runtime-refactoring.md) for source-level decisions.

The follow-up source adds a default-off periodic heap boundary and fixed fault-header export. These changes are diagnostic instrumentation, not a crash fix. A later finite LIGHT/periodic diagnostic checkpoint ran for 315.002 seconds; the owner confirmed three fixed-reply rounds including interruption and sleep/restoration, with 173 retained entry markers and no retained failure headers. Ordinary `10ee96e` was then restored after a fresh full backup. This does not replace eight-hour acceptance. See the runtime record for exact scope. The normal live backend remains active. Power/battery still require measuring equipment; self-trained wake work remains deferred, and the bounded renderer stays off after failing awake CPU acceptance.

## Reply-UX deployment, 2026-12-07

PR #39 is merged as `c708544`. Its main checks passed. Ordinary firmware source `49b1135` (2,353,280-byte app) was installed after a fresh verified 8 MiB backup, app-only verification and protected-region readback. The matching stable backend release is `deepseek-maid-c708544`; effective unit paths, process environment/cwd, listener ownership and authenticated hello passed. Existing model/voice/search/configuration arguments are unchanged.

All 434 host tests passed with retained optional artifacts, and all four C3 entries compiled. **The owner confirmed the new live reply, voice and static review paging are normal.** The owner-authorized current-source `e570b9a` eight-hour diagnostic started on2026-12-07 at10:38:46UTC; its final result remains pending. See the dated [runtime checkpoint](runtime-stability.md#current-diagnostic-observation-2026-12-07) for capture and guarded ordinary-restoration scope. These deployments are not a fix for the earlier allocator fault. Operation guide: [replies and troubleshooting](voice-ux.md).
