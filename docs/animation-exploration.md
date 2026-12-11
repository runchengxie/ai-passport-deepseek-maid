# Animation and runtime exploration

[简体中文](animation-exploration.zh-CN.md)

## 2026-12-11 findings

The demo now converts the pinned idle WebM to a transparent 12 fps animated WebP at build time. It keeps the static poster for reduced motion, hidden documents, offscreen artwork and settings. Loading failure falls back to the poster. This first iteration animates idle artwork only; state-specific clips remain future work. The output is approximately 959 KiB, compared with a 49 KiB poster. Browser playback and visual acceptance remain pending.

A repeated host row-codec experiment decoded all 200 frames, verifying 22,400 rows per candidate byte-for-byte. Original pack: 2,608,098 bytes. Independent-row RLE: 2,845,861 bytes (+9.1%); delta RLE: 2,973,066; zlib: 2,945,905. Each decoded row holds 288 bytes; row indexes and frame headers add 92,800 bytes. Independent rows offer bounded access without rescanning frame prefixes, but Python timings do not establish ESP32 CPU savings. Existing production assets and firmware are unchanged. Next experiment should integrate indexed RLE behind an opt-in flag and compare actual Flash reads, draw time and voice concurrency before adoption.

The migrated stability-followup completion record says capture was reported and ordinary firmware restored, with stability_accepted=false. The retained report contains 5,749 heap samples, 28,796,760 ms observed device-time span and no missing expected samples. Internal heap minimum was 39,344 bytes; largest block minimum 25,588 bytes. This is coverage evidence, not proof of a heap-corruption fix. The earlier TLSF crash remains unresolved. No serial device was present during this exploration, so no firmware was installed or new device measurements claimed.

Private reports and web build are retained under the owning data root's experiments/animation-20261211 directory. Do not publish raw logs. Follow-up should first inspect exact failure markers in retained diagnostic records, then reproduce with stage-specific heap checks on the device. Avoid buffer-pool or stack-size rewrites without evidence.
