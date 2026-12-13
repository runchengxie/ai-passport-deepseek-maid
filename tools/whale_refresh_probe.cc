// Host workload experiment against actual LVGL. No device timing claims.
#include "companion_frames.h"
#include "companion_layout.h"
#include "reply_review.h"
#include <array>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <lvgl.h>
#include <vector>
std::vector<uint8_t> flash;
static uint64_t flushes, pixels;
static void Flush(lv_display_t *display, const lv_area_t *area, uint8_t *) {
  ++flushes;
  pixels += uint64_t(area->x2 - area->x1 + 1) * (area->y2 - area->y1 + 1);
  lv_display_flush_ready(display);
}
static uint64_t Micros() {
  return std::chrono::duration_cast<std::chrono::microseconds>(
             std::chrono::steady_clock::now().time_since_epoch())
      .count();
}
int main(int argc, char **argv) {
  assert(argc == 2);
  std::ifstream input(argv[1], std::ios::binary);
  assert(input);
  flash.assign(0x200000, 0xff);
  flash.insert(flash.end(), std::istreambuf_iterator<char>(input), {});
  struct Case {
    const char *name;
    bool animate, scroll, antialias;
    unsigned interval = 200;
    bool paginate = false;
  };
  const Case cases[] = {{"static_clip", false, false, true},
                        {"static_scroll", false, true, true},
                        {"animation_clip", true, false, true},
                        {"animation_scroll", true, true, true},
                        {"animation_scroll_nearest", true, true, false},
                        {"idle_clip_400", true, false, true, 400},
                        {"speech_pages", true, false, true, 200, true}};
  puts("[");
  for (unsigned c = 0; c < std::size(cases); ++c) {
    lv_init();
    auto *display = lv_display_create(240, 320);
    lv_display_set_color_format(display, LV_COLOR_FORMAT_RGB565);
    static uint16_t buffer[240 * 4];
    lv_display_set_buffers(display, buffer, nullptr, sizeof(buffer),
                           LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(display, Flush);
    auto *root = lv_screen_active();
    lv_obj_set_style_bg_color(root, lv_color_hex(0xf3f6f8), 0);
    auto *scene = lv_obj_create(root);
    lv_obj_remove_style_all(scene);
    lv_obj_set_size(scene, 240, CompanionLayout::kSceneHeight);
    lv_obj_set_pos(scene, 0, CompanionLayout::kSceneY);
    lv_obj_remove_flag(scene, LV_OBJ_FLAG_SCROLLABLE);
    auto *image = lv_image_create(scene);
    CompanionFrames frames;
    assert(frames.Initialize());
    alignas(uint16_t) std::array<uint8_t, 96 * 112 * 3> source{};
    assert(frames.Load(0, 0, reinterpret_cast<uint16_t *>(source.data()),
                       source.data() + 96 * 112 * 2));
    lv_image_dsc_t descriptor{};
    descriptor.header.magic = LV_IMAGE_HEADER_MAGIC;
    descriptor.header.cf = LV_COLOR_FORMAT_RGB565A8;
    descriptor.header.w = 96;
    descriptor.header.h = 112;
    descriptor.header.stride = 192;
    descriptor.data_size = source.size();
    descriptor.data = source.data();
    lv_image_set_src(image, &descriptor);
    lv_image_set_scale(image, 384);
    lv_image_set_antialias(image, cases[c].antialias);
    lv_obj_set_pos(image, 72, 28);
    auto *label = lv_label_create(root);
    lv_obj_set_pos(label, 17, CompanionLayout::kDialogY + 8);
    lv_obj_set_size(label, 206, 54);
    lv_label_set_text(
        label, "A long reply used to isolate scrolling cost. The character "
               "stays above the subtitle. This fixture intentionally exceeds "
               "the visible text box and repeats enough words to trigger "
               "circular scrolling. No voice or network requests are made.");
    lv_label_set_long_mode(label, cases[c].scroll
                                      ? LV_LABEL_LONG_SCROLL_CIRCULAR
                                      : LV_LABEL_LONG_CLIP);
    ReplyReview reply;
    auto fits = [label](std::string_view part) {
      lv_point_t size;
      lv_text_get_size(&size, std::string(part).c_str(),
                       lv_obj_get_style_text_font(label, LV_PART_MAIN),
                       lv_obj_get_style_text_letter_space(label, LV_PART_MAIN),
                       lv_obj_get_style_text_line_space(label, LV_PART_MAIN),
                       206, LV_TEXT_FLAG_NONE);
      return size.y <= 54;
    };
    if (cases[c].paginate) {
      reply.Set(lv_label_get_text(label));
      lv_label_set_text(label, std::string(reply.Page(fits)).c_str());
    }
    lv_refr_now(display);
    flushes = pixels = 0;
    uint64_t decode_us = 0, elapsed_us = 0;
    unsigned loads = 0;
    for (unsigned ms = 5; ms <= 10000; ms += 5) {
      auto begin = Micros();
      lv_tick_inc(5);
      if (cases[c].paginate && ms % 3000 == 0 && reply.Next(fits))
        lv_label_set_text(label, std::string(reply.Page(fits)).c_str());
      if (cases[c].animate && ms % cases[c].interval == 0) {
        auto start = Micros();
        assert(frames.Load(0, ++loads,
                           reinterpret_cast<uint16_t *>(source.data()),
                           source.data() + 96 * 112 * 2));
        decode_us += Micros() - start;
        lv_obj_invalidate(image);
      }
      lv_timer_handler();
      elapsed_us += Micros() - begin;
    }
    printf("%s{\"case\":\"%s\",\"simulated_ms\":10000,\"frame_loads\":%u,"
           "\"flush_calls\":%llu,\"flushed_pixels\":%llu,\"host_decode_us\":%"
           "llu,\"host_work_us\":%llu}",
           c ? ",\n" : "", cases[c].name, loads, (unsigned long long)flushes,
           (unsigned long long)pixels, (unsigned long long)decode_us,
           (unsigned long long)elapsed_us);
    lv_display_delete(display);
    lv_deinit();
  }
  puts("\n]");
}
