// Host experiment template; lvgl_row_render_probe.py injects pinned LVGL code.
#include "bounded_whale_draw.h"
#include "frame_rle.h"
#include "frame_sample_cache.h"
#include "lvgl.h"
#include "src/draw/lv_draw_image_private.h"
#include "src/draw/lv_draw_private.h"
#include "src/draw/sw/blend/lv_draw_sw_blend_private.h"
#include "src/draw/sw/lv_draw_sw.h"
#include "src/misc/lv_area_private.h"
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <vector>
void Require(bool ok) {
  if (!ok)
    throw std::runtime_error("invalid pack or pixel mismatch");
}
uint32_t U32(const uint8_t *p) {
  return p[0] | uint32_t(p[1]) << 8 | uint32_t(p[2]) << 16 |
         uint32_t(p[3]) << 24;
}
uint16_t U16(const uint8_t *p) { return p[0] | uint16_t(p[1]) << 8; }
void Read(FILE *f, size_t off, void *p, size_t n) {
  Require(!fseek(f, off, SEEK_SET) && fread(p, 1, n, f) == n);
}
struct Reader {
  FILE *f;
  size_t offset, remaining, used = 0, filled = 0, reads = 0, bytes = 0;
  std::array<uint8_t, 256> buffer{};
  bool Byte(uint8_t &v) {
    if (!remaining)
      return false;
    if (used == filled) {
      filled = std::min(remaining, buffer.size());
      Read(f, offset, buffer.data(), filled);
      offset += filled;
      used = 0;
      ++reads;
      bytes += filled;
    }
    v = buffer[used++];
    --remaining;
    return true;
  }
};
static bool fail_backing_reads = false;
static bool ReadBacking(const void *context, size_t offset, void *output,
                        size_t size) {
  if (fail_backing_reads) return false;
  auto *file = static_cast<FILE *>(const_cast<void *>(context));
  return !fseek(file, offset, SEEK_SET) && fread(output, 1, size, file) == size;
}
static bool fail_unit_allocation = false;
extern "C" void *__real_lv_malloc_zeroed(size_t);
extern "C" void *__wrap_lv_malloc_zeroed(size_t n) {
  return fail_unit_allocation ? nullptr : __real_lv_malloc_zeroed(n);
}
static constexpr int W = 192, H = 224;
static std::array<uint16_t, W * H> screen{};
static size_t flushes = 0, lease_checks = 0;
static void LeaseProbe(lv_event_t *) {
  Require(!bounded_whale::SetFrame({}));
  Require(!bounded_whale::Stop());
  ++lease_checks;
}
static bool FailBacking(const void *, size_t, void *, size_t) { return false; }

