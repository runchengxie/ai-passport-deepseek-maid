from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def compile_run(tmp_path, code):
    source = tmp_path / 'terminal.cc'
    source.write_text(code)
    output = tmp_path / 'terminal'
    subprocess.run(['g++', '-std=c++23', '-Wall', '-Wextra', '-Werror', '-pthread',
                    '-I', str(ROOT/'firmware/main'), str(source), '-o', str(output)], check=True)
    subprocess.run([str(output)], check=True, timeout=10)


def test_turn_lifecycle_rejects_stale_connect_and_waits_for_playback(tmp_path):
    compile_run(tmp_path, r'''
#include "local_terminal/turn_controller.h"
#include <cassert>
int main(){
 TurnController t;
 assert(t.CanStart() && !t.CanUpload() && !t.CanPlay());
 auto first=t.Start(false);assert(t.phase()==TurnPhase::Connecting);
 assert(!t.Submit() && !t.BeginReply());
 t.Cancel();auto second=t.Start(false);assert(second!=first);
 assert(!t.Connected(first) && t.Connected(second));
 assert(t.CanUpload() && !t.BeginReply());
 assert(t.Submit() && t.CanUpload() && !t.CanStart());
 assert(!t.BeginReply() && t.Commit() && !t.CanUpload());
 assert(t.BeginReply() && t.CanPlay() && !t.BeginReply());
 assert(t.EndReply() && !t.CanPlay() && !t.CanStart());
 assert(t.Drained() && t.CanStart());
 for(int i=0;i<500;i++){
   auto token=t.Start(true);assert(token && t.CanUpload());
   assert(t.Submit());assert(t.Commit());assert(t.BeginReply());t.Cancel();
   assert(!t.EndReply() && !t.CanPlay() && t.CanStart());
   assert(!t.Connected(token));
 }
 auto empty=t.Start(true);assert(empty && t.Submit() && t.Commit());
 assert(t.EndReply() && t.Drained());
}
''')


def test_callback_queue_has_fixed_capacity_order_and_releases_ownership(tmp_path):
    compile_run(tmp_path, r'''
#include "local_terminal/bounded_queue.h"
#include <cassert>
#include <memory>
int main(){
 BoundedQueue<std::unique_ptr<int>,2> q;
 assert(!q.Pop());
 assert(q.Push(std::make_unique<int>(1)));assert(q.Push(std::make_unique<int>(2)));
 auto extra=std::make_unique<int>(3);assert(!q.Push(std::move(extra)) && extra);
 assert(**q.Pop()==1);assert(q.Push(std::move(extra)) && !extra);
 assert(**q.Pop()==2 && **q.Pop()==3 && !q.Pop());
}
''')


def method(text, signature):
    start = text.index(signature)
    brace = text.index('{', start)
    depth, end = 1, brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


def test_production_capture_reset_and_idle_track_codec_handoff(tmp_path):
    text = (ROOT/'firmware/main/audio/audio_service.cc').read_text()
    methods = '\n'.join(method(text, name) for name in (
        'void AudioService::ResetCapture()', 'bool AudioService::IsCaptureIdle()'))
    compile_run(tmp_path, r'''
#include <cassert>
#include <mutex>
#include <deque>
#include <cstdint>
class AudioService {public:
 std::mutex audio_queue_mutex_; uint64_t capture_generation_=0;
 bool encode_in_flight_=false;
 std::deque<int> audio_encode_queue_,audio_send_queue_;
 void ResetCapture();bool IsCaptureIdle();
};
''' + methods + r'''
int main(){AudioService a;assert(a.IsCaptureIdle());
 a.audio_encode_queue_.push_back(1);assert(!a.IsCaptureIdle());
 a.audio_encode_queue_.clear();a.encode_in_flight_=true;assert(!a.IsCaptureIdle());
 a.audio_send_queue_.push_back(1);a.ResetCapture();assert(a.capture_generation_==1);
 assert(a.audio_encode_queue_.empty() && a.audio_send_queue_.empty());
 assert(!a.IsCaptureIdle());a.encode_in_flight_=false;assert(a.IsCaptureIdle());}
''')


