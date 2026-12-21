/* Pinned LVGL9.5.0 transform-derived portions:
MIT licence
Copyright (c) 2025 LVGL Kft

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
associated documentation files (the “Software”), to deal in the Software without restriction,
including without limitation the rights to use, copy, modify, merge, publish, distribute,
sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial
portions of the Software.

THE SOFTWARE IS PROVIDED “AS IS”, WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT
NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES
OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

*/
#include "bounded_whale_draw.h"
#if defined(CONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT) && \
    CONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT
#include <algorithm>
#include <array>
#include <cstring>
#include <optional>
#ifdef ESP_PLATFORM
#include <esp_timer.h>
#else
#include <chrono>
#endif
#include "frame_sample_cache.h"
#include "lv_version.h"
#include "src/core/lv_global.h"
#include "src/core/lv_refr_private.h"
#include "src/display/lv_display_private.h"
#include "src/draw/lv_draw_image_private.h"
#include "src/draw/lv_draw_private.h"
#include "src/draw/sw/blend/lv_draw_sw_blend_private.h"
#include "src/draw/sw/lv_draw_sw.h"
#include "src/misc/lv_area_private.h"
#if LVGL_VERSION_MAJOR != 9 || LVGL_VERSION_MINOR != 5 || LVGL_VERSION_PATCH != 0
#error "Bounded renderer requires pinned LVGL9.5.0"
#endif
#if LV_USE_OS != LV_OS_NONE || LV_DRAW_SW_DRAW_UNIT_CNT != 1 || \
    LV_USE_DRAW_SW_ASM != LV_DRAW_SW_ASM_NONE
