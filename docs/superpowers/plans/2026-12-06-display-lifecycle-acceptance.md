# Complete display lifecycle and CPU acceptance

The owner explicitly requested all remaining work after PR35. Continue the existing approved display-sleep design; self-trained models remain deferred, and no official wake request or power claim is authorized by this task.

1. Reproduce the previously deferred out-of-order initialization and menu-close sleep visibility edge with real LVGL and actual production methods. Preserve ordinary initialized/awake/menu behavior, text and wake policy; make the narrowest fix, RED then GREEN. Repeat lifecycle transitions under the real LVGL host allocator.
2. Complete a controlled real-device CPU comparison using the same 108-character offline subtitle/audio fixture before and after the subtitle sleep fix. Fresh full verified backups and app-only installation for every change; protect NVS/CardID/assets. Ask only the essential physical recording gesture, then retain >=30 seconds steady asleep without wake gestures. Restore the latest reviewed ordinary firmware and live backend after tests.
3. Run full host tests with optional LVGL probes, vendor tests, ordinary C3 build and independent review. Merge only current combined passing result; source verification and immutable artifacts precede hardware installation.
4. Extend bounded stability observations and controlled host reconnect/cancel stress. Retain exact source/workload/duration and report any gaps/resets without equating idle with interactive stress. Never infer a heap-corruption fix from non-reproduction.
5. Update paired docs/current backlog, current-main validation and task-only cleanup. Retain external evidence; power/battery remain blocked by absent measuring equipment, model training deferred, bounded renderer remains default-off after CPU acceptance failure.