def test_production_reply_handlers_wait_for_actual_drain_and_reject_stale_connect(tmp_path):
    text = (ROOT/'firmware/main/local_terminal/runtime.cc').read_text()
    methods = '\n'.join(method(text, name) for name in (
        'void Application::HandleReplyStart()', 'void Application::HandleReplyEnd()',
        'void Application::PlaybackDrained()',
        'void Application::FinishConnection('))
    compile_run(tmp_path, r'''
#include "local_terminal/turn_controller.h"
#include "device_state.h"
#include <cassert>
#include <cstdint>
namespace Lang {namespace Strings {constexpr const char* SPEAKING="speaking",*STANDBY="ready",*SERVER_NOT_CONNECTED="offline";}}
enum class PowerSaveLevel{LOW_POWER};
struct Display {void SetStatus(const char*){}};
struct Board {static Board& GetInstance(){static Board b;return b;}Display d;
 Display* GetDisplay(){return &d;}void SetPowerSaveLevel(PowerSaveLevel){}};
struct Audio {bool idle=false;int resets=0;void ResetDecoder(){++resets;}bool IsPlaybackIdle(){return idle;}};
class Application {public:
 void TraceFault(const char*){}
 void Trace(const char*){}void NotifyInteraction(){}
 TurnController turn_;Audio audio_service_;uint64_t connection_=2;
 bool network_ready_=true,menu_active_=false;int started=0,failed=0;
 DeviceState state=kDeviceStateIdle;
 void SetDeviceState(DeviceState s){state=s;}
 void Fail(const char*){++failed;turn_.Cancel();}
 void StartAudio(){++started;}
 void HandleReplyStart();void HandleReplyEnd();void PlaybackDrained();
 void FinishConnection(uint64_t,uint64_t,bool);
};
''' + methods + r'''
int main(){Application a;auto old=a.turn_.Start(false);a.turn_.Cancel();auto now=a.turn_.Start(false);
 a.FinishConnection(1,now,true);assert(a.started==0);
 a.FinishConnection(2,old,true);assert(a.started==0);
 a.FinishConnection(2,now,true);assert(a.started==1);
 assert(a.turn_.Submit() && a.turn_.Commit());a.HandleReplyStart();assert(a.turn_.CanPlay());
 a.HandleReplyStart();assert(a.audio_service_.resets==1);
 a.HandleReplyEnd();assert(!a.turn_.CanStart() && a.state==kDeviceStateSpeaking);
 a.audio_service_.idle=true;a.PlaybackDrained();assert(a.turn_.CanStart() && a.state==kDeviceStateIdle);
 a.turn_.Start(false);a.FinishConnection(2,old,false);assert(a.failed==1 && a.turn_.CanStart());}
''')


def test_production_callback_budget_rejects_byte_overflow(tmp_path):
    text = (ROOT/'firmware/main/local_terminal/runtime.cc').read_text()
    implementation = method(text, 'void Application::ScheduleSized(')
    compile_run(tmp_path, r'''
#include "local_terminal/bounded_queue.h"
#include <functional>
#include <mutex>
#include <cassert>
constexpr int kWork=1,kOverflow=2;
inline void xEventGroupSetBits(int& events,int bits){events|=bits;}
class Application {public:
 void TraceFault(const char*){}
 struct WorkItem {std::function<void()> callback;size_t bytes;};
 std::mutex work_mutex_;BoundedQueue<WorkItem,16> work_;size_t work_bytes_=0;int events_=0;
 void ScheduleSized(size_t,std::function<void()>&&);
};
''' + implementation + r'''
int main(){Application a;a.ScheduleSized(16384,[]{});assert(a.work_bytes_==16384);
 a.ScheduleSized(1,[]{});assert(a.events_&kOverflow);
 assert(a.work_bytes_==16384 && a.work_.Pop() && !a.work_.Pop());
 Application b;b.ScheduleSized(16385,[]{});assert(b.work_bytes_==0&&!b.work_.Pop());}
''')


