# Physical acceptance continuation

The owner authorized continuing the previously pending hardware and wake-word work. Reuse already merged and source-verified firmware before changing behavior.

1. Fresh full backup; install the ordinary 4135f4d build, record boot and at least60 seconds numeric heap/CPU/stack observations with unchanged settings/backend.
2. Fresh full backup; install the same-source bounded build, record exact draw counters/heap/CPU/stack and request one combined visual/voice/interruption check. Do not infer power or uptime from these samples. Roll back if drawing blocks audio or resource margins are poor.
3. On demonstrated bottleneck, make the narrowest tested change in this worktree, rerun exact pixels/full tests/target builds and independent review before integration/installation.
4. Fresh backup and separately tested USB experiment; fixed reply, incomplete-frame expiry, unplug/replug and fresh-session recovery with user gestures. Restore ordinary Wi-Fi/live backend after bounded tests.
5. Retain a longer device observation where feasible, explicitly distinguish idle from interactive stress. No power estimate without measurement equipment.
6. Recheck public wake-model venue/agreement and prepare a concrete request. Posting to a third-party community requires explicit user authorization; no recordings, purchase or private data upload is inferred.
7. Paired evidence docs, current-main checks, reviewed PR/merge and task-only cleanup.

Ruling: keep normal and experimental artifacts from the same firmware tree for comparison; preserve NVS/CardID/assets and inspect app-only writes. No guessed heap-corruption fix. Hardware-dependent conclusions stay pending until observed.

## Measured renderer bottleneck and next change

Ordinary boot-window CPU:77%, then85% with screen awake;52–53% after configured30s dim. Bounded initial awake samples reached100%; first50 active ticks took22.6s and292 draw tasks reread7,476,796 source bytes. Heap grew about30KiB. This is a measured CPU/FPS rejection, not acceptable default activation.

Hypothesis: repeated full-stream validation across fragments of the same immutable Flash view is avoidable work. Add an explicit immutable-backing opt-in to FrameView; ordinary/unknown readers retain per-task validation. Cache success/failure only within one accepted frame lease, reset on every accepted SetFrame/Stop/Release/deinit, never on rejected updates. Runtime read failures still stop affected rows. TDD actual-LVGL fragment count and stale-cache replacement cases; exact scene matrix and C3 compile/stack checks remain required. Default experiment gate stays off.
