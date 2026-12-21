import asyncio
import json

import pytest
from websockets.asyncio.client import connect

from passport_assistant.config import Config
from passport_assistant.replay_lab import Replay, ReplaySession, attach_socket, feedback_interval, prepare
from passport_assistant.server import serve
from passport_assistant.session import ProtocolError, Session
from passport_assistant.turn_protocol import decode_audio
from test_auth import TOKEN
from test_correlated_turns import hello_ids


def control(rid, frames=0):
    return json.dumps(dict(type='lab_replay', request_id=rid, frames=frames))


def test_lab_isolation_and_bounded_progress():
    ordinary = Session()
    ordinary.accept(json.dumps(hello_ids()))
    with pytest.raises(ProtocolError):
        ordinary.accept(control(1))
    lab = ReplaySession()
    lab.accept(json.dumps(hello_ids()))
    for raw in [b'audio', '{"type":"listen","state":"start","request_id":1}',
                control(True), control(1, False), control(7), control(4, 4)]:
        with pytest.raises(ProtocolError):
            lab.accept(raw)
    assert lab.accept(control(4))[0]['type'] == '_respond'
    lab.sent = 12
    for n in [8, 4, 8]:
        lab.accept(control(4, n))
    assert lab.acknowledged == 8
    for raw in [control(4), control(5), control(4, 16), control(4, 3)]:
        with pytest.raises(ProtocolError):
            lab.accept(raw)
    assert feedback_interval(9, 0) == .060
    assert feedback_interval(9, 8) < .060 < feedback_interval(13, 4)
    assert len(prepare(bytes(1920))) == 192 * 1920
    for length in [0, 1918, 1921, 320002]:
        with pytest.raises(ValueError):
            prepare(bytes(length))


async def test_cancel_and_replay_on_same_socket():
    async with serve(Config('127.0.0.1', 0, TOKEN), Replay(bytes(1920), 'text'),
                     session_factory=ReplaySession) as server:
        port = server.sockets[0].getsockname()[1]
        async with asyncio.timeout(5), connect(
            f'ws://127.0.0.1:{port}/xiaozhi/v1/', proxy=None,
            additional_headers={'Authorization': 'Bearer '+TOKEN},
        ) as ws:
            await ws.send(json.dumps(hello_ids()))
            assert json.loads(await ws.recv())['features']['turn_ids']
            for rid in [5, 6]:
                await ws.send(control(rid))
                assert json.loads(await ws.recv())['state'] == 'start'
                assert json.loads(await ws.recv())['state'] == 'sentence_start'
                assert decode_audio(await ws.recv())[0] == rid
                await ws.send(json.dumps(dict(type='abort', request_id=rid)))
                ack = await ws.recv()
                while isinstance(ack, bytes):
                    ack = await ws.recv()
                assert json.loads(ack)['cancelled']


async def test_feedback_never_runs_beyond_twelve_unconfirmed_packets():
    s = ReplaySession()
    s.accept(json.dumps(hello_ids()))
    s.accept(control(4))
    s.sent = 12
    task = asyncio.create_task(s.wait_for_space())
    await asyncio.sleep(0)
    assert not task.done()
    s.accept(control(4, 4))
    await asyncio.wait_for(task, .1)
    s.sent = 16
    task = asyncio.create_task(s.wait_for_space())
    await asyncio.sleep(0)
    s.accept(control(4, 4))
    await asyncio.sleep(0)
    assert not task.done()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.parametrize('rid,count', [(1, 12), (3, 12), (4, 192), (6, 192)])
async def test_short_warmup_only_changes_first_three(monkeypatch, rid, count):
    async def no_wait(self):
        pass
    monkeypatch.setattr('passport_assistant.replay_lab.PlaybackClock.wait', no_wait)
    s = ReplaySession()
    s.accept(json.dumps(hello_ids()))
    s.accept(control(rid))
    async for packet in Replay(bytes(1920), 'text', short_warmup=True).respond(s):
        if isinstance(packet, bytes) and rid == 4 and s.sent % 4 == 0:
            s.accept(control(4, s.sent))
    assert s.sent == count


def guarded(rid, frames=0, window=12):
    return json.dumps(dict(type='lab_replay', request_id=rid, frames=frames, window=window))


