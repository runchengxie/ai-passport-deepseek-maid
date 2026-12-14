from test_standalone_terminal import compile_run


def test_utf8_review_is_bounded_paged_and_reversible(tmp_path):
    compile_run(tmp_path, r'''
#include "local_terminal/reply_review.h"
#include <cassert>
#include <string>
int main(){
 ReplyReview r;
 std::string input="第一行\nSecondLineWithNoSpaces鲸鱼再见";
 r.Set(input);assert(!r.Truncated());
 auto fits=[](std::string_view s){return s.size()<=12;};
 std::string joined;
 do {auto page=r.Page(fits);assert(!page.empty());joined+=page;}while(r.Next(fits));
 assert(joined==input);assert(r.Previous(fits));
 assert(r.Page(fits).size()<=12);
 r.Set(std::string(1023,'x')+"鲸鱼");
 assert(r.Text().size()==1023 && r.Truncated());
 r.Set(std::string("bad")+char(0xff)+"text");assert(r.Text()=="bad?text");
 r.Set("");assert(!r.Next(fits)&&!r.Previous(fits)&&r.Page(fits).empty());
}
''')


def test_production_review_layout_with_actual_lvgl(tmp_path):
    import os
    from pathlib import Path
    import subprocess
    import pytest
    from test_standalone_terminal import ROOT, method
    vendor = os.environ.get('LVGL_TEST_ROOT')
    library = os.environ.get('LVGL_TEST_LIBRARY_DIR')
    if not vendor or not library:
        pytest.skip('actual LVGL artifact required')
    text = (ROOT/'firmware/main/local_terminal/local_display.h').read_text()
    signatures = [
        ('    void ShowSpeechPage()', 'void LocalDisplay::ShowSpeechPage()'),
        ('    void UpdateStatusBar(bool update_all = false) override', 'void LocalDisplay::UpdateStatusBar(bool update_all)'),
        ('    bool ReviewFits(std::string_view text, int height = 0) const', 'bool LocalDisplay::ReviewFits(std::string_view text, int height) const'),
        ('    void RenderReview()', 'void LocalDisplay::RenderReview()'),
        ('    void PlaceSubtitle()', 'void LocalDisplay::PlaceSubtitle()'),
        ('    void OpenReview()', 'void LocalDisplay::OpenReview()'),
        ('    void EndReview()', 'void LocalDisplay::EndReview()'),
        ('    void MoveMenu(int d)', 'void LocalDisplay::MoveMenu(int d)'),
        ('    void SetChatMessage(const char* role, const char* content) override', 'void LocalDisplay::SetChatMessage(const char* role, const char* content)'),
    ]
    methods = '\n'.join(method(text,a).replace(a,b,1) for a,b in signatures)
    source = tmp_path/'review.cc'
    source.write_text(r'''
#define CONFIG_LOCAL_PAGED_SPEECH_EXPERIMENT 1
#include "lvgl.h"
#include "companion_state.h"
extern "C" const lv_font_t font_noto_sans_basic_20_4;
#include "reply_review.h"
#include "catalog.h"
#include "companion_layout.h"
#include <algorithm>
#include <cassert>
#include <cstring>
struct DisplayLockGuard {explicit DisplayLockGuard(void*){}};
struct SpiLcdDisplay {
 lv_obj_t* chat_message_label_=nullptr;
 void SetStatus(const char*){}
 void UpdateStatusBar(bool){}
 void SetChatMessage(const char*,const char* text){lv_label_set_text(chat_message_label_,text);}
};
class LocalDisplay:public SpiLcdDisplay {public:
 bool paging_=false;
 uint32_t page_started_=0;
 CompanionPhase phase_=CompanionPhase::Speaking;
 void UpdateStatusBar(bool=false);void ShowSpeechPage();
 bool menu_=true,power_save_=false,reviewing_=false,zh_=false,has_reply_=false,transient_hint_=false;
 int selection_=0,renders=0;static constexpr int kMenuItems=9;
 ReplyReview reply_;void* scene_=nullptr;lv_obj_t* bottom_bar_=nullptr;
 bool ReviewFits(std::string_view, int = 0) const;void RenderReview();void PlaceSubtitle();
 void OpenReview();void EndReview();void MoveMenu(int);void SetChatMessage(const char*,const char*);
 void Render(){++renders;}
};
''' + methods + r'''
int main(){
 lv_init();auto* display=lv_display_create(240,320);
 {LocalDisplay d;d.bottom_bar_=lv_obj_create(lv_screen_active());
 d.chat_message_label_=lv_label_create(d.bottom_bar_);
 lv_obj_set_style_text_font(d.chat_message_label_,&font_noto_sans_basic_20_4,0);d.PlaceSubtitle();
 // A late reply in settings is captured without replacing settings text.
 lv_label_set_text(d.chat_message_label_,"settings");
 std::string input="First line\n"+std::string(600,'W');
 d.SetChatMessage("assistant",input.c_str());
 assert(std::strcmp(lv_label_get_text(d.chat_message_label_),"settings")==0);
 assert(d.reply_.Text()==input);
 d.menu_=false;d.scene_=&d;d.SetChatMessage("assistant",input.c_str());
 assert(d.paging_ && lv_anim_count_running()==0);
 std::string pages=lv_label_get_text(d.chat_message_label_);
 d.power_save_=true;lv_tick_inc(3100);d.UpdateStatusBar();
 assert(pages==lv_label_get_text(d.chat_message_label_));
 d.power_save_=false;d.phase_=CompanionPhase::Idle;
 for(int i=0;i<100 && d.paging_;++i){
  lv_tick_inc(2000);d.UpdateStatusBar();
  std::string part=lv_label_get_text(d.chat_message_label_);
  assert(d.ReviewFits(part,54));pages+=part;
 }
 auto flattened=input;std::replace(flattened.begin(),flattened.end(),'\n',' ');
 assert(!d.paging_ && pages==flattened && d.reply_.Text()==input);
 d.SetChatMessage("assistant",input.c_str());assert(d.paging_);
 d.SetChatMessage("system","cancel");assert(!d.paging_);
 d.menu_=true;d.OpenReview();assert(d.reviewing_&&d.menu_);
 std::string first=lv_label_get_text(d.chat_message_label_);
 for(int i=0;i<100;++i){
  auto* label=d.chat_message_label_;lv_point_t size;
  lv_text_get_size(&size,lv_label_get_text(label),lv_obj_get_style_text_font(label,LV_PART_MAIN),
   lv_obj_get_style_text_letter_space(label,LV_PART_MAIN),lv_obj_get_style_text_line_space(label,LV_PART_MAIN),206,LV_TEXT_FLAG_NONE);
  assert(size.y<=148);assert(lv_anim_count_running()==0);d.MoveMenu(1);
 }
 for(int i=0;i<100;++i)d.MoveMenu(-1);
 assert(first==lv_label_get_text(d.chat_message_label_));
 d.reply_.Set(std::string(2000,'x'));d.OpenReview();
 assert(std::strstr(lv_label_get_text(d.chat_message_label_),"truncated"));
 for(bool zh:{false,true}){
  d.zh_=zh;d.OpenReview();auto* label=d.chat_message_label_;lv_point_t size;
  lv_text_get_size(&size,lv_label_get_text(label),lv_obj_get_style_text_font(label,LV_PART_MAIN),
   lv_obj_get_style_text_letter_space(label,LV_PART_MAIN),lv_obj_get_style_text_line_space(label,LV_PART_MAIN),206,LV_TEXT_FLAG_NONE);
  assert(size.y<=148);
 }
 d.zh_=false;
 d.EndReview();assert(!d.reviewing_&&d.menu_&&d.renders==1);
 d.SetChatMessage("user","new question");assert(d.reply_.Text().empty());
 d.OpenReview();assert(std::strstr(lv_label_get_text(d.chat_message_label_),"No reply"));
 }
 lv_display_delete(display);lv_deinit();
}
''')
    font = Path(vendor).parent/'78__xiaozhi-fonts/src/font_noto_sans_basic_20_4.c'
    assert font.is_file(), 'production font artifact is required for this probe'
    font_object = tmp_path/'font20.o'
    subprocess.run(['gcc','-std=c11','-O2',f'-DLV_CONF_PATH="{Path(library).resolve()/"lv_conf.h"}"',
                    '-I',vendor,'-c',str(font),'-o',str(font_object)],check=True)
    binary=tmp_path/'review'
    subprocess.run(['g++','-std=c++17','-O2','-Wall','-Wextra','-Werror',
                    f'-DLV_CONF_PATH="{Path(library).resolve()/"lv_conf.h"}"',
                    '-I',vendor,'-I',str(ROOT/'firmware/main/local_terminal'),str(source),
                    str(font_object),str(Path(library)/'liblvgl.a'),'-lm','-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True,timeout=20)
