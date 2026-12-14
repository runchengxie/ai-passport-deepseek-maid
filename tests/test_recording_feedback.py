import pytest

from test_standalone_terminal import ROOT, compile_run, method


@pytest.mark.parametrize('paging', [0, 1])
def test_recording_guidance_only_on_recording_entry_and_uses_current_locale(tmp_path, paging):
    source = (ROOT / 'firmware/main/local_terminal/local_display.h').read_text()
    body = method(source, '    void SetStatus(').replace(
        'void SetStatus(const char* status) override', 'void LocalDisplay::SetStatus(const char* status)', 1)
    chat = method(source, '    void SetChatMessage(').replace(
        'void SetChatMessage(const char* role, const char* content) override',
        'void LocalDisplay::SetChatMessage(const char* role, const char* content)', 1)
    compile_run(tmp_path, f'#define CONFIG_LOCAL_PAGED_SPEECH_EXPERIMENT {paging}\n' + r'''
#include "local_terminal/catalog.h"
#include "local_terminal/reply_review.h"
#include "local_terminal/companion_state.h"
#include <cassert>
#include <cstring>
#include <string>
namespace Lang {namespace Strings {
constexpr auto STANDBY="standby",CONNECTING="connecting",LISTENING="listening";
constexpr auto ERROR="error",SPEAKING="speaking";
}}
bool locale=false;
struct Settings {Settings(const char*){}bool GetBool(const char*,bool){return locale;}};
struct DisplayLockGuard {DisplayLockGuard(void*){}};
struct Scene {void Set(CompanionPhase,bool){}};
struct SpiLcdDisplay {std::string hint,status;int updates=0;
 void SetStatus(const char*s){status=s;}void SetChatMessage(const char*,const char*s){hint=s;++updates;}};
class LocalDisplay:public SpiLcdDisplay {public:
 bool paging_=false;void* chat_message_label_=nullptr;void ShowSpeechPage(){paging_=true;}
 ReplyReview reply_;
 std::string last_status_;bool menu_=false,zh_=false,has_reply_=false,transient_hint_=false;
 CompanionPhase phase_=CompanionPhase::Idle;Scene*scene_=nullptr;
 void SetStatus(const char*);void SetChatMessage(const char*,const char*);void PlaceSubtitle(){};
};
''' + body + chat + r'''
int main(){LocalDisplay d;
 d.SetStatus(Lang::Strings::CONNECTING);assert(d.updates==0);
 d.SetStatus(Lang::Strings::LISTENING);
 assert(d.updates==1&&d.hint==LocalText(LocalKey::HintRecord,false));
 d.SetStatus(Lang::Strings::LISTENING);assert(d.updates==1);
 d.SetStatus(LocalText(LocalKey::Thinking,false));assert(d.updates==2&&d.hint==LocalText(LocalKey::HintCancel,false));
 locale=true;d.SetStatus(Lang::Strings::LISTENING);
 assert(d.updates==3&&d.hint==LocalText(LocalKey::HintRecord,true));
 d.SetStatus(LocalText(LocalKey::Thinking,true));
 d.SetStatus(LocalText(LocalKey::Cancelling,true));
 d.SetStatus(Lang::Strings::STANDBY);assert(d.hint.empty());
 d.SetStatus(Lang::Strings::LISTENING);
 d.SetStatus(Lang::Strings::STANDBY);assert(d.hint.empty()); // direct abort/disconnect
 d.SetStatus(Lang::Strings::LISTENING);
 d.SetStatus(Lang::Strings::ERROR);assert(d.hint.empty());
 d.SetStatus(LocalText(LocalKey::Thinking,true));
 d.SetChatMessage("assistant","A real reply");
 d.SetStatus(Lang::Strings::SPEAKING);
 d.paging_=true;d.SetStatus(Lang::Strings::STANDBY);assert(d.paging_);
 d.SetStatus(Lang::Strings::SPEAKING);d.paging_=true;
 d.SetStatus(LocalText(LocalKey::Cancelling,true));assert(!CONFIG_LOCAL_PAGED_SPEECH_EXPERIMENT||!d.paging_);
 d.SetStatus(Lang::Strings::STANDBY);assert(d.hint=="A real reply");
 assert(!d.reply_.Text().empty());
 auto updates=d.updates;d.menu_=true;
 d.SetStatus(Lang::Strings::LISTENING);assert(d.updates==updates);
 assert(d.reply_.Text().empty());
}
''')


def test_catalog_distinguishes_transport_and_reply_and_actionable_errors(tmp_path):
    compile_run(tmp_path, r'''
#include "local_terminal/catalog.h"
#include <cassert>
#include <cstring>
int main(){
 assert(std::strstr(LocalText(LocalKey::Connecting,false),"backend"));
 assert(std::strstr(LocalText(LocalKey::ThinkingShort,false),"reply"));
 assert(std::strstr(LocalText(LocalKey::Connecting,true),"后端"));
 assert(std::strstr(LocalText(LocalKey::ThinkingShort,true),"回复"));
 assert(std::strstr(LocalText(LocalKey::HintRecord,false),"Speak"));
 assert(std::strstr(LocalText(LocalKey::CaptureInvalid,false),"Record again"));
 assert(std::strstr(LocalText(LocalKey::NoSpeech,false),"closer"));
 assert(std::strstr(LocalText(LocalKey::CaptureTimeout,false),"shorter"));
}
''')