def test_production_transport_callbacks_preserve_tts_order_and_drop_old_connection(tmp_path):
    text = (ROOT/'firmware/main/local_terminal/runtime.cc').read_text()
    methods = '\n'.join(method(text, name) for name in (
        'void Application::ScheduleSized(', 'void Application::ConfigureProtocol(',
        'void Application::QueueJson(', 'void Application::HandleReplyStart()',
        'void Application::HandleReplyEnd()', 'void Application::PlaybackDrained()'))
    compile_run(tmp_path, r'''
#include "local_terminal/turn_controller.h"
#include "local_terminal/bounded_queue.h"
#include "device_state.h"
#include "local_terminal/request_error.h"
struct Settings {Settings(const char*){}bool GetBool(const char*,bool d){return d;}};
#include <cassert>
#include <algorithm>
#include <atomic>
#include <cstring>
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include <map>
#include <vector>
struct cJSON {const char* valuestring=nullptr;std::map<std::string,cJSON*> fields;double valuedouble=0;bool number=false,truth=false;};
inline bool cJSON_IsNumber(const cJSON*n){return n&&n->number;}
inline bool cJSON_IsTrue(const cJSON*n){return n&&n->truth;}
#include "local_terminal/turn_protocol.h"
inline cJSON* cJSON_GetObjectItem(const cJSON* n,const char*k){if(!n)return nullptr;auto i=n->fields.find(k);return i==n->fields.end()?nullptr:i->second;}
inline bool cJSON_IsString(const cJSON*n){return n&&n->valuestring;}
struct TextGlyph {std::vector<unsigned char> bitmap;};
namespace TextGlyphPayload {inline bool Parse(const cJSON*,std::vector<TextGlyph>&,uint8_t&){return true;}}
struct AudioStreamPacket {std::vector<unsigned char> payload;uint32_t request_id=0,playback_id=0;};
struct Protocol {
 std::function<void(const std::string&)> error;
 std::function<void()> closed;
 std::function<void(std::unique_ptr<AudioStreamPacket>)> audio;
 std::function<void(const cJSON*)> json;
 void OnNetworkError(decltype(error) f){error=f;}void OnAudioChannelClosed(decltype(closed) f){closed=f;}
 void OnIncomingAudio(decltype(audio) f){audio=f;}void OnIncomingJson(decltype(json) f){json=f;}
};
constexpr int kWork=1,kOverflow=2;
inline void xEventGroupSetBits(int& events,int bits){events|=bits;}
namespace Lang {namespace Strings {constexpr const char* SPEAKING="speaking",*STANDBY="ready",*SERVER_NOT_CONNECTED="offline",*SERVER_ERROR="error";}}
enum class PowerSaveLevel {LOW_POWER};
struct Display {std::string text;void SetStatus(const char*){}void AddTextGlyphs(const std::vector<TextGlyph>&,uint8_t){}
 void SetChatMessage(const char*,const char*t){text=t;}void SetEmotion(const char*){}};
struct Board {Display d;static Board& GetInstance(){static Board b;return b;}
 Display* GetDisplay(){return &d;}void SetPowerSaveLevel(PowerSaveLevel){}};
struct Audio {bool idle=true,reject=false;int packets=0;
 void ResetDecoder(){idle=true;}bool IsPlaybackIdle(){return idle;}
 bool PushPacketToDecodeQueue(std::unique_ptr<AudioStreamPacket>){++packets;idle=false;return !reject;}};
class Application {public:
 void TraceFault(const char*){}
 struct WorkItem {std::function<void()> callback;size_t bytes;};
 std::mutex work_mutex_;BoundedQueue<WorkItem,16> work_;size_t work_bytes_=0;int events_=0,failures=0;std::string failure;
 void Trace(const char*){}void NotifyInteraction(){}
 std::atomic<bool> network_latest_{true};
 bool first_audio_=true;uint32_t request_id_=1;
 TurnController turn_;Audio audio_service_;uint64_t connection_=1;DeviceState state=kDeviceStateIdle;
 std::shared_ptr<Protocol> protocol_=std::make_shared<Protocol>();
 void Schedule(std::function<void()>&& f){ScheduleSized(0,std::move(f));}
 void ScheduleSized(size_t,std::function<void()>&&);void ConfigureProtocol(uint64_t);void QueueJson(uint64_t,const cJSON*);
 bool MatchesReply(uint64_t c,uint32_t){return c==connection_;}
 void HandleAutomaticStop(){}void HandleCancelAcknowledged(){}
 void HandleReplyStart();void HandleReplyEnd();void PlaybackDrained();
 void SetDeviceState(DeviceState s){state=s;}void Fail(const std::string& s){failure=s;++failures;turn_.Cancel();}
 void RunQueued(){while(auto task=work_.Pop()){work_bytes_-=task->bytes;task->callback();}}
};
''' + methods + r'''
int main(){Application a;a.ConfigureProtocol(1);
 cJSON type{"tts",{}},start{"start",{}},stop{"stop",{}},root{nullptr,{{"type",&type},{"state",&start}}};
 a.turn_.Start(true);assert(a.turn_.Submit()&&a.turn_.Commit());
 a.protocol_->json(&root);
 auto audio=std::make_unique<AudioStreamPacket>();audio->payload={1,2,3};a.protocol_->audio(std::move(audio));
 root.fields["state"]=&stop;a.protocol_->json(&root);
 a.RunQueued();assert(a.failures==0&&a.audio_service_.packets==1);
 assert(!a.turn_.CanStart() && a.turn_.phase()==TurnPhase::Draining);
 a.audio_service_.idle=true;a.PlaybackDrained();assert(a.turn_.CanStart());
 // Queued audio and text from a replaced socket cannot become a fresh reply.
 auto late=std::make_unique<AudioStreamPacket>();late->payload={9};a.protocol_->audio(std::move(late));
 ++a.connection_;a.turn_.Start(true);a.turn_.Submit();a.turn_.Commit();a.turn_.BeginReply();
 a.RunQueued();assert(a.audio_service_.packets==1 && a.work_bytes_==0);
 cJSON unknown{"system",{}},command{nullptr,{{"type",&unknown}}};a.QueueJson(2,&command);
 assert(!a.work_.Pop());
 // Local backpressure gets a playback error, never a generic network label.
 Application b;b.ConfigureProtocol(1);b.turn_.Start(true);b.turn_.Submit();b.turn_.Commit();b.turn_.BeginReply();
 b.audio_service_.reject=true;
 b.protocol_->audio(std::make_unique<AudioStreamPacket>());b.RunQueued();
 assert(b.failure==LocalText(LocalKey::PlaybackBusy,false)&&b.turn_.CanStart());
 b.protocol_->error("private transport detail");b.RunQueued();
 assert(b.failure==LocalText(LocalKey::BackendLost,false));
 b.network_latest_=false;b.protocol_->error("private");b.RunQueued();
 assert(b.failure==LocalText(LocalKey::WifiLost,false));
 // New and legacy alert payloads both stay localized; stale alerts do nothing.
 b.turn_.Start(true);b.turn_.Submit();b.turn_.Commit();
 cJSON alert{"alert",{}},code{"no_speech",{}},untrusted{"private text",{}};
 cJSON failure{nullptr,{{"type",&alert},{"code",&code},{"message",&untrusted}}};
 b.QueueJson(1,&failure);b.RunQueued();assert(b.failure==LocalText(LocalKey::NoSpeech,false));
 b.turn_.Start(true);b.turn_.Submit();b.turn_.Commit();failure.fields.erase("code");
 b.QueueJson(1,&failure);b.RunQueued();assert(b.failure==LocalText(LocalKey::RequestFailed,false));
 int prior=b.failures;b.QueueJson(0,&failure);b.RunQueued();assert(b.failures==prior);
}
''')


