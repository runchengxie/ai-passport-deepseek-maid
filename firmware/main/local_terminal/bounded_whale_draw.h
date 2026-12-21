#pragma once
#ifdef ESP_PLATFORM
#include "sdkconfig.h"
#endif
// Experimental CompanionScene path, inert unless explicitly compiled with this
// gate. All calls require the sole LVGL owner/display lock.
#if defined(CONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT) && \
    CONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT
#include <lvgl.h>
#include <cstddef>
#include <cstdint>
namespace bounded_whale {
// Read-only backing store and callback must outlive the LVGL lifecycle. For Flash
// use the stable esp_partition_t descriptor as context, never a scene-owned file.
struct FrameView {
    const void* context = nullptr;
    bool (*read)(const void*, size_t, void*, size_t) = nullptr;
    size_t storage_size = 0, color_offset = 0, color_bytes = 0, alpha_offset = 0, alpha_bytes = 0;
    // Opt in only if bytes cannot change until the next accepted frame update.
    // Untagged callbacks retain complete validation for every draw task.
    bool immutable_backing = false;
};
struct Counters {
    size_t tasks = 0, blank = 0, rejected_updates = 0, validation_attempts = 0;
    uint64_t draw_total_us = 0, draw_max_us = 0, source_bytes = 0, source_reads = 0;
};
bool Initialize(const void* owner = nullptr);
// Fail closed during refresh or while any task owns the current view. Invalid
// views replace the prior frame with blank; they never retain stale frame data.
bool SetFrame(const FrameView& view, const void* owner = nullptr);
bool Stop(const void* owner = nullptr);
bool Release(const void* owner = nullptr);
const lv_image_dsc_t* Source();
Counters Statistics();
// Static cache/readers plus one output row; excludes source metadata and LVGL unit.
size_t WorkspaceBytes();
}  // namespace bounded_whale
#endif