static void flush(lv_display_t *display, const lv_area_t *area,
                  uint8_t *bytes) {
  auto *p = reinterpret_cast<uint16_t *>(bytes);
  ++flushes;
  for (int y = area->y1; y <= area->y2; ++y)
    for (int x = area->x1; x <= area->x2; ++x)
      screen[y * W + x] = *p++;
  lv_display_flush_ready(display);
}
int main(int argc, char **argv) {
  try {
    Require(argc == 2 || argc == 3);
    int lines = argc == 3 ? atoi(argv[2]) : 7;
    Require(lines > 0 && lines <= 7);
    FILE *f = fopen(argv[1], "rb");
    Require(f);
    setvbuf(f, nullptr, _IONBF, 0);
    Require(!fseek(f, 0, SEEK_END));
    long actual = ftell(f);
    Require(actual >= 32 && actual <= 8 * 1024 * 1024);
    uint8_t h[32];
    Read(f, 0, h, 32);
    size_t count = U16(h + 14) * 4, size = U32(h + 16), table = U32(h + 20);
    Require(!memcmp(h, "WHALE02\0", 8) && U16(h + 8) == 96 &&
            U16(h + 10) == 112 && h[12] == 5 && h[13] == 4 && count > 0 &&
            count <= 400 && table == count * 8 && size == size_t(actual) &&
            size >= 32 + table);
    lv_init();
    auto *display = lv_display_create(W, H);
    lv_display_set_color_format(display, LV_COLOR_FORMAT_RGB565);
    static uint16_t buffer[W * 7];
    lv_display_set_buffers(display, buffer, nullptr, W * lines * 2,
                           LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(display, flush);
    fail_unit_allocation = true;
    Require(!bounded_whale::Initialize());
    fail_unit_allocation = false;
    Require(bounded_whale::Initialize());
    Require(bounded_whale::WorkspaceBytes() <= 2048);
    auto *root = lv_screen_active();
    lv_obj_set_style_bg_color(root, lv_color_hex(0x395d73), 0);
    lv_refr_now(display);
    const auto background = screen[0];
    size_t comparisons = 0, pixels = 0;
    bounded_whale::FrameView last_view;
    for (size_t index = 0; index < count; ++index) {
      uint8_t e[8], p[4];
      Read(f, 32 + index * 8, e, 8);
      size_t off = U32(e), len = U32(e + 4);
      Require(off >= 32 + table && off <= size && len >= 5 &&
              len <= size - off);
      Read(f, off, p, 4);
      size_t cb = U32(p);
      Require(cb && cb < len - 4);
      std::array<uint16_t, 96 * 112> rgb{};
      std::array<uint8_t, 96 * 112> alpha{};
      Reader reader{f, off, len};
      Require(DecodeAlphaFrame(reader, rgb.data(), alpha.data(), rgb.size()));
      std::array<uint8_t, 96 * 112 * 3> planar{};
      memcpy(planar.data(), rgb.data(), rgb.size() * 2);
      memcpy(planar.data() + rgb.size() * 2, alpha.data(), alpha.size());
      for (lv_point_t pivot :
           {lv_point_t{0, 0}, lv_point_t{48, 56}, lv_point_t{17, 39}}) {
        if (index && pivot.x != 48)
          continue;
        for (lv_point_t origin : {lv_point_t{24, 32}, lv_point_t{-13, -9}}) {
          for (int opacity : {255, 127}) {
            if (index && opacity != 255)
              continue;
            lv_image_dsc_t reference{};
            reference.header.magic = LV_IMAGE_HEADER_MAGIC;
            reference.header.cf = LV_COLOR_FORMAT_RGB565A8;
            reference.header.w = 96;
            reference.header.h = 112;
            reference.header.stride = 192;
            reference.data = planar.data();
            reference.data_size = planar.size();
            auto *image = lv_image_create(root);
            lv_image_set_src(image, &reference);
            lv_image_set_pivot(image, pivot.x, pivot.y);
            lv_image_set_scale(image, 384);
            lv_obj_set_pos(image, origin.x, origin.y);
            lv_obj_set_style_image_opa(image, opacity, 0);
            lv_obj_invalidate(root);
            lv_refr_now(display);
            auto expected = screen;
            lv_obj_delete(image);
            last_view = {f,  ReadBacking,  size,        off + 4,
                         cb, off + 4 + cb, len - 4 - cb, true};
            Require(bounded_whale::SetFrame(last_view));
            image = lv_image_create(root);
            lv_image_set_src(image, bounded_whale::Source());
            if (index == 0) {
              lv_obj_add_flag(image, LV_OBJ_FLAG_SEND_DRAW_TASK_EVENTS);
              lv_obj_add_event_cb(image, LeaseProbe, LV_EVENT_DRAW_TASK_ADDED,
                                  nullptr);
            }
            lv_image_set_pivot(image, pivot.x, pivot.y);
            lv_image_set_scale(image, 384);
            lv_obj_set_pos(image, origin.x, origin.y);
            lv_obj_set_style_image_opa(image, opacity, 0);
            lv_obj_invalidate(root);
            const auto validation_before = bounded_whale::Statistics().validation_attempts;
            lv_refr_now(display);
            Require(bounded_whale::Statistics().validation_attempts == validation_before + 1);
            if (index == 0) {
              lv_obj_invalidate(root);
              lv_refr_now(display);
              Require(bounded_whale::Statistics().validation_attempts == validation_before + 1);
            }
            if (expected != screen) {
              size_t differences = 0;
              for (size_t i = 0; i < screen.size(); ++i) {
                if (expected[i] != screen[i] && differences < 8)
                  fprintf(stderr, " at%zu,%zu exp%04x got%04x\n", i % W, i / W,
                          expected[i], screen[i]);
                differences += expected[i] != screen[i];
              }
              fprintf(
                  stderr,
                  "frame%zu pivot%d,%d origin%d,%d opacity%d differences%zu\n",
                  index, pivot.x, pivot.y, origin.x, origin.y, opacity,
                  differences);
              Require(false);
            }
            ++comparisons;
            pixels += screen.size();
            lv_obj_delete(image);
          }
        }
      }
    }
    Require(bounded_whale::SetFrame(last_view));
    auto *partial_image = lv_image_create(root);
    lv_image_set_src(partial_image, bounded_whale::Source());
    lv_image_set_scale(partial_image, 384);
    lv_image_set_pivot(partial_image, 0, 0);
    lv_obj_set_pos(partial_image, 0, H - 2);
    const auto before_partial = bounded_whale::Statistics();
    lv_obj_invalidate(root);
    lv_refr_now(display);
    const auto partial_bytes = bounded_whale::Statistics().source_bytes - before_partial.source_bytes;
    const auto stream_bytes = last_view.color_bytes + last_view.alpha_bytes;
    if (stream_bytes > 4096) Require(partial_bytes <= stream_bytes + 3072);
    lv_obj_delete(partial_image);
    Require(bounded_whale::SetFrame(last_view));
    auto *late_failure_image = lv_image_create(root);
    lv_image_set_src(late_failure_image, bounded_whale::Source());
    lv_image_set_scale(late_failure_image, 384);
    lv_obj_invalidate(root);
    lv_refr_now(display);  // Complete initial validation and a successful render.
    const auto before_late_failure = bounded_whale::Statistics();
    fail_backing_reads = true;
    lv_obj_invalidate(root);
    lv_refr_now(display);  // Rendering I/O fails after the cached validation.
    fail_backing_reads = false;
    const auto after_late_failure = bounded_whale::Statistics();
    Require(after_late_failure.blank > before_late_failure.blank);
    lv_obj_invalidate(root);
    lv_refr_now(display);  // Restoring I/O alone must not revive a poisoned view.
    const auto poisoned = bounded_whale::Statistics();
    Require(poisoned.source_reads == after_late_failure.source_reads);
    Require(poisoned.validation_attempts == before_late_failure.validation_attempts);
    for (auto pixel : screen) Require(pixel == background);
    Require(bounded_whale::SetFrame(last_view));
    lv_obj_invalidate(root);
    lv_refr_now(display);
    Require(bounded_whale::Statistics().validation_attempts == poisoned.validation_attempts + 1);
    lv_obj_delete(late_failure_image);
    auto mutable_view = last_view;
    mutable_view.immutable_backing = false;
    Require(bounded_whale::SetFrame(mutable_view));
    auto *mutable_image = lv_image_create(root);
    lv_image_set_src(mutable_image, bounded_whale::Source());
    lv_image_set_scale(mutable_image, 384);
    auto before_mutable = bounded_whale::Statistics();
    lv_obj_invalidate(root);
    lv_refr_now(display);
    auto after_mutable = bounded_whale::Statistics();
    Require(after_mutable.validation_attempts - before_mutable.validation_attempts ==
            after_mutable.tasks - before_mutable.tasks);
    Require(after_mutable.validation_attempts > before_mutable.validation_attempts + 1);
    lv_obj_delete(mutable_image);
    auto blank_scene = [&](int scale) {
      auto *image = lv_image_create(root);
      lv_image_set_src(image, bounded_whale::Source());
      lv_image_set_scale(image, scale);
      lv_obj_set_pos(image, 24, 32);
      lv_obj_invalidate(root);
      lv_refr_now(display);
      for (auto pixel : screen)
        Require(pixel == background);
      lv_obj_delete(image);
    };
    Require(bounded_whale::SetFrame(last_view));
    blank_scene(256);
    auto truncated = last_view;
    truncated.alpha_bytes = 1;
    Require(bounded_whale::SetFrame(truncated));
    const auto before_invalid = bounded_whale::Statistics().validation_attempts;
    blank_scene(384);
    Require(bounded_whale::Statistics().validation_attempts == before_invalid + 1);
    auto failed = last_view;
    failed.read = FailBacking;
    Require(bounded_whale::SetFrame(failed));
    blank_scene(384);
    Require(lease_checks > 0);
    // Invalid-frame replacement clears the old view; no stale image or stock
    // read.
    Require(!bounded_whale::SetFrame({}));
    auto *image = lv_image_create(root);
    lv_image_set_src(image, bounded_whale::Source());
    lv_image_set_scale(image, 384);
    lv_obj_set_pos(image, 24, 32);
    lv_obj_invalidate(root);
    lv_refr_now(display);
    for (auto pixel : screen)
      Require(pixel == background);
    lv_obj_delete(image);
    // Keep descriptor lifetime after stop and after scene deletion; tasks
    // remain blank.
    Require(bounded_whale::Stop());
    image = lv_image_create(root);
    lv_image_set_src(image, bounded_whale::Source());
    lv_image_set_scale(image, 384);
    lv_obj_invalidate(root);
    lv_refr_now(display);
    for (auto pixel : screen)
      Require(pixel == background);
    auto before = bounded_whale::Statistics().tasks;
    lv_obj_delete(image);
    lv_obj_invalidate(root);
    lv_refr_now(display);
    Require(bounded_whale::Statistics().tasks == before);
    auto stats = bounded_whale::Statistics();
    lv_display_delete(display);
    lv_deinit();
    fclose(f);
    printf(
        "{\"frames_verified\":%zu,\"scene_comparisons\":%zu,\"screen_pixels_"
        "compared\":%zu,"
        "\"custom_tasks\":%zu,\"blank_tasks\":%zu,\"flushes\":%zu,\"equal\":"
        "true,"
        "\"lease_checks\":%zu,\"static_workspace_bytes\":%zu,\"draw_total_us\":"
        "%llu,"
        "\"draw_max_us\":%llu,\"source_bytes\":%llu,\"source_reads\":%llu,\"validation_attempts\":%zu}\n",
        count, comparisons, pixels, stats.tasks, stats.blank, flushes,
        lease_checks, bounded_whale::WorkspaceBytes(),
        static_cast<unsigned long long>(stats.draw_total_us),
        static_cast<unsigned long long>(stats.draw_max_us),
        static_cast<unsigned long long>(stats.source_bytes),
        static_cast<unsigned long long>(stats.source_reads), stats.validation_attempts);
  } catch (const std::exception &e) {
    fprintf(stderr, "%s\n", e.what());
    return 1;
  }
}
