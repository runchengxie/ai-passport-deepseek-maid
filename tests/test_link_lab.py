import json

import pytest

from test_standalone_terminal import ROOT, compile_run, method
from tools.moss_loopback import consume, exercise


async def test_moss_drop_and_restart():
    assert await exercise() == dict(packets=4, samples=2921, receipts=10, completed=1, interrupted=1)


async def test_moss_refuses_binary_without_context_and_stale_turn():
    class Socket:
        async def recv(self):
            return next(self.frames)

        async def send(self, raw):
            pytest.fail('Unexpected receipt')

    sock = Socket()
    for frames in [[b'bad'], [json.dumps(dict(action='response.audio.context',
                                               data=dict(chunk_id='c', run_id='old', turn_id='1'))),
                                bytes(640)]]:
        sock.frames = iter(frames)
        with pytest.raises(ValueError):
            await consume(sock, 'new', '1')


def test_retry_only_before_upgrade_for_transient_tcp_errors(tmp_path):
    source = (ROOT/'firmware/main/protocols/websocket_protocol.cc').read_text()
    body = source[source.index('    for (unsigned attempt = 1;'):source.index('    const auto hello_started')]
    compile_run(tmp_path, r"""
#include <atomic>
#include <cassert>
#include <expected>
#include <string>
#include "local_terminal/lab_link.h"
enum class NetworkErrc { Timeout, ConnectFailed, ProtocolError, AuthRejected };
struct Err {NetworkErrc code;int native;const char* Name() const{return "test";}};
namespace Lang::Strings {constexpr int SERVER_NOT_CONNECTED=1;}
template<typename... T>void Log(T...){}
#define ESP_LOGI(...) Log(__VA_ARGS__)
#define pdMS_TO_TICKS(n) n
int64_t esp_timer_get_time(){return 0;}
std::atomic<bool> lab_cancelled{false};
bool cancel=false;
int failures=0,delays=0;
void vTaskDelay(int t){assert(t==1200);++delays;lab_cancelled=cancel;}
void SetError(int){++failures;}
struct Socket{
 Err error;
 int fail_count,calls=0;
 std::expected<void,Err> Connect(const char*){
  if(++calls<=fail_count)return std::unexpected(error);
  return {};
 }
};
bool open_socket(Socket* websocket_){
 std::string url;
""" + body + r"""
 return true;
}
int main(){
 Socket a{{NetworkErrc::Timeout,ETIMEDOUT},1};
 assert(open_socket(&a)&&a.calls==2&&delays==1&&failures==0);
 Socket b{{NetworkErrc::ConnectFailed,ECONNREFUSED},4};
 assert(!open_socket(&b)&&b.calls==2&&delays==2&&failures==1);
 for(Err err: {Err{NetworkErrc::AuthRejected,ETIMEDOUT},Err{NetworkErrc::ProtocolError,0},
               Err{NetworkErrc::Timeout,0},Err{NetworkErrc::ConnectFailed,ENOMEM}}){
  Socket s{err,4};assert(!open_socket(&s)&&s.calls==1);
 }
 cancel=true;
 Socket c{{NetworkErrc::ConnectFailed,EHOSTUNREACH},1};
 assert(!open_socket(&c)&&c.calls==1);
}
""")


def test_prefill_wait_releases_on_reset_and_never_repeats(tmp_path):
    body = method((ROOT/'firmware/main/audio/audio_service.cc').read_text(),
                  'void AudioService::AudioOutputTask()')
    prefix = body[:body.index('        auto task = std::move')]
    compile_run(tmp_path, r"""
#include <atomic>
#include <cassert>
#include <chrono>
#include <deque>
#include <mutex>
#include "local_terminal/lab_link.h"
#define CONFIG_LOCAL_REPLAY_LAB 1
int64_t esp_timer_get_time(){return 0;}
struct AudioService {
 std::atomic<bool> service_stopped_{false};
 std::mutex audio_queue_mutex_;
 struct Task{unsigned playback_id;};
 struct Result{unsigned target,packets;int64_t wait_us;} lab_result_{};
 int64_t lab_fixed_gap_us_=-1;
 std::deque<Task> audio_playback_queue_;
 std::deque<int> audio_decode_queue_;
 unsigned playback_generation_=0,writes=0;
 struct CV {
  AudioService* owner;
  int waits=0;
  bool reset=false;
  template<class P>void wait(std::unique_lock<std::mutex>&,P ready){
   if(!ready())owner->service_stopped_=true;
  }
  template<class P>void wait_for(std::unique_lock<std::mutex>&,std::chrono::milliseconds t,P ready){
   assert(t.count()==160);++waits;
   if(reset){
    owner->audio_playback_queue_.clear();
    ++owner->playback_generation_;
    assert(ready());
   }else{
    assert(ready()==(owner->audio_decode_queue_.size()+owner->audio_playback_queue_.size()>=owner->lab_result_.target));
   }
  }
 } audio_queue_cv_{this};
 void AudioOutputTask();
};
""" + prefix + r"""
 (void)buffered;(void)waited;
 assert(!audio_playback_queue_.empty());
 audio_playback_queue_.pop_front();++writes;
 }
}
int main(){
 for(unsigned id=1;id<=6;++id){
  AudioService a;
  a.audio_playback_queue_={{id},{id}};
  a.AudioOutputTask();
  assert(a.writes==2&&a.audio_queue_cv_.waits==(id==3||id==6));
 }
 AudioService b;b.audio_playback_queue_={{3}};b.audio_queue_cv_.reset=true;
 b.AudioOutputTask();assert(!b.writes);
 AudioService c;c.audio_playback_queue_={{6}};c.audio_decode_queue_={1,2,3};
 c.AudioOutputTask();assert(c.writes==1&&c.lab_result_.target==4);
 for(int gap:{0,59999,60000,1000000}){
  AudioService d;d.audio_playback_queue_={{6}};d.lab_fixed_gap_us_=gap;
  d.AudioOutputTask();assert(d.writes==1&&d.lab_result_.target==(gap>=60000?6:2));
 }
}
""")


