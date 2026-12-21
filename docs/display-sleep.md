# Screen-off subtitle and lifecycle verification

[简体中文](display-sleep.zh-CN.md)

The controlled device check now measures the screen-off improvement: after the
same long reply, mean total CPU fell from 96% to 51.083%, and the LVGL task from
40.333% to 0%. Delayed initialization and menu closure also keep sleeping scenes
hidden, without overwriting an open menu heading. The ordinary firmware and
original live backend are restored; the bounded renderer remains off.

## Controlled device comparison

Both runs used the same 108-character subtitle and prerecorded audio, ordinary
rendering, existing WakeNet mode and 30-second idle setting. Source `4135f4d` is
the before build; `1f45bfd` is the current build (PR36, merged `6a8cd65`). Their
sdkconfig files are byte-identical; assets/partition bytes match. Each app-only
swap followed a new verified full 8 MiB backup and protected-region comparison.

The fixed window is **45–105 seconds after device `reply_done`**. The parser
requires at least ten idle-state samples spanning 45 seconds, rejects intervals
above six seconds, timestamp resets and intervening wake/recording activity.
Both runs retained twelve samples. Backlight-zero logs precede both windows.

| Device observation | Before | Current |
|---|---:|---:|
| Total CPU mean | 96% | 51.083% |
| Total CPU range | 96% | 51–52% |
| LVGL CPU mean | 40.333% | 0% |
| Backlight-zero delay after reply | 30.350 s | 30.940 s |
| Samples per CPU series | 12 | 12 |

The observed total difference is 44.917 percentage points. This is one paired
quiet-window comparison, not randomized repeated benchmarking, active-dialogue
peak load or a power/battery result. Host serial recorder implementations differ;
firmware diagnostics/configuration and fixture bytes are unchanged. The external `display-lifecycle-20261206` experiment retains the after snapshot,
parser/tests and comparison. Its `cpu-provenance.json` records every input path
and digest, including the before log under
`physical-acceptance-20261206/controlled-cpu-before-v1`. The parser passed eight
hand-checked cases covering missing coverage, resets, gaps and unrelated payloads.

## Lifecycle and software verification

A production-method regression first failed for sleep-before-initialization, then
for menu closure while asleep. Both are fixed. Independent review exposed a
shared-title overwrite before a newly created scene was hidden; a second real
scene regression reproduced it with normal/missing assets. Initial visibility
now takes effect before the first tick. Existing default-visible callers retain
that behavior.

The actual scene probe ran 1,000 creation/hide/show/destruction cycles in each
ordinary/bounded form, checking source allocation release and LVGL child counts.
The real-LVGL matrix remains exact for 410 scenes / 17,633,280 pixels. The final
suite passed 424 cases with all optional probes; vendor tests ran 83, skipping 27.
The C3 ordinary application is 2,350,800 bytes (+48 versus before, +16 versus the
first subtitle fix); assets are unchanged. These host lifecycles do not replace
interactive hardware stress. See [runtime observation](runtime-stability.md).

<details>
<summary>Earlier bounded trial, implementation details and reproduction</summary>

Subtitles now pause while the screen sleeps and resume on wake; the owner verified
a 108-character fixture on the device. Previously, a long reply could leave a circular subtitle animation running after the backlight
turns off. The scene sleep hook previously paused only the whale. An ordinary
Wi-Fi device observation with the preserved 30-second timeout and owner-confirmed
black screen still showed about 40% LVGL task CPU several minutes after a reply.
This identifies unnecessary display work; it is not a current/power measurement.

The display now stores its sleep state. While asleep, subtitles use clipping,
which removes their scrolling animation without removing or changing text. New
text/layout updates also respect sleep. Waking restores the normal scrolling
mode; menus remain static. The scroll starts from its normal initial position
rather than preserving its previous offset. Audio, wake-word policy, persistent
settings and Flash layout are unchanged.

## Verification

`tests/test_display_sleep.py` compiles the actual production display methods with
real LVGL9.5.0. The regression first failed because an animation remained after
sleep. It now checks awake scrolling/redraw, sleeping quiescence, a late long-text
update, retained content, resumed scrolling on wake and a static menu across
sleep/wake. The scene visibility boundary and OS_NONE lock are minimal host
adapters; this does not test the hardware backlight or complete display driver.

Set `LVGL_TEST_ROOT` to the pinned LVGL source and `LVGL_TEST_LIBRARY_DIR` to a
`tools/lvgl_custom_draw_probe.py` library/config output, then run:

```sh
python -m pytest -q tests/test_display_sleep.py tests/test_static_menu.py
```

Without these inputs the real-LVGL case is explicitly skipped. The device display
checks below passed; a matched steady sleep CPU comparison and post-final-restore
conversation are not inferred. No battery-life gain follows from a host animation test.

## Device result, 2026-12-06

Source `3405c93` was merged in PR34 (`bab25dc`). All 423 host cases passed with
the actual-LVGL probes enabled; the vendor suite ran 83 tests with 27 skips. The
ordinary WakeNet C3 application is 2,350,784 bytes, 32 bytes above the previous
ordinary build. Assets are byte-identical and the bounded renderer remains off.
A fresh full 8 MiB backup/readback preceded app-only installation; boot regions,
partition table, NVS and CardID matched before boot.

The first request for a 100-character story produced only a short live answer.
The current backend prompt requests one short sentence, capped at 25 characters
when search capability is enabled (40 without it), so that was an unsuitable
long-subtitle fixture. The first offline test window then expired without a
request; it is not counted as a failed firmware test. A reopened offline test
sent a fixed 108-character subtitle and prerecorded audio. One completed reply
was retained, and the owner confirmed the long text appeared, the screen slept
after about 30 seconds and both subtitle and whale returned normally on wake.

Before any long reply, cold sleep samples reported LVGL 0% and total CPU
51–53%. After the long fixture ended at 47.504 seconds, awake samples were
98–99% total and about 45% LVGL. At 81.374 seconds the transition sample was
70% total / 18% LVGL, then the owner woke the screen before a steady sleep
interval was sampled. Do not describe this as a measured 99-to-52% improvement
after a long reply in that earlier trial, which did not quantify the steady
reduction; original
and fixed reply contents also differ. No power/battery result is claimed.

The temporary fixture was stopped and the original live service verified active;
provider, voice and persistent configuration were not modified. No additional
live turn after this final restore was requested. Raw logs, backups and numeric
reports remain outside Git under `physical-acceptance-20261206`.

The lifecycle follow-up makes delayed initialization and menu closure respect
the current sleep state. A real-LVGL regression calls the actual initialization
and menu methods across sleep-before-initialization, repeated initialization,
menu closure while asleep and 1,000 transition/recreation cycles. That case adapts the scene, layout/status/render helpers, base message clearing,
settings and locking while exercising the production initialization/menu/sleep
methods. A separate probe runs the actual CompanionScene
for 1,000 lifecycles in each default/experimental form and checks source-buffer
release and LVGL child counts. It also initializes the actual scene behind a
menu or sleeping display with valid/missing assets and preserves the shared
heading: the scene starts hidden before its first timer tick. These are host
lifecycle observations, not device
interactive stress acceptance.

</details>
