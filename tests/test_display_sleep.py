"""Actual LVGL regression for display-owned subtitle animation during sleep."""
import os
from pathlib import Path
import subprocess
import pytest
from test_standalone_terminal import method, ROOT


def test_sleep_stops_subtitle_redraw_and_wake_preserves_content(tmp_path):
    vendor = os.environ.get('LVGL_TEST_ROOT')
    library = os.environ.get('LVGL_TEST_LIBRARY_DIR')
    if not vendor or not library:
        pytest.skip('set LVGL_TEST_ROOT and LVGL_TEST_LIBRARY_DIR for actual LVGL sleep regression')
    vendor, library = Path(vendor), Path(library)
    original = (ROOT/'firmware/main/local_terminal/local_display.h').read_text()
    methods = '\n'.join(method(original, signature).replace(signature, replacement, 1)
        for signature, replacement in [
            ('    void PlaceSubtitle()', 'void LocalDisplay::PlaceSubtitle()'),
            ('    void SetPowerSaveMode(bool enabled) override', 'void LocalDisplay::SetPowerSaveMode(bool enabled)'),
            ('    void SetChatMessage(const char* role, const char* content) override', 'void LocalDisplay::SetChatMessage(const char* role, const char* content)'),
        ])
    source = tmp_path/'sleep.cc'
    source.write_text(r'''
#include "lvgl.h"
#include "companion_layout.h"
#include "reply_review.h"
#include <cassert>
#include <cstring>
#include <cstdio>
static unsigned flushes=0;
static void flush(lv_display_t* d,const lv_area_t*,uint8_t*) {++flushes;lv_display_flush_ready(d);}
struct Scene {bool visible=true;void Visible(bool v){visible=v;}};
struct DisplayLockGuard {explicit DisplayLockGuard(void*){}}; // OS_NONE, sole test thread
struct SpiLcdDisplay {
 lv_obj_t* chat_message_label_=nullptr;
 void SetChatMessage(const char*,const char* content){lv_label_set_text(chat_message_label_,content);}
};
class LocalDisplay:public SpiLcdDisplay {public:
 ReplyReview reply_;
 bool menu_=false,power_save_=false,transient_hint_=false,has_reply_=false;
 lv_obj_t* bottom_bar_=nullptr;Scene* scene_=nullptr;
 void PlaceSubtitle();void SetPowerSaveMode(bool);void SetChatMessage(const char*,const char*);
};
''' + methods + r'''
static void advance(unsigned ms) {for(unsigned i=0;i<ms;i+=20){lv_tick_inc(20);lv_timer_handler();}}
int main(){
 lv_init();auto* display=lv_display_create(240,320);
 static uint8_t buffer[240*10*2];lv_display_set_color_format(display,LV_COLOR_FORMAT_RGB565);
 lv_display_set_buffers(display,buffer,nullptr,sizeof(buffer),LV_DISPLAY_RENDER_MODE_PARTIAL);
 lv_display_set_flush_cb(display,flush);
 LocalDisplay d;Scene scene;d.scene_=&scene;
 d.bottom_bar_=lv_obj_create(lv_screen_active());
 d.chat_message_label_=lv_label_create(d.bottom_bar_);
 const char* text="A deliberately long spoken answer with enough characters to scroll across this small screen and keep repeating while the device is idle.";
 d.SetChatMessage("assistant",text);advance(2400);
 assert(lv_anim_count_running()>0);unsigned awake=flushes;advance(1200);assert(flushes>awake);
 d.SetPowerSaveMode(true);advance(100);
 assert(!scene.visible);assert(lv_anim_count_running()==0);
 unsigned asleep=flushes;advance(1800);assert(flushes==asleep);
 assert(std::strcmp(lv_label_get_text(d.chat_message_label_),text)==0);
 const char* late="Another long answer arriving while asleep must keep its full content without restarting hidden scrolling animations or repeated display redraws.";
 d.SetChatMessage("assistant",late);advance(100);asleep=flushes;
 advance(1800);assert(flushes==asleep);assert(lv_anim_count_running()==0);
 d.SetPowerSaveMode(false);advance(2400);assert(scene.visible);
 assert(std::strcmp(lv_label_get_text(d.chat_message_label_),late)==0);
 assert(lv_anim_count_running()>0);unsigned restored=flushes;advance(1200);assert(flushes>restored);
 d.menu_=true;d.PlaceSubtitle();d.SetPowerSaveMode(true);d.SetPowerSaveMode(false);advance(100);
 assert(!scene.visible);assert(lv_anim_count_running()==0);
 lv_display_delete(display);lv_deinit();
 std::puts("awake scrolling, sleeping/late-update quiescence, wake content and static menu verified");
}
''')
    binary = tmp_path/'sleep'
    subprocess.run(['g++','-std=c++17','-O2','-Wall','-Wextra','-Werror',
        f'-DLV_CONF_PATH="{library.resolve()/"lv_conf.h"}"',
        '-I',str(vendor),'-I',str(ROOT/'firmware/main/local_terminal'),
        str(source),str(library/'liblvgl.a'),'-lm','-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True,timeout=15)


def test_late_initialization_and_menu_close_cannot_show_sleeping_scene(tmp_path):
    vendor = os.environ.get('LVGL_TEST_ROOT')
    library = os.environ.get('LVGL_TEST_LIBRARY_DIR')
    if not vendor or not library:
        pytest.skip('set LVGL_TEST_ROOT and LVGL_TEST_LIBRARY_DIR for actual LVGL lifecycle regression')
    vendor, library = Path(vendor), Path(library)
    original = (ROOT/'firmware/main/local_terminal/local_display.h').read_text()
    signatures = [
        ('    void PlaceSubtitle()', 'void LocalDisplay::PlaceSubtitle()'),
        ('    void SetPowerSaveMode(bool enabled) override', 'void LocalDisplay::SetPowerSaveMode(bool enabled)'),
        ('    void InitializeCompanion()', 'void LocalDisplay::InitializeCompanion()'),
        ('    void OpenMenu()', 'void LocalDisplay::OpenMenu()'),
        ('    void CloseMenu()', 'void LocalDisplay::CloseMenu()'),
    ]
    methods = '\n'.join(method(original,a).replace(a,b,1) for a,b in signatures)
    source=tmp_path/'lifecycle.cc'
    source.write_text(r'''
#include "lvgl.h"
#include "companion_layout.h"
#include "reply_review.h"
#include <memory>
#include <string>
#include <cassert>
#include <cstdio>
#define ESP_LOGI(...) ((void)0)
struct DisplayLockGuard {explicit DisplayLockGuard(void*){}};
struct Settings {explicit Settings(const char*){}bool GetBool(const char*,bool d){return d;}};
// InitializeCompanion/OpenMenu/CloseMenu/sleep/subtitle methods are production code.
// Scene, layout/status/render, settings, base clearing and locks are adapters.
// Actual CompanionScene allocation/lifecycle has its separate integration probe.
struct CompanionScene {
 lv_obj_t* root;CompanionScene(lv_obj_t* parent,lv_obj_t*,bool visible=true):root(lv_obj_create(parent)){Visible(visible);}
 ~CompanionScene(){lv_obj_delete(root);}
 void Set(int,bool){}
 void Visible(bool v){if(v)lv_obj_remove_flag(root,LV_OBJ_FLAG_HIDDEN);else lv_obj_add_flag(root,LV_OBJ_FLAG_HIDDEN);}
};
struct SpiLcdDisplay {
 lv_obj_t* chat_message_label_=nullptr;
 void ClearChatMessages(){lv_label_set_text(chat_message_label_,"");}
};
class LocalDisplay:public SpiLcdDisplay {public:
 bool menu_=false,power_save_=false,has_reply_=false,transient_hint_=false,zh_=false,setup=true,reviewing_=false;
 int selection_=0,phase_=0;
 std::string last_status_="idle";
 std::unique_ptr<int> gif_controller_;
 std::unique_ptr<CompanionScene> scene_;
 lv_obj_t *bottom_bar_=nullptr,*emoji_box_=nullptr,*status_label_=nullptr,*emoji_label_=nullptr,*emoji_image_=nullptr;
 bool IsSetupUICalled(){return setup;}
 void ApplyLayout(){PlaceSubtitle();}void SetStatus(const char*){PlaceSubtitle();}
 void Render(){PlaceSubtitle();}
 void PlaceSubtitle();void SetPowerSaveMode(bool);void InitializeCompanion();void OpenMenu();void CloseMenu();
};
''' + methods + r'''
int main(){
 lv_init();auto* display=lv_display_create(240,320);
 {LocalDisplay d;
  d.SetPowerSaveMode(true); // Sleep can precede driver/UI initialization.
  d.setup=false;d.InitializeCompanion();assert(!d.scene_);
  d.setup=true;d.InitializeCompanion();assert(!d.scene_); // No scene parent yet.
  d.bottom_bar_=lv_obj_create(lv_screen_active());d.chat_message_label_=lv_label_create(d.bottom_bar_);
  d.emoji_box_=lv_obj_create(lv_screen_active());d.status_label_=lv_label_create(lv_screen_active());
  d.InitializeCompanion();assert(d.scene_);
  assert(lv_obj_has_flag(d.scene_->root,LV_OBJ_FLAG_HIDDEN));
  auto* first=d.scene_.get();d.InitializeCompanion();assert(d.scene_.get()==first);
  d.SetPowerSaveMode(false);assert(!lv_obj_has_flag(d.scene_->root,LV_OBJ_FLAG_HIDDEN));
  d.OpenMenu();assert(lv_obj_has_flag(d.scene_->root,LV_OBJ_FLAG_HIDDEN));
  d.SetPowerSaveMode(true);d.CloseMenu(); // Closing a sleeping menu must not resume the whale.
  assert(lv_obj_has_flag(d.scene_->root,LV_OBJ_FLAG_HIDDEN));
  d.SetPowerSaveMode(false);assert(!lv_obj_has_flag(d.scene_->root,LV_OBJ_FLAG_HIDDEN));
  for(int i=0;i<1000;++i){
   d.OpenMenu();d.SetPowerSaveMode(true);d.CloseMenu();
   assert(lv_obj_has_flag(d.scene_->root,LV_OBJ_FLAG_HIDDEN));
   d.SetPowerSaveMode(false);assert(!lv_obj_has_flag(d.scene_->root,LV_OBJ_FLAG_HIDDEN));
   d.SetPowerSaveMode(true);d.scene_.reset();
   assert(lv_obj_get_child_count(d.emoji_box_)==0);
   d.InitializeCompanion();assert(lv_obj_has_flag(d.scene_->root,LV_OBJ_FLAG_HIDDEN));
   assert(lv_obj_get_child_count(d.emoji_box_)==1);
  }
 }
 lv_display_delete(display);lv_deinit();
 std::puts("late initialization, actual menu methods and 1000 visibility/recreation cycles verified");
}
''')
    binary=tmp_path/'lifecycle'
    subprocess.run(['g++','-std=c++17','-O2','-Wall','-Wextra','-Werror',
        f'-DLV_CONF_PATH="{library.resolve()/"lv_conf.h"}"','-I',str(vendor),
        '-I',str(ROOT/'firmware/main/local_terminal'),str(source),str(library/'liblvgl.a'),
        '-lm','-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True,timeout=15)


def test_idle_subtitle_experiment_stops_scroll_but_preserves_reply(tmp_path):
    vendor = os.environ.get('LVGL_TEST_ROOT')
    library = os.environ.get('LVGL_TEST_LIBRARY_DIR')
    if not vendor or not library:
        pytest.skip('set LVGL_TEST_ROOT and LVGL_TEST_LIBRARY_DIR')
    vendor, library = Path(vendor), Path(library)
    original = (ROOT/'firmware/main/local_terminal/local_display.h').read_text()
    body = method(original, '    void PlaceSubtitle()')
    source = tmp_path/'idle.cc'
    source.write_text(r'''
#define CONFIG_LOCAL_IDLE_SUBTITLE_CLIP_EXPERIMENT 1
#include "lvgl.h"
#include "companion_layout.h"
#include "companion_state.h"
#include <cassert>
#include <cstring>
static unsigned flushes=0;
static void flush(lv_display_t* d,const lv_area_t*,uint8_t*){++flushes;lv_display_flush_ready(d);}
class LocalDisplay {public:
 bool menu_=false,power_save_=false;
 CompanionPhase phase_=CompanionPhase::Speaking;
 lv_obj_t *bottom_bar_=nullptr,*chat_message_label_=nullptr;
''' + body + r'''
};
static void advance(unsigned ms){for(unsigned n=0;n<ms;n+=20){lv_tick_inc(20);lv_timer_handler();}}
int main(){
 lv_init();auto* display=lv_display_create(240,320);static uint16_t buffer[240*4];
 lv_display_set_color_format(display,LV_COLOR_FORMAT_RGB565);
 lv_display_set_buffers(display,buffer,nullptr,sizeof(buffer),LV_DISPLAY_RENDER_MODE_PARTIAL);
 lv_display_set_flush_cb(display,flush);
 LocalDisplay d;d.bottom_bar_=lv_obj_create(lv_screen_active());
 d.chat_message_label_=lv_label_create(d.bottom_bar_);
 const char* text="Long reply that must remain fully available after playback ends, even though automatic scrolling stops while idle. Existing manual review remains responsible for reading the rest of this reply.";
 lv_label_set_text(d.chat_message_label_,text);d.PlaceSubtitle();advance(2400);
 assert(lv_anim_count_running()>0);
 d.phase_=CompanionPhase::Idle;d.PlaceSubtitle();advance(100);
 assert(lv_anim_count_running()==0);auto idle_flushes=flushes;
 advance(1800);assert(flushes==idle_flushes);
 assert(std::strcmp(lv_label_get_text(d.chat_message_label_),text)==0);
 d.phase_=CompanionPhase::Speaking;d.PlaceSubtitle();advance(2400);
 assert(lv_anim_count_running()>0);
 for(int n=0;n<100;++n){
  d.phase_=CompanionPhase::Idle;d.PlaceSubtitle();assert(lv_anim_count_running()==0);
  d.phase_=CompanionPhase::Speaking;d.PlaceSubtitle();advance(100);
 }
 d.power_save_=true;d.PlaceSubtitle();assert(lv_anim_count_running()==0);
 d.power_save_=false;d.menu_=true;d.PlaceSubtitle();assert(lv_anim_count_running()==0);
 lv_display_delete(display);lv_deinit();
}
''')
    binary = tmp_path/'idle'
    subprocess.run(['g++','-std=c++17','-O2','-Wall','-Wextra','-Werror',
        f'-DLV_CONF_PATH="{library.resolve()/"lv_conf.h"}"','-I',str(vendor),
        '-I',str(ROOT/'firmware/main/local_terminal'),str(source),str(library/'liblvgl.a'),
        '-lm','-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True,timeout=15)
