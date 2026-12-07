from test_standalone_terminal import ROOT, compile_run, method
from passport_assistant.error_catalog import request_message


def test_error_code_is_allowlisted_and_falls_back_without_private_content():
    from passport_assistant.error_catalog import request_code
    assert request_code('no_speech') == 'no_speech'
    assert request_code('invalid_opus') == 'invalid_opus'
    assert request_code('private-provider-diagnostic') == 'request_failed'
    assert request_code(None) == 'request_failed'
    assert request_code(['no_speech']) == 'request_failed'
    assert 'private' not in request_message('private-provider-diagnostic')


def test_embedded_error_catalog_classifies_remote_codes_and_queue_failure(tmp_path):
    compile_run(tmp_path, r'''
#include "local_terminal/request_error.h"
#include <cassert>
#include <cstring>
int main(){
 assert(RequestErrorKey("provider_timeout")==LocalKey::ProviderTimeout);
 assert(RequestErrorKey("provider_unavailable")==LocalKey::ProviderUnavailable);
 assert(RequestErrorKey("provider_rejected")==LocalKey::ProviderRejected);
 assert(RequestErrorKey("no_speech")==LocalKey::NoSpeech);
 assert(RequestErrorKey("invalid_opus")==LocalKey::CaptureInvalid);
 assert(RequestErrorKey("recording_too_short")==LocalKey::NoRecording);
 assert(RequestErrorKey("recording_timeout")==LocalKey::CaptureTimeout);
 assert(RequestErrorKey("private arbitrary text")==LocalKey::RequestFailed);
 assert(RequestErrorKey("")==LocalKey::RequestFailed);
 assert(std::strstr(LocalText(LocalKey::PlaybackBusy,false),"network")==nullptr);
 assert(std::strstr(LocalText(LocalKey::PlaybackBusy,false),"OK"));
 assert(std::strstr(LocalText(LocalKey::NoSpeech,true),"OK"));
 for(size_t i=0;i<static_cast<size_t>(LocalKey::Count);++i){
  assert(*LocalText(static_cast<LocalKey>(i),false));
  assert(*LocalText(static_cast<LocalKey>(i),true));
 }
}
''')


def test_provider_failures_are_classified_without_transmitting_diagnostics():
    from passport_assistant.error_catalog import provider_error_code, request_code
    from passport_assistant.realtime import RealtimeFailure
    for code, expected in [('timeout','provider_timeout'), ('http_504','provider_timeout'),
                           ('connection_failed','provider_unavailable'), ('http_503','provider_unavailable'),
                           ('rate_limit_exceeded','provider_unavailable'), ('invalid_api_key','provider_rejected'),
                           ('insufficient_quota','provider_rejected'), ('service_rejected','provider_rejected')]:
        assert provider_error_code(RealtimeFailure(code)) == expected
        assert request_code(expected) == expected
        for locale in ('en','zh-CN'):
            assert request_message(expected, locale) != request_message('request_failed', locale)
    assert provider_error_code(TimeoutError('PRIVATE_PROVIDER_DETAIL')) == 'provider_timeout'
    assert provider_error_code(ValueError('PRIVATE_PROVIDER_DETAIL')) == 'request_failed'
