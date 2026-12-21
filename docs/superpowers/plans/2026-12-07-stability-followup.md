# Stability follow-up implementation plan

> Execute natively in this task worktree; request independent review before integration.

**Goal:** Extend failure recovery evidence, prepare the owner-authorized eight-hour diagnostic, and remove only audited reproducible web intermediates.

**Architecture:** Reuse the existing source-bound diagnostic build, bounded serial recorder/finalizer, numeric performance parser and protected flashing workflow. Investigate corruption without speculative firmware fixes. Keep ordinary source/binary recovery available.

**Tech stack:** ESP32-C3, ESP-IDF6.1.1, Python host tests, existing static web demo.

**Spec:** Owner-approved next-step list in this conversation: stability, abnormal recovery, repeatable baselines, measured optimization, installation guidance; further local-data hygiene.

## Constraints and review focus

- Owner explicitly authorized starting eight hours now, continuously connected; USB currently absent, installation/capture waits for reconnection.
- Fresh complete verified8MiB backup before each app-only write; preserve boot/table/NVS/CardID/assets.
- No guessed heap-corruption fix, automatic paid stress or stable-release claim.
- Retain archives, backups, SDK/current dependencies, active services, research and failure evidence.
- Only exact web-generated dependency/cache paths may be retired after manifest, live-use and reproducibility audits; retain source, lockfiles, browser evidence and published output.
- Network error messages must not leak provider diagnostics; each failed turn must permit a later successful turn.
- Capture completion, diagnostic-timing success and ordinary-timing reliability are distinct.

## Tasks

- [x] Expand server-level failure/retry integration coverage from503 to timeout and rejection; verify each code and absence of private detail, then successful reuse.
- [x] Re-read retained crash/heap evidence and freeze a numeric baseline with exact source/scope. Do not compare unlike workload windows as speed improvement.
- [x] Build current-source LIGHT/periodic diagnostic only, reusing protected dependencies and freezing exact artifacts; retain accepted ordinary49b1135 as recovery.
- [x] Once USB returns, make fresh verified backup, app-only install and start bounded28800-second capture/finalizer from stable external paths. Preserve stop/restore instructions.
- [x] Audit web build-v1..v5 node_modules and npm cache, inventory links/manifests/active references, preserve source/locks/screenshots/dist, then remove only reproducible unused generated directories with private journal.
- [ ] Record actual status in paired guides, run affected tests, review, PR and integrate; background records keep stable paths and explicit retirement conditions.

## Recorded checkpoint

437 host tests passed,16 opt-in probe cases skipped; vendor83 run/27 skipped. Five mocked completion guards passed. Diagnostic2356624B installed after fresh verified8MiB backup. Recorder began10:38:46UTC; eight-hour result and physical provider-failure UI acceptance remain pending. Root cause remains unknown. Web cleanup removed1073.22MiB allocated cache; source/locks/screenshots/dist retained. Reviewed completion worker uses stable SDK Python/esptool5.7, frozen local dependencies and fresh-backup app-only ordinary restoration only for a full28800s capture.
