# Runtime safety follow-up

User scope: explore memory safety, buffer ownership, cancellation, allocation churn,
display scheduling, repeatable long tests, and the previously requested user experience work.
Routine implementation choices are delegated by the owner; no new provider or wake-model request.

## First deliverable: evidence before speculative refactoring

The eight-hour ordinary-firmware capture contains a Store access fault and a new boot.
Exact source 1f45bfd symbols locate the detection in TLSF free-list operations; this does
not identify the corrupting writer. Idle periods had no heap-entry checks because the
existing diagnostic boundaries require user interaction.

Add an optional periodic integrity check to the existing low-priority five-second
monitor, outside suspended scheduling and audio/UI tasks. Existing diagnostic Kconfig
remains off in ordinary releases. Export bounded fixed fault-header counts alongside
heap markers without raw text. Neither marker nor absence of faults establishes stability.
Update paired runtime documentation with final capture findings.

Validation: failing parser tests then focused/full host suites, vendor tests, affected C3
ordinary/button/USB builds and a LIGHT diagnostic build. Independent whole-change review
before PR/integration. No diagnostic installation is implied by a successful build.

## Subsequent investigation and acceptance

- Trace ownership across input PCM, codec worker, pending/in-flight output, cancel generations,
  WakeNet release/rearm, and glyph/display updates. Reproduce a defect before changing ownership.
- Do not shrink the 24 KiB codec stack below observed usage or enable the CPU-heavy bounded renderer.
- Keep reply-length, localized error distinctions, subtitle review and startup diagnostics as
  separately testable changes; preserve token/audio budgets and button volume behavior.
- A replacement diagnostic capture needs a fresh full backup and guarded app-only write,
  and must restore ordinary firmware after the finite experiment. Ordinary-timing long-run
  acceptance remains open until a repeat capture is clean; a clean run alone cannot prove a fix.
- No battery conclusion without a meter; no new wake model without a compatible licensed artifact.

## Execution record

Parser RED: two added tests failed for the missing periodic stage and fault counters.
GREEN: six focused tests passed. Full ordinary host suite: 411 passed, 15 optional
artifact-dependent skips; rerun with retained graphical probes: 426 passed, no skips. Vendor tests: 83 run, 27 skipped, no failures. Format and
whitespace checks passed. Ten offline real-host-codec batches completed 10,000 turns
with all generators and codec owners finalized; see paired runtime reports.

The source ownership audit is recorded in docs/runtime-refactoring.md and its Chinese
translation, including decisions to retain existing asynchronous resource release and
not add a pool/shrink stacks based on unmeasured assumptions. Source inspection corrected
an initial description: the standalone wake callback ignores the word and copies only
its arm token/timestamp into scheduled work. No root-cause fix is claimed.

Initial independent review found no Critical/Important issue; the minor Kconfig help
omission was fixed in 10ee96e. Full final-diff review and target builds remain required
before integration. No new device write, provider call or production configuration change.

Final code follow-up: performance export omitted the actual C3 task name `taskLVGL`
and discarded parsed per-task CPU values. Regression observed the missing export, then
the exact allowlisted name and numeric summaries were added in 4eefe67. Fourteen focused
performance/heap tests passed, as did final standard pytest: 412 passed, 15 optional skips.
The second all-probe rerun and initial four-build command received SIGTERM and are not
counted as passes. USB resumed from verified source/config and compiled successfully.
An initial nominal button artifact was rejected: the experiment CLI forced a wake model
over the variant default. It is marked not-for-installation externally; a corrected
`--wake-word disabled` build and generated-config assertions are required. No device write.

Whole-branch independent review through 4eefe67 found no outstanding findings; final
remote checks pass on that head against unchanged main 22282b1. Firmware directory tree
4fe392828f2f99055c1084e25bcb69f0cd4fa4ad is identical to compiled source 10ee96e.

Final target matrix passed: ordinary WakeNet app 2,350,800 bytes; LIGHT/heap-check
diagnostic app 2,354,160 bytes; USB WakeNet app 2,176,592 bytes; corrected button-only
app 2,349,680 bytes. Each frozen sdkconfig was checked for expected wake/USB/heap-check/
poisoning settings. All four exact source revisions resolve to the same firmware tree
4fe392828f2f99055c1084e25bcb69f0cd4fa4ad. External validated-matrix-v1.json excludes
the rejected button artifact. These are compilation/configuration checks only; no new
firmware was flashed and no new hardware stability pass is claimed.
