// Same actual CompanionScene header in default and experimental builds.
#include "companion_scene.h"
#include <array>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iterator>
#include <memory>
#include <vector>
std::vector<uint8_t> flash;
size_t source_allocations = 0, source_frees = 0;
// Actual production initializer against the actual CompanionScene and LVGL.
// Board settings, locking and unrelated layout ownership stay host adapters.
struct DisplayLockGuard {
  explicit DisplayLockGuard(void *) {}
};
struct Settings {
  explicit Settings(const char *) {}
  bool GetBool(const char *, bool d) { return d; }
};
class LocalDisplayInitProbe {
public:
  bool zh_ = false, menu_ = false, power_save_ = false;
  std::unique_ptr<int> gif_controller_;
  std::unique_ptr<CompanionScene> scene_;
  lv_obj_t *emoji_box_ = nullptr, *status_label_ = nullptr,
           *emoji_label_ = nullptr, *emoji_image_ = nullptr;
  CompanionPhase phase_ = CompanionPhase::Listening;
  bool IsSetupUICalled() { return true; }
  void ApplyLayout() {}
  void InitializeCompanion();
};
#include "local_display_init.inc"
static std::array<uint16_t, 240 * 320> screen;
static void flush(lv_display_t *display, const lv_area_t *area,
                  uint8_t *bytes) {
  auto *p = reinterpret_cast<const uint16_t *>(bytes);
  for (int y = area->y1; y <= area->y2; ++y)
    for (int x = area->x1; x <= area->x2; ++x)
      screen[y * 240 + x] = *p++;
  lv_display_flush_ready(display);
}
int main(int argc, char **argv) {
  assert(argc == 3);
  std::ifstream input(argv[1], std::ios::binary);
  flash.assign(0x200000, 0xff);
  flash.insert(flash.end(), std::istreambuf_iterator<char>(input), {});
  lv_init();
  auto *display = lv_display_create(240, 320);
  lv_display_set_color_format(display, LV_COLOR_FORMAT_RGB565);
  static uint16_t buffer[240 * 4];
  lv_display_set_buffers(display, buffer, nullptr, sizeof(buffer),
                         LV_DISPLAY_RENDER_MODE_PARTIAL);
  lv_display_set_flush_cb(display, flush);
  auto *root = lv_screen_active();
  lv_obj_set_style_bg_color(root, lv_color_hex(0x395d73), 0);
  FILE *output = fopen(argv[2], "wb");
  assert(output);
  size_t before;
  {
    CompanionScene scene(root, nullptr);
    before = source_allocations;
#if CONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT
    assert(before == 0);
#else
    assert(before == 1);
#endif
    for (auto phase : {CompanionPhase::Idle, CompanionPhase::Thinking,
                       CompanionPhase::Speaking, CompanionPhase::Error}) {
      scene.Set(phase, false);
      lv_obj_invalidate(root);
      lv_refr_now(display);
      assert(fwrite(screen.data(), 2, screen.size(), output) == screen.size());
    }
#if CONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT
    {
      CompanionScene second(root, nullptr);
      assert(source_allocations == 1);
    }
#endif
    scene.Visible(false);
    lv_obj_invalidate(root);
    lv_refr_now(display);
    scene.Visible(true);
    lv_obj_invalidate(root);
    lv_refr_now(display);
  }
#if CONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT
  auto tasks = bounded_whale::Statistics().tasks;
  lv_obj_invalidate(root);
  lv_refr_now(display);
  assert(bounded_whale::Statistics().tasks == tasks);
  {
    CompanionScene rebound(root, nullptr);
    assert(source_allocations == 1);
    lv_refr_now(display);
  }
#endif
  assert(source_frees == source_allocations);
  const auto cycle_allocations_before = source_allocations;
  constexpr unsigned lifecycle_cycles = 1000;
  const auto children_before = lv_obj_get_child_count(root);
  for (unsigned i = 0; i < lifecycle_cycles; ++i) {
    {
      CompanionScene cycle(root, nullptr);
      cycle.Visible(false);
      cycle.Set(CompanionPhase::Thinking, false);
      cycle.Visible(true);
      cycle.Set(CompanionPhase::Idle, false);
      cycle.Visible(false);
    }
    assert(source_frees == source_allocations);
    assert(lv_obj_get_child_count(root) == children_before);
  }
  const auto lifecycle_source_allocations =
      source_allocations - cycle_allocations_before;
#if CONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT
  assert(lifecycle_source_allocations == 0);
#else
  assert(lifecycle_source_allocations == lifecycle_cycles);
#endif
  // A newly constructed hidden scene must not claim the shared menu heading,
  // including a listening phase and absent assets. Hiding after Tick is too
  // late.
  const auto saved_flash = flash;
  for (bool missing : {false, true}) {
    if (missing)
      flash.clear();
    for (bool menu : {false, true}) {
      auto *heading = lv_label_create(root);
      lv_label_set_text(heading, "Settings");
      {
        LocalDisplayInitProbe probe;
        probe.emoji_box_ = root;
        probe.status_label_ = heading;
        probe.menu_ = menu;
        probe.power_save_ = !menu;
        probe.InitializeCompanion();
        assert(probe.scene_);
        assert(std::strcmp(lv_label_get_text(heading), "Settings") == 0);
      }
      lv_obj_delete(heading);
      assert(source_frees == source_allocations);
    }
  }
  flash = saved_flash;
  fclose(output);
  lv_display_delete(display);
  lv_deinit();
#if CONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT
  assert(bounded_whale::Source() == nullptr);
#endif
  printf("{\"primary_source_allocations\":%zu,\"total_source_allocations\":%zu,"
         "\"lifecycle_cycles\":%u,\"lifecycle_source_allocations\":%zu}\n",
         before, source_allocations, lifecycle_cycles,
         lifecycle_source_allocations);
}
