import asyncio
import json

import pytest
from websockets.asyncio.client import connect

from passport_assistant.config import Config
from passport_assistant.replay_lab import Replay, ReplaySession, feedback_interval, prepare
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
