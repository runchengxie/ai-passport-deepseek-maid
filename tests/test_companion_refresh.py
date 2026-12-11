import pytest
from test_standalone_terminal import ROOT, compile_run, method


def test_recording_label_updates_once_per_second_but_animation_stays_five_fps(tmp_path):
    tick = method((ROOT/'firmware/main/local_terminal/companion_scene.h').read_text(), 'void Tick()')
    compile_run(tmp_path, r'''
#include "local_terminal/companion_state.h"
#include "local_terminal/catalog.h"
#include "local_terminal/reply_review.h"
#include <cassert>
#include <cstdint>
unsigned now=0,labels=0,images=0;
bool hidden=false;
constexpr int LV_OBJ_FLAG_HIDDEN=1;
bool lv_obj_has_flag(void*,int){return hidden;}
uint32_t lv_tick_get(){return now;}
void lv_obj_invalidate(void*){++images;}
void lv_label_set_text_fmt(void*,const char*,const char*,unsigned,unsigned){++labels;}
void lv_label_set_text(void*,const char*){++labels;}
#define ESP_LOGW(...)
struct Frames{bool Load(unsigned,unsigned,uint16_t*,uint8_t*){return true;}};
class Scene {public:
 void *root_=nullptr,*status_=reinterpret_cast<void*>(1),*image_=nullptr;
 CompanionState state_;Frames frames_;unsigned frame_=0,last_seconds_=~0U;
 bool valid_=true,zh_=false;uint16_t *pixels_=nullptr;uint8_t* Alpha(){return nullptr;}
''' + tick + r'''
};
int main(){Scene s;s.state_.Set(CompanionPhase::Listening,0);
 for(unsigned n=0;n<5;++n){now=n*200;s.Tick();}
 assert(labels==1&&images==5);now=1000;s.Tick();assert(labels==2&&images==6);
 now=1200;s.Tick();assert(labels==2&&images==7);
 hidden=true;now=2000;s.Tick();assert(labels==2&&images==7);
 hidden=false;s.Tick();assert(labels==3&&images==8);
}
''')


@pytest.mark.parametrize("experiment", [0, 1])
def test_error_status_cannot_be_overwritten_by_stale_recording_clock(tmp_path, experiment):
    source=(ROOT/'firmware/main/local_terminal/local_display.h').read_text()
    status=method(source,'void SetStatus(const char* status) override').replace(' override','')
    compile_run(tmp_path, f"#define CONFIG_LOCAL_IDLE_SUBTITLE_CLIP_EXPERIMENT {experiment}\n" + r'''
#include "local_terminal/companion_state.h"
#include "local_terminal/catalog.h"
#include "local_terminal/reply_review.h"
#include <cassert>
#include <string>
#include <cstring>
#include <memory>
namespace Lang{namespace Strings{
constexpr const char *STANDBY="ready",*CONNECTING="connecting",*LISTENING="listening",*SPEAKING="speaking",*ERROR="error";
}}
struct Settings{Settings(const char*){}bool GetBool(const char*,bool d){return d;}};
std::string label;
struct SpiLcdDisplay{void SetStatus(const char*s){label=s;}
 void SetChatMessage(const char*,const char*){}};
struct Scene{void Set(CompanionPhase p,bool){
 if(p==CompanionPhase::Listening)label="Listening 00:00";
}};
struct DisplayLockGuard{template<class T>DisplayLockGuard(T*){}};
class LocalDisplay:public SpiLcdDisplay{public:
 unsigned subtitle_updates=0;
 void PlaceSubtitle(){++subtitle_updates;}
 ReplyReview reply_;
 std::string last_status_;bool menu_=false,zh_=false,transient_hint_=false;
 CompanionPhase phase_=CompanionPhase::Idle;
 std::unique_ptr<Scene>scene_=std::make_unique<Scene>();
''' + status + r'''
};
int main(){LocalDisplay d;d.SetStatus(Lang::Strings::LISTENING);
 assert(d.phase_==CompanionPhase::Listening);
 d.SetStatus(Lang::Strings::ERROR);
 assert(d.phase_==CompanionPhase::Error);
 assert(label!="Listening 00:00");
 d.SetStatus(Lang::Strings::STANDBY);assert(d.phase_==CompanionPhase::Idle);
 d.SetStatus(Lang::Strings::LISTENING);assert(d.phase_==CompanionPhase::Listening);
 d.SetStatus(LocalText(LocalKey::Thinking,false));assert(d.phase_==CompanionPhase::Thinking);
#if CONFIG_LOCAL_IDLE_SUBTITLE_CLIP_EXPERIMENT
 assert(d.subtitle_updates>0);
#else
 assert(d.subtitle_updates==0);
#endif
}
''')
