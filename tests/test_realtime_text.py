import asyncio

import pytest

from passport_assistant.realtime import RealtimeClient, RealtimeConfig, LivePipeline, RealtimeFailure
from passport_assistant.search import SearchClient
from test_realtime import events, transport, recording
from test_realtime_search import tool_events
from test_search import result, transport as search_transport


def text_events(e, search=False):
    e[0]['session']['output_modalities'] = ['text']
    e[0]['session']['max_output_tokens'] = 1024 if search else 512
    output=[]
    for item in e:
        if item['type'] == 'response.output_audio.delta': continue
        if item['type'] == 'response.output_audio_transcript.delta': item['type']='response.output_text.delta'
        output.append(item)
    return output


async def test_answer_accepts_text_without_synthesizing_old_voice():
    ws, _, connect = transport(text_events(events()))
    text, usage = await RealtimeClient(RealtimeConfig('secret'), connect=connect).answer(bytes(9600))
    assert text == '你好' and usage == {'input_tokens':20,'output_tokens':30}
    assert ws.sent[0]['session']['output_modalities'] == ['text']
    assert ws.sent[-1]['response']['output_modalities'] == ['text']


async def test_text_answer_keeps_one_search_and_final_text():
    ws, _, connect = transport(text_events(tool_events(), search=True))
    state, factory = search_transport(result())
    text, usage = await RealtimeClient(RealtimeConfig('secret'), connect=connect,
        search=SearchClient('secret', http_client=factory)).answer(bytes(9600))
    assert text == '你好' and len(state['requests']) == 1
    assert usage == {'input_tokens':30,'output_tokens':45}
    assert ws.sent[-1]['response']['tool_choice'] == 'none'
    assert ws.sent[-1]['response']['output_modalities'] == ['text']


async def test_unacknowledged_text_mode_never_sends_input():
    ws, _, connect = transport(events())
    with pytest.raises(RealtimeFailure):
        await RealtimeClient(RealtimeConfig('secret'), connect=connect).answer(bytes(9600))
    assert len(ws.sent) == 1


async def test_audio_output_in_text_mode_is_rejected():
    e=text_events(events());e.insert(3,events()[3])
    _, _, connect = transport(e)
    with pytest.raises(RealtimeFailure):
        await RealtimeClient(RealtimeConfig('secret'), connect=connect).answer(bytes(9600))


async def test_cancel_text_answer_closes_model_socket():
    ws, _, connect=transport(text_events(events())[:2])
    original=ws.recv;calls=0;waiting=asyncio.Event()
    async def recv():
        nonlocal calls
        calls+=1
        if calls>2: waiting.set();await asyncio.Future()
        return await original()
    ws.recv=recv
    task=asyncio.create_task(RealtimeClient(RealtimeConfig('secret'),connect=connect).answer(bytes(9600)))
    await waiting.wait();task.cancel()
    with pytest.raises(asyncio.CancelledError):await task
    assert ws.closed


async def test_optional_speaker_uses_text_answer_only():
    class Brain:
        async def run(self, pcm): pytest.fail('old audio was generated')
        async def answer(self, pcm): return '天气晴，来源气象台。', {'input_tokens':10}
    class Speaker:
        async def respond(self, text):
            assert text == '天气晴，来源气象台。'
            yield b'new voice'
    output=[e async for e in LivePipeline(Brain(),speaker=Speaker()).respond(recording())]
    assert output == [b'new voice']


def test_live_voice_flag_requires_explicit_paid_live_mode():
    import os, subprocess, sys
    p=subprocess.run([sys.executable,'-m','passport_assistant','--config','missing.toml',
        '--audio','missing.pcm','--gpt-live-voice-selection','selection.toml'],
        capture_output=True,text=True,env={**os.environ,'PYTHONPATH':'backend'})
    assert p.returncode==2 and '--gpt-live-voice-selection requires --openai-live' in p.stderr


async def test_text_answer_can_expand_without_increasing_provider_budgets():
    from passport_assistant.realtime import RealtimeClient, RealtimeConfig
    from test_realtime import transport
    e = text_events(events()); e[1] = {'type':'conversation.item.done'}
    ws, _, connect = transport(e)
    client = RealtimeClient(RealtimeConfig('secret'), connect=connect)
    await client.answer_text('请分步骤详细解释一下')
    session = ws.sent[0]['session']
    assert session['max_output_tokens'] == 512
    assert session['output_modalities'] == ['text']
    assert '默认' in session['instructions'] and '40' in session['instructions']
    assert '80' in session['instructions'] and '明确' in session['instructions']
    assert '只说一句简短的话' not in session['instructions']