def test_production_button_toggle_preserves_intent_before_queued_reply_stop(tmp_path):
    text = (ROOT/'firmware/main/local_terminal/runtime.cc').read_text()
    toggle = method(text, 'void Application::ToggleChatState()')
    compile_run(tmp_path, r'''
#include "local_terminal/turn_controller.h"
#include <functional>
#include <cassert>
constexpr int kToggle=1;inline void xEventGroupSetBits(int&e,int b){e|=b;}
class Application {public:
 void TraceFault(const char*){}
 TurnController turn_;int events_=0,started=0,cancelled=0;
 void Dispatch(std::function<void()>&& f){f();}
 void HandleToggle(){if(turn_.phase()==TurnPhase::Recording)turn_.Submit();
  else if(!turn_.CanStart()){++cancelled;turn_.Cancel();}else ++started;}
 void ToggleChatState();
};
''' + toggle + r'''
int main(){Application a;a.turn_.Start(true);a.turn_.Submit();a.turn_.Commit();
 a.ToggleChatState(); // First ordered work item is the user's cancel.
 a.turn_.EndReply();a.turn_.Drained(); // The following queued server stop is now stale.
 assert(a.cancelled==1 && a.started==0);}
''')


def test_full_callback_queue_destroys_reentrant_capture_outside_mutex(tmp_path):
    text = (ROOT/'firmware/main/local_terminal/runtime.cc').read_text()
    schedule = method(text, 'void Application::ScheduleSized(')
    compile_run(tmp_path, r'''
#include "local_terminal/bounded_queue.h"
#include <functional>
#include <mutex>
#include <memory>
#include <cassert>
constexpr int kWork=1,kOverflow=2;inline void xEventGroupSetBits(int&e,int b){e|=b;}
class Application {public:
 void TraceFault(const char*){}
 struct WorkItem {std::function<void()> callback;size_t bytes;};
 std::mutex work_mutex_;BoundedQueue<WorkItem,16> work_;size_t work_bytes_=0;int events_=0;
 void ScheduleSized(size_t,std::function<void()>&&);
};
struct Reenter {Application* app;explicit Reenter(Application*a):app(a){}
 ~Reenter(){app->ScheduleSized(0,[]{});}};
''' + schedule + r'''
int main(){Application a;for(int i=0;i<16;i++)a.ScheduleSized(0,[]{});
 auto capture=std::make_shared<Reenter>(&a);
 a.ScheduleSized(0,[capture=std::move(capture)]{});
 assert(a.events_&kOverflow);}
''')


