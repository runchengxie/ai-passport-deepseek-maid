"""Bench-only authenticated audio replay. No capture, cloud, notes or agent access."""
import argparse
import asyncio
from array import array
import json
from pathlib import Path
import secrets
import signal
import socket
import struct
import sys

from .audio import OpusCodec
from .config import Config
from .pacing import PlaybackClock
from .server import serve
from .session import ProtocolError, Session

FRAMES = 192
MODES = ('relative', 'deadline', 'lead60', 'feedback', 'deadline', 'deadline')


class LinkStats:
    """Sample only numeric Linux TCP_INFO counters on our authenticated socket."""

    def __init__(self, sock):
        self.sock = sock
        self.base = self.retransmits = self.max_rtt_us = None
        self.sample()

    def sample(self):
        if self.sock is None or sys.platform != 'linux' or not hasattr(socket, 'TCP_INFO'):
            return
        try:
            data = self.sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 104)
            # Linux uapi/linux/tcp.h: tcpi_rtt (smoothed) and tcpi_total_retrans.
            rtt, total = struct.unpack_from('=I28xI', data, 68)
            unacked, = struct.unpack_from('=I', data, 24)
        except (OSError, struct.error):
            return
        if self.base is None:
            self.base = total
        self.retransmits = (total - self.base) % (1 << 32)
        self.max_rtt_us = max(self.max_rtt_us or 0, rtt)
        return unacked


class CreditProbe:
    """Clock the host event loop independently of the replay sender."""
    period = .05

    def __init__(self, session, link):
        self.loop = asyncio.get_running_loop()
        self.session = session
        self.link = link
        self.lag_us = self.pending = self.clear = self.unknown = 0
        self.oldest_ms = self.blocked_frame = 0
        self._schedule()

    def _schedule(self):
        self.due = self.loop.time() + self.period
        self.timer = self.loop.call_at(self.due, self._sample)

    def _sample(self):
        now = self.loop.time()
        self.lag_us = max(self.lag_us, round((now-self.due)*1e6))
        s = self.session
        if s.windowed and s.sent - s.acknowledged >= 12:
            outstanding = self.link.sample()
            if outstanding is None:
                self.unknown += 1
            elif outstanding:
                self.pending += 1
            else:
                self.clear += 1
            if s.last_progress is not None:
                age = round((now-s.last_progress)*1000)
                if age > self.oldest_ms:
                    self.oldest_ms, self.blocked_frame = age, s.sent
        self._schedule()

    def finish(self):
        self.timer.cancel()
        return dict(loop_lag_us=self.lag_us, full_tcp_pending=self.pending,
                    full_tcp_clear=self.clear, full_tcp_unknown=self.unknown,
                    progress_age_ms=self.oldest_ms, full_at_frame=self.blocked_frame)


def attach_socket(session, transport):
    session.lab_socket = transport.get_extra_info('socket')


class ReplaySession(Session):
    lab_socket = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.sent = self.acknowledged = 0
        self.last_progress = None
        self.credit = asyncio.Event()
        self.windowed = False
        self.reported = False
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
        if msg.get('type') == 'lab_result':
            limits = dict(first_us=180000000, gap_us=180000000, wait_us=180000000,
                          target=6, packets=24, frames=FRAMES)
            if (not self.turn_ids or not self.windowed or self.state != 'idle' or self.reported
                    or type(rid) is not int or rid != self.request_id or rid == 5
                    or set(msg) != set(limits) | {'request_id', 'type'}
                    or any(type(msg[k]) is not int or not 0 <= msg[k] <= limit
                           for k, limit in limits.items())
                    or not 0 < frames <= self.sent):
                raise ProtocolError('Invalid playback result')
            self.reported = True
            print('device', json.dumps(dict(boot=self.trace_boot, rid=rid,
                                            **{k: msg[k] for k in limits})), flush=True)
            return []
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
                if frames > self.acknowledged:
                    self.acknowledged = frames
                    if self.last_progress is not None:
                        self.last_progress = asyncio.get_running_loop().time()
                    self.credit.set()
                return []
            raise ProtocolError('Invalid progress')
        if self.state != 'idle' or rid <= self.request_id:
            raise ProtocolError('Unexpected replay')
        self.reported = False
        self.windowed = bool(window)
        self.stalls = 0
        self.credit.clear()
        self.request_id = rid
        self.generation += 1
        self.sent = self.acknowledged = 0
        self.last_progress = None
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
    def __init__(self, pcm, text, *, short_warmup=False, reserve=False):
        if reserve and short_warmup:
            raise ValueError('Reserve trials require full rounds')
        self.reserve = reserve
        self.short_warmup = short_warmup
        self.pcm = prepare(pcm)
        if not text.strip() or len(text.encode()) > 1024:
            raise ValueError('Invalid test subtitle')
        self.text = text

    async def respond(self, session):
        mode = MODES[session.request_id-1]
        if self.reserve and session.windowed:
            mode = 'reserve' if session.request_id in (1, 3, 6) else 'deadline'
        clock = PlaybackClock('lead60' if mode == 'feedback' else mode)
        yield {'type': 'tts', 'state': 'start'}
        yield {'type': 'tts', 'state': 'sentence_start', 'text': self.text}
        loop = asyncio.get_running_loop()
        first = last = None
        largest = max_yield = max_credit = 0
        link = LinkStats(session.lab_socket)
        probe = CreditProbe(session, link)
        try:
            with OpusCodec() as codec:
                frames = 12 if self.short_warmup and session.request_id < 4 else FRAMES
                for pos in range(0, frames * 1920, 1920):
                    if session.windowed or mode == 'feedback':
                        start = loop.time()
                        try:
                            await session.wait_for_space()
                        finally:
                            max_credit = max(max_credit, loop.time() - start)
                    packet = codec.encode(self.pcm[pos:pos+1920])
                    now = loop.time()
                    if first is None:
                        session.last_progress = first = now
                    if last is not None:
                        largest = max(largest, now-last)
                    last = now
                    session.sent += 1
                    yield clock.packet(packet)
                    # The consumer adds framing and awaits ws.send before resuming here.
                    max_yield = max(max_yield, loop.time() - now)
                    link.sample()
                    if mode == 'feedback' and session.sent > 1:
                        clock.next_at += feedback_interval(session.sent, session.acknowledged)-.060
                    if mode == 'reserve':
                        # Refill at most twice real time. Outstanding includes packets in flight.
                        outstanding = session.sent - session.acknowledged
                        await asyncio.sleep(.030 if outstanding < 9 else .060)
                    else:
                        await clock.wait()
        finally:
            link.sample()
            print(json.dumps(dict(**probe.finish(), tcp_retransmits=link.retransmits, max_srtt_us=link.max_rtt_us,
                                  max_credit_us=round(max_credit*1e6), max_yield_us=round(max_yield*1e6),
                                  mode=mode, boot=session.trace_boot, rid=session.request_id, frames=session.sent,
                                  windowed=session.windowed, stalls=session.stalls,
                                  output_calls=session.acknowledged, max_gap_ms=round(largest*1000, 2),
                                  elapsed_ms=round(((last or 0)-(first or 0))*1000, 2))), flush=True)
        yield {'type': 'tts', 'state': 'stop'}