#error "Bounded renderer requires synchronous single-unit software rendering without assembly"
#endif
namespace bounded_whale {
namespace {
static Counters counters;
static uint64_t NowMicros() {
#ifdef ESP_PLATFORM
    return static_cast<uint64_t>(esp_timer_get_time());
#else
    return static_cast<uint64_t>(std::chrono::duration_cast<std::chrono::microseconds>(
                                     std::chrono::steady_clock::now().time_since_epoch())
                                     .count());
#endif
}
struct Reader {
    const FrameView& view;
    size_t offset, remaining, used = 0, filled = 0;
    std::array<uint8_t, 256> buffer{};
    bool failed = false;
    bool Byte(uint8_t& value) {
        if (failed || !remaining)
            return false;
        if (used == filled) {
            filled = std::min(remaining, buffer.size());
            if (!view.read(view.context, offset, buffer.data(), filled)) {
                failed = true;
                return false;
            }
            counters.source_bytes += filled;
            ++counters.source_reads;
            offset += filled;
            used = 0;
        }
        value = buffer[used++];
        --remaining;
        return true;
    }
};
using Cache = FrameSampleCache<Reader, 96, 112>;
struct Workspace {
    Reader color, alpha;
    Cache rows;
    explicit Workspace(const FrameView& view)
        : color{view, view.color_offset, view.color_bytes},
          alpha{view, view.alpha_offset, view.alpha_bytes},
          rows(color, alpha) {}
};
struct Draw {
    int scale_x = 384, scale_y = 384;
    lv_point_t pivot;
};
static std::optional<Workspace> workspace_storage;
static std::array<uint16_t, 144> output_colors{};
static std::array<uint8_t, 144> output_alpha{};
static FrameView frame;
static lv_image_dsc_t source{};
static lv_draw_unit_t* unit = nullptr;
static lv_draw_task_t* active_task = nullptr;
static Cache* cache = nullptr;
static lv_point_t origin;

static size_t pending = 0;
static bool enabled = false, leased = false;
enum class Validation { Unchecked, Passed, Failed };
static Validation validation = Validation::Unchecked;
static const void* owner_key = nullptr;
static void OnRow(int x, int y, int width, const uint16_t* colors, const uint8_t* alpha) {
    lv_area_t row{x + origin.x, y + origin.y, x + origin.x + width - 1, y + origin.y};
    lv_draw_sw_blend_dsc_t blend{};
    blend.blend_area = &row;
    blend.src_area = &row;
    blend.mask_area = &row;
    blend.src_buf = colors;
    blend.src_stride = width * 2;
    blend.src_color_format = LV_COLOR_FORMAT_RGB565;
    blend.mask_buf = alpha;
    blend.mask_stride = width;
    blend.mask_res = LV_DRAW_SW_MASK_RES_CHANGED;
    blend.opa = static_cast<const lv_draw_image_dsc_t*>(active_task->draw_dsc)->opa;
    blend.blend_mode = LV_BLEND_MODE_NORMAL;
    lv_draw_sw_blend(active_task, &blend);  // consumes source row synchronously; queues nothing
}
// BEGIN PINNED KERNEL
typedef struct {
    int32_t x_in;
    int32_t y_in;
    int32_t x_out;
    int32_t y_out;
    int32_t sinma;
    int32_t cosma;
    int32_t scale_x;
    int32_t scale_y;
    int32_t angle;
    int32_t pivot_x_256;
    int32_t pivot_y_256;
    lv_point_t pivot;
} point_transform_dsc_t;
static void transform_point_upscaled(point_transform_dsc_t* t, int32_t xin, int32_t yin,
                                     int32_t* xout, int32_t* yout) {
    if (t->angle == 0 && t->scale_x == LV_SCALE_NONE && t->scale_y == LV_SCALE_NONE) {
        *xout = xin * 256;
        *yout = yin * 256;
        return;
    }

    xin -= t->pivot.x;
    yin -= t->pivot.y;

    if (t->angle == 0) {
        *xout = ((int32_t)(xin * 256 * 256 / t->scale_x)) + (t->pivot_x_256);
        *yout = ((int32_t)(yin * 256 * 256 / t->scale_y)) + (t->pivot_y_256);
    } else if (t->scale_x == LV_SCALE_NONE && t->scale_y == LV_SCALE_NONE) {
        *xout = ((t->cosma * xin - t->sinma * yin) >> 2) + (t->pivot_x_256);
        *yout = ((t->sinma * xin + t->cosma * yin) >> 2) + (t->pivot_y_256);
    } else {
        *xout = (((t->cosma * xin - t->sinma * yin) * 256 / t->scale_x) >> 2) + (t->pivot_x_256);
        *yout = (((t->sinma * xin + t->cosma * yin) * 256 / t->scale_y) >> 2) + (t->pivot_y_256);
    }
}
uint16_t probe_color_16_16_mix(uint16_t c1, uint16_t c2, uint8_t mix) {
    if (mix == 255)
        return c1;
    if (mix == 0)
        return c2;
    if (c1 == c2)
        return c1;

    uint16_t ret;

    /* Source: https://stackoverflow.com/a/50012418/1999969*/
    mix = (uint32_t)((uint32_t)mix + 4) >> 3;

    /*0x7E0F81F = 0b00000111111000001111100000011111*/
    uint32_t bg = (uint32_t)(c2 | ((uint32_t)c2 << 16)) & 0x7E0F81F;
    uint32_t fg = (uint32_t)(c1 | ((uint32_t)c1 << 16)) & 0x7E0F81F;
    uint32_t result = ((((fg - bg) * mix) >> 5) + bg) & 0x7E0F81F;
    ret = (uint16_t)(result >> 16) | result;

    return ret;
}

static void sample_rows(const uint8_t* src, int32_t src_w, int32_t src_h, int32_t src_stride,
                        int32_t xs_ups, int32_t ys_ups, int32_t xs_step, int32_t ys_step,
                        int32_t x_end, uint16_t* cbuf, uint8_t* abuf, bool src_has_a8, bool aa) {
    int32_t xs_ups_start = xs_ups;
    int32_t ys_ups_start = ys_ups;

    /*Must be signed type, because we would use negative array index calculated from stride*/
    (void)src;
    (void)src_stride; /*alpha map stride is always half of RGB map stride*/

    int32_t x;
    for (x = 0; x < x_end; x++) {
        xs_ups = xs_ups_start + ((xs_step * x) >> 8);
        ys_ups = ys_ups_start + ((ys_step * x) >> 8);

        int32_t xs_int = xs_ups >> 8;
        int32_t ys_int = ys_ups >> 8;

        /*Fully out of the image*/
        if (xs_int < 0 || xs_int >= src_w || ys_int < 0 || ys_int >= src_h) {
            abuf[x] = 0x00;
            continue;
        }

        /*Get the direction the hor and ver neighbor
         *`fract` will be in range of 0x00..0xFF and `next` (+/-1) indicates the direction*/
        int32_t xs_fract = xs_ups & 0xFF;
        int32_t ys_fract = ys_ups & 0xFF;

        int32_t x_next;
        int32_t y_next;
        if (xs_fract < 0x80) {
            x_next = -1;
            xs_fract = (0x7F - xs_fract) * 2;
        } else {
            x_next = 1;
            xs_fract = (xs_fract - 0x80) * 2;
        }
        if (ys_fract < 0x80) {
            y_next = -1;
            ys_fract = (0x7F - ys_fract) * 2;
        } else {
            y_next = 1;
            ys_fract = (ys_fract - 0x80) * 2;
        }

        cbuf[x] = cache->Color(xs_int, ys_int);

        if (aa && xs_int + x_next >= 0 && xs_int + x_next <= src_w - 1 && ys_int + y_next >= 0 &&
            ys_int + y_next <= src_h - 1) {
            uint16_t px_hor = cache->Color(xs_int + x_next, ys_int);
            uint16_t px_ver = cache->Color(xs_int, ys_int + y_next);

            if (src_has_a8) {
                abuf[x] = cache->Alpha(xs_int, ys_int);

                lv_opa_t a_hor = cache->Alpha(xs_int + x_next, ys_int);
                lv_opa_t a_ver = cache->Alpha(xs_int, ys_int + y_next);

                if (a_ver != abuf[x])
                    a_ver = ((a_ver * ys_fract) + (abuf[x] * (0x100 - ys_fract))) >> 8;
                if (a_hor != abuf[x])
                    a_hor = ((a_hor * xs_fract) + (abuf[x] * (0x100 - xs_fract))) >> 8;
                abuf[x] = (a_ver + a_hor) >> 1;

                if (abuf[x] == 0x00)
                    continue;
            } else {
                abuf[x] = 0xff;
            }

            if (cbuf[x] != px_ver || cbuf[x] != px_hor) {
                uint16_t v = probe_color_16_16_mix(px_ver, cbuf[x], ys_fract);
                uint16_t h = probe_color_16_16_mix(px_hor, cbuf[x], xs_fract);
                cbuf[x] = probe_color_16_16_mix(h, v, LV_OPA_50);
            }
        }
        /*Partially out of the image*/
        else {
            lv_opa_t a;
            if (src_has_a8) {
                a = cache->Alpha(xs_int, ys_int);
            } else {
                a = 0xff;
            }

            if ((xs_int == 0 && x_next < 0) || (xs_int == src_w - 1 && x_next > 0)) {
                abuf[x] = (a * (0xFF - xs_fract)) >> 8;
            } else if ((ys_int == 0 && y_next < 0) || (ys_int == src_h - 1 && y_next > 0)) {
                abuf[x] = (a * (0xFF - ys_fract)) >> 8;
            } else {
                abuf[x] = a;
            }
        }
    }
}
static bool RenderRows(const lv_area_t* dest_area, const Draw* draw_dsc, const uint8_t* src) {
    point_transform_dsc_t tr_dsc{};
    tr_dsc.scale_x = draw_dsc->scale_x;
    tr_dsc.scale_y = draw_dsc->scale_y;
    tr_dsc.pivot = draw_dsc->pivot;
    tr_dsc.pivot_x_256 = tr_dsc.pivot.x * 256;
    tr_dsc.pivot_y_256 = tr_dsc.pivot.y * 256;
    int src_w = 96, src_h = 112, dest_w = dest_area->x2 - dest_area->x1 + 1,
        dest_h = dest_area->y2 - dest_area->y1 + 1;
    bool is_rotated = false;
    int32_t xs_ups = 0, ys_ups = 0, ys_ups_start = 0, ys_step_256_original = 0, xs_step_256 = 0,
            ys_step_256 = 0;
    /*If scaled only make some simplification to avoid rounding errors.
     *For example if there is a 100x100 image zoomed to 300%
     *The destination area in X will be x1=0; x2=299
     *When the step is calculated below it will think that stepping
     *1/3 pixels on the original image will result in 300% zoom.
     *However this way the last pixel will be on the 99.67 coordinate.
     *As it's larger than 99.5 LVGL will start to mix the next coordinate
     *which is out of the image, so will make the pixel more transparent.
     *To avoid it in case of scale only limit the coordinates to the 0..297 range,
     *that is to 0..(src_w-1)*zoom */
    if (is_rotated == false) {
        int32_t xs1_ups, ys1_ups, xs2_ups, ys2_ups;

        int32_t x_max =
            (((src_w - 1 - draw_dsc->pivot.x) * draw_dsc->scale_x) >> 8) + draw_dsc->pivot.x;
        int32_t y_max =
            (((src_h - 1 - draw_dsc->pivot.y) * draw_dsc->scale_y) >> 8) + draw_dsc->pivot.y;

        lv_area_t dest_area_limited;
        dest_area_limited.x1 = dest_area->x1 > x_max ? x_max : dest_area->x1;
        dest_area_limited.x2 = dest_area->x2 > x_max ? x_max : dest_area->x2;
        dest_area_limited.y1 = dest_area->y1 > y_max ? y_max : dest_area->y1;
        dest_area_limited.y2 = dest_area->y2 > y_max ? y_max : dest_area->y2;

        transform_point_upscaled(&tr_dsc, dest_area_limited.x1, dest_area_limited.y1, &xs1_ups,
                                 &ys1_ups);
        transform_point_upscaled(&tr_dsc, dest_area_limited.x2, dest_area_limited.y2, &xs2_ups,
                                 &ys2_ups);

        int32_t xs_diff = xs2_ups - xs1_ups;
        int32_t ys_diff = ys2_ups - ys1_ups;
        xs_step_256 = 0;
        ys_step_256_original = 0;
        if (dest_w > 1) {
            xs_step_256 = (256 * xs_diff) / (dest_w - 1);
        }
        if (dest_h > 1) {
            ys_step_256_original = (256 * ys_diff) / (dest_h - 1);
        }

        xs_ups = xs1_ups + 0x80;
        ys_ups_start = ys1_ups + 0x80;
    }

    int32_t y;
    for (y = 0; y < dest_h; y++) {
        if (is_rotated == false) {
            ys_ups = ys_ups_start + ((ys_step_256_original * y) >> 8);
            ys_step_256 = 0;
        } else {
            int32_t xs1_ups, ys1_ups, xs2_ups, ys2_ups;
            transform_point_upscaled(&tr_dsc, dest_area->x1, dest_area->y1 + y, &xs1_ups, &ys1_ups);
            transform_point_upscaled(&tr_dsc, dest_area->x2, dest_area->y1 + y, &xs2_ups, &ys2_ups);

            int32_t xs_diff = xs2_ups - xs1_ups;
            int32_t ys_diff = ys2_ups - ys1_ups;
            xs_step_256 = 0;
            ys_step_256 = 0;
            if (dest_w > 1) {
                xs_step_256 = (256 * xs_diff) / (dest_w - 1);
                ys_step_256 = (256 * ys_diff) / (dest_w - 1);
            }

            xs_ups = xs1_ups + 0x80;
            ys_ups = ys1_ups + 0x80;
        }

        output_colors.fill(0);
        output_alpha.fill(0);
        auto* c = output_colors.data();
        auto* a = output_alpha.data();
        sample_rows(src, 96, 112, 192, xs_ups, ys_ups, xs_step_256, ys_step_256, dest_w, c, a, true,
                    true);
        if (cache->Failed())
            return false;
        OnRow(dest_area->x1, dest_area->y1 + y, dest_w, c, a);
    }
    return true;
}
// END PINNED KERNEL
static bool Valid(const FrameView& v) {
    return v.context && v.read && v.color_bytes && v.alpha_bytes && v.color_bytes <= 96 * 112 * 4 &&
           v.alpha_bytes <= 96 * 112 * 4 && v.color_offset <= v.storage_size &&
           v.color_bytes <= v.storage_size - v.color_offset && v.alpha_offset <= v.storage_size &&
           v.alpha_bytes <= v.storage_size - v.alpha_offset &&
           v.alpha_offset == v.color_offset + v.color_bytes;
}
template <class Value>
[[gnu::noinline]] static bool ValidateChannel(size_t offset, size_t bytes) {
    Reader reader{frame, offset, bytes};
    FrameRleCursor<Reader, Value> cursor(reader, 96 * 112);
    return cursor.Skip(96 * 112) && cursor.Finish() && !reader.failed;
}
static bool Validate() {
    ++counters.validation_attempts;
    return ValidateChannel<uint16_t>(frame.color_offset, frame.color_bytes) &&
           ValidateChannel<uint8_t>(frame.alpha_offset, frame.alpha_bytes);
}
static int32_t Evaluate(lv_draw_unit_t* u, lv_draw_task_t* task) {
    if (task->type != LV_DRAW_TASK_TYPE_IMAGE)
        return 0;
    auto* d = static_cast<lv_draw_image_dsc_t*>(task->draw_dsc);
    if (d->src != &source)
        return 0;
    task->preferred_draw_unit_id = u->idx;
    task->preference_score = 0;
    ++pending;
    return 1;
}
static bool RenderTask(lv_draw_task_t* task) {
    const auto* d = static_cast<const lv_draw_image_dsc_t*>(task->draw_dsc);
    if (!enabled || active_task || !task->target_layer ||
        task->target_layer->color_format != LV_COLOR_FORMAT_RGB565 || d->scale_x != 384 ||
        d->scale_y != 384 || d->rotation || d->recolor_opa || d->colorkey || d->bitmap_mask_src ||
        d->blend_mode != LV_BLEND_MODE_NORMAL || d->clip_radius || d->tile || d->skew_x ||
        d->skew_y || !d->antialias)
        return false;
    // Immutable Flash bytes are validated once per accepted frame lease. Unknown
    // callbacks keep per-task validation; a failed validation is cached too.
    if (frame.immutable_backing) {
        if (validation == Validation::Unchecked)
            validation = Validate() ? Validation::Passed : Validation::Failed;
        if (validation != Validation::Passed)
            return false;
    } else if (!Validate())
        return false;
    active_task = task;
    origin = {task->area.x1, task->area.y1};
    workspace_storage.emplace(frame);
    auto& workspace = *workspace_storage;
    cache = &workspace.rows;
    lv_area_t clipped;
    bool ok = true;
    if (lv_area_intersect(&clipped, &task->_real_area, &task->clip_area)) {
        clipped.x1 -= origin.x;
        clipped.x2 -= origin.x;
        clipped.y1 -= origin.y;
        clipped.y2 -= origin.y;
        const int32_t width = lv_area_get_width(&clipped);
        if (width <= 0 || width > 144)
            ok = false;
        else {
            // Match pinned stock strip partition: interpolation rounding depends on it.
            auto* display = lv_refr_get_disp_refreshing();
            if (!display || lv_display_get_color_format(display) != LV_COLOR_FORMAT_RGB565) {
                workspace_storage.reset();
                active_task = nullptr;
                cache = nullptr;
                return false;
            }
            const int32_t maximum = 4 * lv_display_get_horizontal_resolution(display) * 2;
            const int32_t height =
                std::min<int32_t>(maximum / (width * 3), lv_area_get_height(&clipped));
            if (height <= 0)
                ok = false;
            else {
                Draw draw{384, 384, d->pivot};
                for (int32_t y = clipped.y1; ok && y <= clipped.y2; y += height) {
                    lv_area_t strip{clipped.x1, y, clipped.x2,
                                    std::min<int32_t>(clipped.y2, y + height - 1)};
                    ok = RenderRows(&strip, &draw, nullptr);
                }
            }
        }
    }
    // A separate full cursor already verified an immutable frame. Do not
    // decode its invisible tail again for each display fragment.
    if (!frame.immutable_backing)
        ok = ok && workspace.rows.Finish();
    ok = ok && !workspace.rows.Failed() && !workspace.color.failed && !workspace.alpha.failed;
    if (!ok && frame.immutable_backing)
        validation = Validation::Failed;
    workspace_storage.reset();
    active_task = nullptr;
    cache = nullptr;
    return ok;
}
static int32_t Dispatch(lv_draw_unit_t* u, lv_layer_t* layer) {
    if (active_task)
        return 0;
    auto* task = lv_draw_get_available_task(layer, nullptr, u->idx);
    if (!task)
        return LV_DRAW_UNIT_IDLE;
    if (!lv_draw_layer_alloc_buf(layer))
        return LV_DRAW_UNIT_IDLE;
    task->state = LV_DRAW_TASK_STATE_IN_PROGRESS;
    task->draw_unit = u;
    ++counters.tasks;
    const auto started = NowMicros();
    if (!RenderTask(task))
        ++counters.blank;
    const auto elapsed = NowMicros() - started;
    counters.draw_total_us += elapsed;
    counters.draw_max_us = std::max(counters.draw_max_us, elapsed);
    task->state = LV_DRAW_TASK_STATE_FINISHED;
    if (pending)
        --pending;
    lv_draw_dispatch_request();
    return 1;
}
static int32_t Delete(lv_draw_unit_t*) {
    workspace_storage.reset();
    cache = nullptr;
    active_task = nullptr;
    unit = nullptr;
    enabled = false;
    leased = false;
    owner_key = nullptr;
    frame = {};
    validation = Validation::Unchecked;
    pending = 0;
    return 0;
}
static bool CanUpdate(const void* owner) {
    auto* display = lv_refr_get_disp_refreshing();
    if (!unit || !leased || owner != owner_key || pending || active_task ||
        (display && display->rendering_in_progress)) {
        ++counters.rejected_updates;
        return false;
    }
    return true;
}
}  // namespace
bool Initialize(const void* owner) {
    if (leased)
        return owner_key == owner;
    if (unit) {
        leased = true;
        owner_key = owner;
        return true;
    }
    // Pinned lv_draw_create_unit dereferences allocation failure after an
    // assertion. Register the identical heap-owned unit with a checked allocation
    // so initial low memory can safely retain the ordinary source-buffer path.
    auto& info = LV_GLOBAL_DEFAULT()->draw_info;
    if (info.unit_cnt >= 255)
        return false;
    unit = static_cast<lv_draw_unit_t*>(lv_malloc_zeroed(sizeof(lv_draw_unit_t)));
    if (!unit)
        return false;
    unit->next = info.unit_head;
    info.unit_head = unit;
    unit->idx = ++info.unit_cnt;
    leased = true;
    owner_key = owner;
    unit->name = "BOUNDED_WHALE_EXPERIMENT";
    unit->evaluate_cb = Evaluate;
    unit->dispatch_cb = Dispatch;
    unit->delete_cb = Delete;
    source.header.magic = LV_IMAGE_HEADER_MAGIC;
    source.header.cf = LV_COLOR_FORMAT_PROPRIETARY_START;
    source.header.w = 96;
    source.header.h = 112;
    source.data = reinterpret_cast<const uint8_t*>(&frame);
    source.data_size = sizeof(frame);
    return true;
}
bool SetFrame(const FrameView& view, const void* owner) {
    if (!CanUpdate(owner))
        return false;
    enabled = Valid(view);
    frame = enabled ? view : FrameView{};
    validation = Validation::Unchecked;
    return enabled;
}
bool Stop(const void* owner) {
    if (!CanUpdate(owner))
        return false;
    enabled = false;
    frame = {};
    validation = Validation::Unchecked;
    return true;
}
bool Release(const void* owner) {
    if (!Stop(owner))
        return false;
    leased = false;
    owner_key = nullptr;
    return true;
}
const lv_image_dsc_t* Source() { return unit ? &source : nullptr; }
Counters Statistics() { return counters; }
size_t WorkspaceBytes() {
    return sizeof(workspace_storage) + sizeof(output_colors) + sizeof(output_alpha);
}
}  // namespace bounded_whale
#endif
