import asyncio
from pathlib import Path
import subprocess

import pytest

from passport_assistant.pacing import PlaybackClock
from passport_assistant.realtime import playback
from tools.whale_delta_probe import dirty, scale, xor


def test_dirty_planes_tiles_and_scaling():
    blank = bytes(12)
    alpha = blank[:-1] + b'\xff'
    color = b'\x01' + blank[1:]
    assert dirty(blank, blank, 2, 2) == (0, 0, 0)
    assert dirty(alpha, color, 2, 2) == (2, 4, 4)
    assert dirty(alpha, blank, 2, 2, 1) == (1, 1, 1)
    assert xor(alpha, xor(alpha, color)) == color
    assert scale(alpha, 2, 2) == bytes(26) + b'\xff'


@pytest.mark.parametrize('mode,lead', [('deadline', 0), ('lead60', .06)])
def test_no_cumulative_drift_or_unbounded_burst(monkeypatch, mode, lead):
    monkeypatch.setenv('PASSPORT_LAB_PACING', mode)
    clock = PlaybackClock()
    now = 0
    for _ in range(500):
        clock.sent(now)
        now = max(now + .003, clock.next_at)
    assert now == pytest.approx(30-lead)
    clock.sent(now+1)
    assert clock.next_at == pytest.approx(now+1.030)


@pytest.mark.parametrize('mode', ['deadline', 'lead60', 'normal'])
async def test_real_opus_packet_order_and_cancellation(monkeypatch, mode):
    monkeypatch.setenv('PASSPORT_LAB_PACING', mode)
    events = playback(bytes(1920*4), 'test', 'test')
    for _ in range(3):
        assert isinstance(await anext(events), dict)
    assert isinstance(await anext(events), bytes)
    assert isinstance(await anext(events), bytes)
    pending = asyncio.create_task(anext(events))
    await asyncio.sleep(0)
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending
    assert await anext(events, None) is None


def test_desk_lifecycle(tmp_path):
    root = Path(__file__).resolve().parents[1]
    binary = tmp_path/'desk'
    subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror',
                    '-I', str(root/'firmware/main'), '-I', str(root/'tools'),
                    '-x', 'c++', '-', '-o', str(binary)], input=r"""
#include "desk_probe.h"
#include <cassert>
int main() {
    using State = DeskProbe::State;
    DeskProbe desk;
    DeskProbe::Card card;
    static_assert(sizeof(DeskProbe) <= 96);
    desk.Connect(1);
    assert(!desk.Press(true,true,WakeMode::Off));
    assert(!desk.Press(true,false,WakeMode::Always));
    auto first = desk.Press(false,false,WakeMode::Off);
    desk.Release(first);
    assert(!desk.turn.Connected(first));
    auto second = desk.Press(true,false,WakeMode::Off);
    desk.Release(first);
    assert(desk.turn.phase()==TurnPhase::Recording);
    desk.Release(second);
    assert(desk.turn.Commit() && desk.turn.BeginReply());
    for(unsigned i=1;i<=10000;++i) desk.Receive(1,0,{i,State::Waiting});
    desk.Receive(1,0,{9999,State::Failed});
    desk.Receive(1,9,{1,State::Failed});
    assert(!desk.Take(0,card,true));
    assert(desk.turn.EndReply() && desk.turn.Drained());
    assert(!desk.Take(0,card,false));
    assert(desk.Take(0,card,true) && card.revision==10000 && card.state==State::Waiting);
    assert(!desk.Take(0,card,true));
    desk.Receive(1,1,{15,State::Done});
    desk.Connect(2);
    desk.Receive(1,1,{16,State::Done});
    assert(!desk.Take(1,card,true));
    desk.Receive(2,1,{1,State::Done});
    desk.Receive(2,1,{2,State::Running});
    assert(!desk.Take(1,card,true));
}
""", text=True, check=True)
    subprocess.run([str(binary)], check=True, timeout=5)


def test_moss_pcm16_media_boundary_offline():
    """Payload feasibility only. Negotiation and playback receipts need a live client."""
    from passport_assistant.audio import OpusCodec
    from array import array
    import sys

    samples = array('h', [1000, -1000] * 480)
    if sys.byteorder != 'little':
        samples.byteswap()
    with OpusCodec() as codec:
        mic = codec.decode(codec.encode(samples.tobytes()))
        chunks = [mic[i:i+640] for i in range(0, len(mic), 640)]
        assert [len(chunk) for chunk in chunks] == [640, 640, 640]
        # Simulated 16 kHz mono downlink delivered in different chunk sizes.
        pcm = bytearray()
        packets = []
        for chunk in (mic[:320], mic[320:] + mic[:640], mic[640:]):
            pcm.extend(chunk)
            while len(pcm) >= 1920:
                packets.append(codec.encode(bytes(pcm[:1920])))
                del pcm[:1920]
        assert not pcm and len(packets) == 2
        assert all(len(codec.decode(p)) == 1920 for p in packets)