@pytest.mark.parametrize('rid', range(1, 7))
async def test_window_covers_every_mode_and_resumes_after_stall(monkeypatch, rid):
    async def no_wait(self):
        pass
    monkeypatch.setattr('passport_assistant.replay_lab.PlaybackClock.wait', no_wait)
    s = ReplaySession()
    s.accept(json.dumps(hello_ids()))
    for bad in [True, 12.0, -1, 20]:
        with pytest.raises(ProtocolError):
            s.accept(guarded(rid, window=bad))
    s.accept(guarded(rid))
    stream = Replay(bytes(1920), 'fixture').respond(s)
    try:
        for _ in range(14):
            await anext(stream)
        assert s.sent == 12
        blocked = asyncio.create_task(anext(stream))
        await asyncio.sleep(0)
        assert s.stalls == 1 and not blocked.done()
        with pytest.raises(ProtocolError):
            s.accept(control(rid, 4))
        s.accept(guarded(rid, 4))
        await asyncio.wait_for(blocked, 1)
        assert s.sent == 13
        async for packet in stream:
            if isinstance(packet, bytes):
                assert s.sent - s.acknowledged <= 12
                if s.sent % 4 == 0:
                    s.accept(guarded(rid, s.sent))
        assert s.sent == s.acknowledged == 192
    finally:
        await stream.aclose()


async def test_cancel_while_out_of_credit_then_retry_over_websocket(monkeypatch, capsys):
    async def no_wait(self):
        pass
    monkeypatch.setattr('passport_assistant.replay_lab.PlaybackClock.wait', no_wait)
    async with serve(Config('127.0.0.1', 0, TOKEN), Replay(bytes(1920), 'fixture'),
                     session_factory=ReplaySession, on_transport=attach_socket) as server:
        port = server.sockets[0].getsockname()[1]
        async with asyncio.timeout(10), connect(
            f'ws://127.0.0.1:{port}/xiaozhi/v1/', proxy=None,
            additional_headers={'Authorization': 'Bearer '+TOKEN},
        ) as ws:
            await ws.send(json.dumps(hello_ids()))
            assert json.loads(await ws.recv())['features']['turn_ids']
            for rid in range(1, 7):
                await ws.send(guarded(rid))
                assert json.loads(await ws.recv())['state'] == 'start'
                assert json.loads(await ws.recv())['state'] == 'sentence_start'
                for n in range(1, 193):
                    assert decode_audio(await ws.recv())[0] == rid
                    if rid == 5:
                        if n == 12:
                            await ws.send(json.dumps(dict(type='abort', request_id=rid)))
                            break
                    elif n % 4 == 0:
                        await ws.send(guarded(rid, n))
                stop = json.loads(await ws.recv())
                assert stop['request_id'] == rid and stop['state'] == 'stop'
                assert stop.get('cancelled', False) == (rid == 5)

    import sys
    events = [json.loads(s) for s in capsys.readouterr().out.splitlines() if s.startswith('{')]
    assert len(events) == 6
    assert all(e['max_yield_us'] >= 0 and e['max_credit_us'] >= 0 for e in events)
    if sys.platform == 'linux':
        assert all(e['tcp_retransmits'] is not None and e['max_srtt_us'] is not None for e in events)


async def test_reserve_refill_is_bounded_and_window_only(monkeypatch):
    delays = []

    async def capture(delay):
        delays.append(delay)

    monkeypatch.setattr(asyncio, 'sleep', capture)
    with pytest.raises(ValueError):
        Replay(bytes(1920), 'text', short_warmup=True, reserve=True)
    for rid in (1, 3, 6):
        s = ReplaySession()
        s.accept(json.dumps(hello_ids()))
        s.accept(guarded(rid))
        delays.clear()
        async for packet in Replay(bytes(1920), 'fixture', reserve=True).respond(s):
            if isinstance(packet, bytes):
                assert s.sent - s.acknowledged <= 12
                if s.sent % 12 == 0:
                    s.accept(guarded(rid, s.sent))
        assert len(delays) == 192
        assert delays[:11] == [.030]*8 + [.060]*3


