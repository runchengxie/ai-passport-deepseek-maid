"""Bench-only authenticated audio replay. No capture, cloud, notes or agent access."""
import argparse
import asyncio
from array import array
import json
from pathlib import Path
import sys

from .audio import OpusCodec
from .config import Config
from .pacing import PlaybackClock
from .server import serve
from .session import ProtocolError, Session

FRAMES = 192
MODES = ('relative', 'deadline', 'lead60', 'feedback', 'deadline', 'deadline')


class ReplaySession(Session):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.sent = self.acknowledged = 0
        self.credit = asyncio.Event()
        self.windowed = False
        self.stalls = 0

    async def wait_for_space(self):
        # The device holds 20 compressed packets. Reserve headroom for jitter.
        if self.sent - self.acknowledged >= 12:
            self.stalls += 1
        async with asyncio.timeout(5):
            while self.sent - self.acknowledged >= 12:
                self.credit.clear()
                await self.credit.wait()

    def accept(self, raw):
        if not isinstance(raw, str):
            raise ProtocolError('Capture disabled')
        try:
            msg = json.loads(raw)
        except (ValueError, RecursionError) as exc:
            raise ProtocolError('Invalid control') from exc
        if not isinstance(msg, dict):
            raise ProtocolError('Expected object')
        if msg.get('type') in ('hello', 'abort'):
            return super().accept(raw)
        rid, frames = msg.get('request_id'), msg.get('frames')
        if (msg.get('type') != 'lab_replay' or not self.turn_ids or
                type(rid) is not int or not 1 <= rid <= len(MODES) or
                type(frames) is not int or not 0 <= frames <= FRAMES):
            raise ProtocolError('Invalid replay request')
        window = msg.get('window', 0)
        if type(window) is not int or window not in (0, 12):
            raise ProtocolError('Invalid replay window')
        if frames:
            if (bool(window) == self.windowed and (self.windowed or rid == 4)
                    and rid == self.request_id and frames <= self.sent and frames % 4 == 0):
                self.acknowledged = max(self.acknowledged, frames)
                self.credit.set()
                return []
            raise ProtocolError('Invalid progress')
        if self.state != 'idle' or rid <= self.request_id:
            raise ProtocolError('Unexpected replay')
        self.windowed = bool(window)
        self.stalls = 0
        self.credit.clear()
        self.request_id = rid
        self.generation += 1
        self.sent = self.acknowledged = 0
        self.mark_stage('request_start')
        return self._submit()


def prepare(pcm):
    if not 1920 <= len(pcm) <= 320000 or len(pcm) % 2:
        raise ValueError('Expected 60 ms to 10 s of PCM16')
    samples = array('h', pcm)
    if sys.byteorder != 'little':
        samples.byteswap()
    # Reduce level and soften the joins in the repeating fixture.
    for i, value in enumerate(samples):
        samples[i] = value * min(i, len(samples)-i-1, 160) // 640
    if sys.byteorder != 'little':
        samples.byteswap()
    size = 1920*FRAMES
    return (samples.tobytes() * (1 + size//len(pcm)))[:size]


def feedback_interval(sent, acknowledged):
    # Acknowledgments come every four output calls. Include in-flight packets.
    if not acknowledged and sent > 8:
        return .060
    return .045 if sent-acknowledged < 4 else .075 if sent-acknowledged > 7 else .060


class Replay:
    def __init__(self, pcm, text, *, short_warmup=False):
        self.short_warmup = short_warmup
        self.pcm = prepare(pcm)
        if not text.strip() or len(text.encode()) > 1024:
            raise ValueError('Invalid test subtitle')
        self.text = text

    async def respond(self, session):
        mode = MODES[session.request_id-1]
        clock = PlaybackClock('lead60' if mode == 'feedback' else mode)
        yield {'type': 'tts', 'state': 'start'}
        yield {'type': 'tts', 'state': 'sentence_start', 'text': self.text}
        loop = asyncio.get_running_loop()
        first = last = None
        largest = 0
        try:
            with OpusCodec() as codec:
                frames = 12 if self.short_warmup and session.request_id < 4 else FRAMES
                for pos in range(0, frames * 1920, 1920):
                    if session.windowed or mode == 'feedback':
                        await session.wait_for_space()
                    packet = codec.encode(self.pcm[pos:pos+1920])
                    now = loop.time()
                    if first is None:
                        first = now
                    if last is not None:
                        largest = max(largest, now-last)
                    last = now
                    session.sent += 1
                    yield clock.packet(packet)
                    if mode == 'feedback' and session.sent > 1:
                        clock.next_at += feedback_interval(session.sent, session.acknowledged)-.060
                    await clock.wait()
        finally:
            print(json.dumps(dict(mode=mode, rid=session.request_id, frames=session.sent,
                                  windowed=session.windowed, stalls=session.stalls,
                                  output_calls=session.acknowledged, max_gap_ms=round(largest*1000, 2),
                                  elapsed_ms=round(((last or 0)-(first or 0))*1000, 2))), flush=True)
        yield {'type': 'tts', 'state': 'stop'}


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('config', 'pcm', 'subtitle'):
        parser.add_argument('--'+arg, required=True, type=Path)
    parser.add_argument('--short-warmup', action='store_true',
                        help='Limit rounds 1–3 to 12 packets for isolated feedback trials')
    args = parser.parse_args()
    with args.pcm.open('rb') as audio, args.subtitle.open(encoding='utf-8') as text:
        source = Replay(audio.read(320001), text.read(1025), short_warmup=args.short_warmup)
    async with serve(Config.load(args.config), source, session_factory=ReplaySession):
        print('Offline replay ready', flush=True)
        await asyncio.sleep(900)


if __name__ == '__main__':
    asyncio.run(main())