def test_stale_wake_cannot_restart_capture_after_cancel_or_rearm(tmp_path):
    text = (ROOT/'firmware/main/local_terminal/runtime.cc').read_text()
    wake = method(text, 'void Application::HandleWake(')
    compile_run(tmp_path, r'''
#include <atomic>
#include <cassert>
#include <cstdint>
class Application {public:
 void TraceFault(const char*){}
 std::atomic<uint64_t> armed_wake_token_{1};bool eligible=true;int started=0;
 bool CanUseLocalWake(){return eligible;}void StartCapture(){++started;armed_wake_token_=0;}
 void HandleWake(uint64_t);
};
''' + wake + r'''
int main(){Application a;
 a.armed_wake_token_=0;a.HandleWake(1);assert(a.started==0);
 a.armed_wake_token_=2;a.HandleWake(1);assert(a.started==0);
 a.HandleWake(0);assert(a.started==0);
 a.eligible=false;a.HandleWake(2);assert(a.started==0);
 a.eligible=true;a.HandleWake(2);assert(a.started==1);}
''')


def test_production_dispatch_runs_owner_action_before_later_work(tmp_path):
    text = (ROOT/'firmware/main/local_terminal/runtime.cc').read_text()
    dispatch = method(text, 'void Application::Dispatch(')
    compile_run(tmp_path, r'''
#include <atomic>
#include <functional>
#include <cassert>
int current=7;int xTaskGetCurrentTaskHandle(){return current;}
class Application {public:
 void TraceFault(const char*){}
 std::atomic<int> main_task_{7};std::function<void()> queued;
 void Schedule(std::function<void()>&&f){queued=std::move(f);}
 void Dispatch(std::function<void()>&&);
};
''' + dispatch + r'''
int main(){Application a;int calls=0;a.Dispatch([&]{++calls;});assert(calls==1&&!a.queued);
 current=8;a.Dispatch([&]{++calls;});assert(calls==1&&a.queued);a.queued();assert(calls==2);}
''')


def test_production_encoder_drops_output_from_cancelled_turn(tmp_path):
    text = (ROOT/'firmware/main/audio/audio_service.cc').read_text()
    gate = method(text, 'if (generation == capture_generation_)')
    compile_run(tmp_path, r'''
#include <cassert>
#include <cstdint>
#include <deque>
#include <memory>
#define MAX_SEND_PACKETS_IN_QUEUE 2
std::deque<std::unique_ptr<int>> audio_send_queue_;
uint64_t capture_generation_=1;
void CompleteEncode(uint64_t generation,int value){auto packet=std::make_unique<int>(value);
''' + gate + r'''
}
int main(){CompleteEncode(0,11);assert(audio_send_queue_.empty());
 CompleteEncode(1,22);assert(*audio_send_queue_.front()==22);
 CompleteEncode(1,33);CompleteEncode(1,44);
 assert(audio_send_queue_.size()==2&&*audio_send_queue_.front()==33);
 ++capture_generation_;CompleteEncode(1,55);assert(*audio_send_queue_.back()==44);}
''')