@pytest.mark.parametrize('rid,window', [(1, 0), (2, 12), (4, 12), (5, 12)])
async def test_reserve_preserves_legacy_and_control_modes(monkeypatch, rid, window):
    waits = []

    async def wait(clock):
        waits.append(clock.deadlines)

    monkeypatch.setattr('passport_assistant.replay_lab.PlaybackClock.wait', wait)
    s = ReplaySession()
    s.accept(json.dumps(hello_ids()))
    s.accept(guarded(rid, window=window))
    async for packet in Replay(bytes(1920), 'fixture', reserve=True).respond(s):
        if window and isinstance(packet, bytes) and s.sent % 4 == 0:
            s.accept(guarded(rid, s.sent))
    assert waits == [bool(window)] * 192


def test_result_only_once_after_playback(capsys):
    s = ReplaySession()
    s.accept(json.dumps(hello_ids()))
    s.accept(guarded(3))
    msg = dict(type='lab_result', request_id=3, frames=192, first_us=80000,
               gap_us=60000, wait_us=45000, target=4, packets=4)
    s.sent = 192
    with pytest.raises(ProtocolError):
        s.accept(json.dumps(msg))
    s.abort()
    for bad in [dict(request_id=2), dict(secret='text'), dict(wait_us=True),
                dict(gap_us=-1), dict(packets=25), dict(frames=193)]:
        with pytest.raises(ProtocolError):
            s.accept(json.dumps(msg | bad))
    assert s.accept(json.dumps(msg)) == []
    with pytest.raises(ProtocolError):
        s.accept(json.dumps(msg))
    assert s.acknowledged == 0
    line, = capsys.readouterr().out.splitlines()
    assert line.startswith('device ') and json.loads(line[7:])['gap_us'] == 60000
    assert s.accept(guarded(4))[0]['type'] == '_respond'


async def test_usb_replay_uses_private_loopback(monkeypatch):
    from passport_assistant.replay_lab import usb_replay

    async def probe(port, uri, token):
        assert port == 'test' and uri.startswith('ws://127.0.0.1:')
        async with connect(uri, additional_headers={'Authorization': 'Bearer '+token},
                           proxy=None) as ws:
            await ws.send(json.dumps(hello_ids()))
            assert json.loads(await ws.recv())['features']['turn_ids']

    monkeypatch.setattr('passport_assistant.usb_bridge.bridge', probe)
    await usb_replay('test', Replay(bytes(1920), 'fixture'))


async def test_credit_samples_are_separate_from_driver_receipts():
    from passport_assistant.replay_lab import CreditProbe

    class Stats:
        samples = iter([None, 0, 3])

        def sample(self):
            return next(self.samples)

    s = ReplaySession()
    s.accept(json.dumps(hello_ids()))
    s.accept(guarded(1))
    s.sent = 12
    s.last_progress = asyncio.get_running_loop().time()-1
    probe = CreditProbe(s, Stats())
    for _ in range(3):
        probe.timer.cancel()
        probe._sample()
    s.accept(guarded(1, 4))
    progress = s.last_progress
    s.accept(guarded(1, 4))
    assert s.last_progress == progress
    probe.timer.cancel()
    probe._sample()
    result = probe.finish()
    assert result['full_at_frame'] == 12 and result['progress_age_ms'] >= 1000
    assert [result['full_tcp_'+k] for k in ('pending', 'clear', 'unknown')] == [1, 1, 1]
    assert probe.timer.cancelled()


def test_report_preserves_old_boot_compatibility_and_validates_new_probe():
    from tools.replay_report import join_timings
    old = dict(boot=1, rid=1, frames=192, stalls=3, tcp_retransmits=None,
               max_srtt_us=None, max_credit_us=1200, max_yield_us=700)
    fresh = dict(loop_lag_us=3700, full_tcp_pending=3, full_tcp_clear=1,
                 full_tcp_unknown=0, progress_age_ms=480, full_at_frame=12)
    for fields in [{}, fresh]:
        output = {1: {}}
        join_timings(output, 1, [json.dumps(old | fields)])
        assert output[1]['host'].get('full_tcp_pending') == fields.get('full_tcp_pending')
    for bad in [dict(loop_lag_us=1), fresh | dict(full_tcp_pending=True)]:
        with pytest.raises(ValueError):
            join_timings({1: {}}, 1, [json.dumps(old | bad)])
