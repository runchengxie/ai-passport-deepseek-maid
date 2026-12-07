from test_standalone_terminal import compile_run,method,ROOT


def test_every_setting_is_reachable_on_static_pages(tmp_path):
    source=(ROOT/'firmware/main/local_terminal/local_display.h').read_text()
    render=method(source,'    void Render()').replace('void Render()', 'void LocalDisplay::Render()',1)
    compile_run(tmp_path,r'''
#define CONFIG_USE_ESP_WAKE_WORD 1
#define CONFIG_LOCAL_STANDALONE 1
#include "local_terminal/catalog.h"
#include "local_terminal/power_policy.h"
#include "local_terminal/voices.h"
#include <string>
#include <algorithm>
#include <cassert>
struct Settings {Settings(const char*){}std::string GetString(const char*,const char*d){return d;}
 bool GetBool(const char*,bool d){return d;}int GetInt(const char*,int d){return d;}};
struct SpiLcdDisplay {std::string text;void SetStatus(const char*){}
 void SetChatMessage(const char*,const char*s){text=s;}};
struct DisplayLockGuard {DisplayLockGuard(void*){}};
class LocalDisplay:public SpiLcdDisplay {public:
 bool zh_=false;int selection_=0;void* scene_=nullptr;
 static constexpr int kMenuItems=9,kAutoStopSelection=4,kScreenSelection=5;
 void PlaceSubtitle(){}void Render();
};
''' + render+r'''
int main(){LocalDisplay d;
 for(bool zh:{false,true})for(int i=0;i<9;++i){d.zh_=zh;d.selection_=i;d.Render();
 assert(std::count(d.text.begin(),d.text.end(),'\n')<=4);
 assert(std::count(d.text.begin(),d.text.end(),'>')==1);
 if(i==8)assert(d.text.find(LocalText(LocalKey::Back,zh))!=std::string::npos);
 if(i==0)assert(d.text.find(LocalText(LocalKey::Language,zh))!=std::string::npos);
 }
}
''')


def test_menu_disables_automatic_scroll_but_dialog_retains_it(tmp_path):
    source=(ROOT/'firmware/main/local_terminal/local_display.h').read_text()
    place=method(source,'    void PlaceSubtitle()').replace('void PlaceSubtitle()', 'void LocalDisplay::PlaceSubtitle()',1)
    compile_run(tmp_path,r'''
#include "local_terminal/companion_layout.h"
#include <cassert>
constexpr int LV_LABEL_LONG_SCROLL_CIRCULAR=1,LV_LABEL_LONG_CLIP=2;
constexpr int LV_ALIGN_BOTTOM_MID=3,LV_ALIGN_TOP_LEFT=4,LV_TEXT_ALIGN_LEFT=5;
int mode=0;
void lv_obj_set_size(...){}void lv_obj_align(...){}void lv_obj_set_style_pad_all(...){}
void lv_obj_set_style_radius(...){}void lv_obj_set_style_bg_color(...){}
void lv_obj_set_style_border_width(...){}void lv_obj_set_style_border_color(...){}
void lv_obj_set_style_text_align(...){}void lv_obj_set_style_text_color(...){}
int lv_color_hex(int n){return n;}
void lv_label_set_long_mode(void*,int m){mode=m;}
class LocalDisplay {public:
 void* bottom_bar_=(void*)1;void* chat_message_label_=(void*)2;bool menu_=true,power_save_=false;
 void PlaceSubtitle();
};
''' + place+r'''
int main(){LocalDisplay d;d.PlaceSubtitle();assert(mode==LV_LABEL_LONG_CLIP);
 d.menu_=false;d.PlaceSubtitle();assert(mode==LV_LABEL_LONG_SCROLL_CIRCULAR);}
''')