def test_setup_report_keeps_only_known_labels_and_counts():
    from tools.replay_report import links, summarize
    lines = ['10 PassportLab event=link_failed attempt=1 ms=350 error=secret native=12 host=private',
             '12 PassportLab event=upgrade_ok attempt=2 ms=102',
             '14 PassportLab event=hello_done valid=1 ms=45',
             '15 PassportTrace rid=3 event=reply_start',
             '16 PassportLab event=prefill id=3 packets=4 wait_us=89000',
             '110 PassportTrace rid=3 event=audio_write']
    assert links(lines) == [dict(event='link_failed', attempt=1, ms=350, error='other', native=12),
                            dict(event='upgrade_ok', attempt=2, ms=102),
                            dict(event='hello_done', valid=1, ms=45)]
    row = summarize(lines)['rounds'][3]
    assert row['first_write_ms'] == 95 and row['prefill_packets'] == 4
    assert row['prefill_wait_us'] == 89000
    assert len(links(lines + ['PassportFault reason=transport_error'])) == 3
    with pytest.raises(ValueError):
        summarize(lines + ['PassportFault reason=transport_error'])


def test_lab_media_timeout_ignores_idle_and_prevents_late_playback(tmp_path):
    body = method((ROOT/'firmware/main/local_terminal/runtime.cc').read_text(),
                  'bool Application::ExpireLabPlayback(')
    compile_run(tmp_path, r"""
#include <cassert>
#include <cstring>
#include "local_terminal/lab_link.h"
#include "local_terminal/turn_controller.h"
namespace Lang::Strings {constexpr int SERVER_TIMEOUT=1;}
struct Application {
 TurnController turn_;
 int64_t lab_last_media_=1234;
 int failures=0;
 void TraceFault(const char* s){assert(!std::strcmp(s,"media_timeout"));}
 void Fail(int e){assert(e==1);++failures;turn_.Cancel();}
 bool ExpireLabPlayback(int64_t now);
};
""" + body + r"""
int main(){
 Application a;
 assert(!a.ExpireLabPlayback(50000000));
 assert(a.turn_.Start(true)&&a.turn_.Submit()&&a.turn_.Commit());
 assert(!a.ExpireLabPlayback(50000000)&&a.turn_.BeginReply());
 assert(!a.ExpireLabPlayback(8001233));
 assert(a.ExpireLabPlayback(8001234));
 assert(a.turn_.CanStart()&&!a.turn_.CanPlay()&&a.failures==1);
 assert(!a.ExpireLabPlayback(9001234));
}
""")


def test_device_results_exclude_missing_short_and_cross_boot_records():
    from tools.replay_report import device_results

    def sent(rid, n=192):
        return json.dumps(dict(boot=1, rid=rid, frames=n, private='ignored'))

    def drained(rid, n=192, boot=1):
        return 'device ' + json.dumps(dict(boot=boot, rid=rid, frames=n, target=0, packets=0,
                                            wait_us=0, first_us=80, gap_us=60))

    lines = [sent(1), drained(1, 190), sent(2), drained(2), sent(3), sent(5, 64)]
    report = device_results(lines)
    assert report['full_replies'] == 1 and report['cancel_round_sent'] == 64
    assert report['rounds'][1]['frames'] == 190 and 'frames' not in report['rounds'][3]
    assert 'private' not in str(report)
    for extra in [sent(1), drained(1), drained(3, boot=2), drained(5), sent(True)]:
        with pytest.raises(ValueError):
            device_results(lines + [extra])
