# Voice UX and finite device diagnostics

Implement the paired approved-scope design in the adjacent specs file. User has delegated
routine choices and authorized guarded device writes and existing paid-provider usage.
No additional vendor request or provider configuration change.

1. Existing merged diagnostic install, finite private serial capture, grouped owner gestures,
   fresh backup and ordinary restoration. Record actual markers/fault headers separately.
2. Failing tests then bounded answer instructions, fixed provider failure classification,
   localized device errors, offline doctor JSON export and static last-reply review.
3. Host regressions, existing actual LVGL probe where relevant, vendor tests, affected C3
   builds with actual sdkconfig assertions. Keep artifacts outside Git and avoid shared
   build-directory concurrency; split commands below session execution limits.
4. Independent review, current-target checks, PR integration, verify main and any deployment,
   clean only this task. Hardware acceptance and unverified claims remain explicit.

## Execution checkpoint

The merged diagnostic10ee96e was installed after a fresh8MiB verified backup. A finite
315.002s capture retained62numeric heartbeats and173heap-check entry markers, no retained
panic/corrupt-heap/ROM-boot header or exact integrity-abort detail; terminal settings restored.
Owner confirmed3offline fixed-reply rounds, interruption/retry, sleep and visual restoration.
Capture was intentionally stopped (signal), not a completed600s/8h acceptance. Ordinary10ee96e
was restored after a second fresh complete backup, app-only readback and protected-region
checks. Original live backend resumed. These checkpoints do not resolve earlier corruption.

Initial backend38focused tests passed. Full first pass found2test adapters with stale UI
fields/menu count:418passed,13optional skips; updated adapters preserve production method
extraction. Real-LVGL review/sleep4tests passed. Independent review identified dynamic glyph
replacement could invalidate retained text across turns. Fix: scope review to current turn,
clear at Listening/user-STT before menu guards, and show NoReply if subsequent turn fails.
No second glyph cache/pool allocation. Regression failed before invalidation and passed after.
Production20px basic font is now linked in review probe; both locale/truncation footers checked.
New local-WebSocket test verifies provider503error mapping, redaction and next-turn recovery.

Final full host suite with all retained optional artifacts:434passed, no skips. Vendor
83run/27skipped passed; actual offline doctor JSON export passed on existing machine
configuration without device/network/provider probes. The final status-method adapter
was updated after a missing-field compile failure; no production code changed. Ordinary
C3 app2,353,280bytes and USB app2,179,088bytes built; remaining matrix entries pending.

Final target matrix passed with exact sdkconfig assertions: ordinary2,353,280bytes,
USB2,179,088bytes, button-only2,352,128bytes, legacy-local2,423,568bytes. All frozen source
revisions share the final firmware tree. No new UX firmware write yet. Independent whole
branch review cleared the glyph-lifetime issue; code-release deployment controller was
separately reviewed for effective unit/process/source/socket verification and health-checked
rollback. Final CI/current-main validation and source-bound deployment remain required.

PR39 mergedc708544; mainCIpassed and primary fast-forwarded cleanly. Backend code-only
stable release deployed with unchanged ExecStart arguments; effective unit/process/socket
source and authenticatedhello verified. Fresh full8MiB backup preceded ordinary49b1135
app-only write/readback and protected-region comparisons. Finite read-only post-install
observation uses the external stable recorder; no dependency on this worktree. Owner
new-UX acceptance and8hstart-time answer remain pending; fault fixture is prepared but
not started before normal acceptance. No new wake model or power measurement.
