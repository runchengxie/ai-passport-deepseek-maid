# Screen-off subtitle redraw investigation

Observed ordinary Wi-Fi source4135f4d after one live reply: at231–236s, state3 CPU94–95%, taskLVGL40%, audio_input46%, esp_timer7%; reply_done at67s. Preserved screen_idle setting is30s. No retained panic/corrupt-heap header at this checkpoint. These observations alone do not prove the display was asleep or identify a cause.

Hypothesis: LocalDisplay pauses only CompanionScene during power save while its independent circular subtitle label animation remains active. Reproduce using actual pinned LVGL and extracted production display methods before changing behavior. Compare with short subtitles and ordinary awake scrolling.

1. Actual-LVGL regression: long subtitle animates awake, stops on power save including late text/layout updates, resumes with same content on wake; menu stays static across sleep/wake. Observe RED with current implementation.
2. Store display power-save state; make subtitle mode respect sleep as well as menu, applying the mode on sleep transitions. Preserve text, geometry, fonts, existing scene lifecycle and wake-word/audio behavior. No partition/settings/provider changes.
3. Run regression GREEN, full host suite with optional LVGL probes, vendor suite and ordinary C3 build. Independent whole-branch review. Merge only after current combined checks.
4. Fresh verified full backup; guarded app-only install of immutable merged build; physical short reply,30s idle sleep and wake check; matched numeric display CPU observations. Reject any power/long-term claim from CPU samples.
5. Paired documentation/evidence, merge and task-only cleanup. Existing USB acceptance task is separate and must finish cleanup once retained observation completes.