async def rust_bridge(executable, port, number, token, *, watch=False):
    process = await asyncio.create_subprocess_exec(
        str(executable.resolve(strict=True)), port, str(number), *(['--watch'] if watch else []),
        stdin=asyncio.subprocess.PIPE)
    try:
        await process.communicate(token.encode('ascii'))
        if process.returncode:
            raise RuntimeError('Rust USB bridge failed')
    finally:
        if process.returncode is None:
            try:
                process.terminate()
                await asyncio.wait_for(process.wait(), 3)
            except TimeoutError:
                process.kill()
                await process.wait()
            except ProcessLookupError:
                await process.wait()


async def usb_replay(port, source, passportd=None, *, watch=False):
    from .usb_bridge import bridge
    config = Config('127.0.0.1', 0, secrets.token_urlsafe(32))
    async with serve(config, source, session_factory=ReplaySession, on_transport=attach_socket) as server:
        number = server.sockets[0].getsockname()[1]
        if watch:
            if not passportd:
                raise ValueError('Watch requires the Rust bridge')
            loop = asyncio.get_running_loop()
            task = asyncio.current_task()
            loop.add_signal_handler(signal.SIGTERM, task.cancel, "SIGTERM")
            try:
                await rust_bridge(passportd, port, number, config.token, watch=True)
            except asyncio.CancelledError as exc:
                if exc.args != ('SIGTERM',):
                    raise
            finally:
                loop.remove_signal_handler(signal.SIGTERM)
            return
        async with asyncio.timeout(300):
            if passportd is not None:
                return await rust_bridge(passportd, port, number, config.token)
            await bridge(port, f'ws://127.0.0.1:{number}/xiaozhi/v1/', config.token)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    transport = parser.add_mutually_exclusive_group(required=True)
    transport.add_argument('--config', type=Path)
    transport.add_argument('--usb-port', help='Bridge a dedicated serial device to an ephemeral loopback server')
    for arg in ('pcm', 'subtitle'):
        parser.add_argument('--'+arg, required=True, type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--reserve', action='store_true',
                       help='Alternate bounded faster refill with deadline control rounds')
    modes.add_argument('--short-warmup', action='store_true',
                        help='Limit rounds 1–3 to 12 packets for isolated feedback trials')
    parser.add_argument('--passportd', type=Path, help='Explicit Rust lab bridge executable for --usb-port')
    parser.add_argument('--watch', action='store_true', help='Keep the offline Rust lab open until stopped')
    args = parser.parse_args()
    if args.watch and not args.passportd:
        parser.error('--watch requires --passportd')
    if args.passportd and not args.usb_port:
        parser.error('--passportd requires --usb-port')
    with args.pcm.open('rb') as audio, args.subtitle.open(encoding='utf-8') as text:
        source = Replay(audio.read(320001), text.read(1025), short_warmup=args.short_warmup,
                        reserve=args.reserve)
    if args.usb_port:
        return await usb_replay(args.usb_port, source, args.passportd, watch=args.watch)
    async with serve(Config.load(args.config), source, session_factory=ReplaySession,
                     on_transport=attach_socket):
        print('Offline replay ready', flush=True)
        await asyncio.sleep(900)


if __name__ == '__main__':
    asyncio.run(main())
