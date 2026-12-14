"""Local synthetic MOSS-style PCM ↔ Rust UL2 gateway. No provider or hardware."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import pty
import secrets
import termios

from websockets.asyncio.server import serve

from passport_assistant.audio import OpusCodec
from passport_assistant.turn_protocol import decode_audio, encode_audio
from passport_assistant.usb_wire import Decoder, encode, unwrap_link, wrap_link
from tools.moss_playout_probe import Packetizer
from tools.passportd_recovery import wait_raw


async def gateway(binary):
    token = secrets.token_urlsafe(32)
    loop = asyncio.get_running_loop()
    result = loop.create_future()

    async def fixture(ws):
        try:
            if ws.request.headers.get('Authorization') != 'Bearer '+token:
                raise ValueError('Wrong bridge')
            if json.loads(await ws.recv()) != {'type': 'hello'}:
                raise ValueError('Missing hello')
            with OpusCodec() as codec:
                receipts = []
                for turn, played in [(1, 480), (2, 960)]:
                    rid, packet = decode_audio(await ws.recv())
                    if rid != turn:
                        raise ValueError('Wrong upstream turn')
                    pcm = codec.decode(packet)
                    ids = dict(run_id=f'run-{turn}', turn_id=str(turn))
                    stream = Packetizer(ids['run_id'], ids['turn_id'], codec)
                    # Echo a 60 ms input as three 20 ms, negotiated 16 kHz PCM16 chunks.
                    for index in range(3):
                        context = dict(action='response.audio.context',
                                       data=dict(**ids, chunk_id=str(index), duration_ms=20))
                        frames = stream.chunk(context, pcm[index*640:(index+1)*640])
                        for opus, _ in frames:
                            await ws.send(encode_audio(turn, opus))
                    tail, early = stream.finish(dict(action='response.audio.done', data=ids))
                    if tail or early:
                        raise ValueError('Premature receipt or unaligned audio')
                    position = json.loads(await ws.recv())
                    if position != dict(type='mock_playout', turn=turn, samples=played):
                        raise ValueError('Wrong virtual clock')
                    samples = position['samples']
                    receipts.append(stream.stop(samples) if turn == 1 else stream.progress(samples))
                result.set_result(receipts)
                await ws.wait_closed()
        except Exception as exc:
            if not result.done():
                result.set_exception(exc)

    async with serve(fixture, '127.0.0.1', 0, max_size=4096) as server, asyncio.timeout(15):
        master, slave = pty.openpty()
        child = None
        try:
            original = termios.tcgetattr(slave)
            os.set_blocking(master, False)
            child = await asyncio.create_subprocess_exec(
                str(binary), os.ttyname(slave), str(server.sockets[0].getsockname()[1]),
                stdin=asyncio.subprocess.PIPE)
            child.stdin.write(token.encode())
            child.stdin.close()
            await wait_raw(slave, original, True)

            def send(msg):
                data = encode(wrap_link(msg, 17))
                if os.write(master, data) != len(data):
                    raise RuntimeError('Short PTY write')

            send(json.dumps(dict(type='hello')))
            decoder = Decoder()
            with OpusCodec() as device:
                for turn, played in [(1, 480), (2, 960)]:
                    send(encode_audio(turn, device.encode(bytes(1920))))
                    incoming = []
                    while not incoming:
                        try:
                            incoming = decoder.feed(os.read(master, 256), int(loop.time()*1000))
                        except BlockingIOError:
                            await asyncio.sleep(.001)
                    link, msg = unwrap_link(incoming[0])
                    rid, opus = decode_audio(msg)
                    if len(incoming) != 1 or link != 17 or rid != turn or len(device.decode(opus)) != 1920:
                        raise RuntimeError('Bad downstream audio')
                    # Only this synthetic speaker knows the played position.
                    send(json.dumps(dict(type='mock_playout', turn=turn, samples=played)))
            stopped, completed = await result
            if ([e['action'] for e in stopped] != ['playback.chunk.completed', 'playback.stopped']
                    or stopped[-1]['played_audio_ms'] != 10
                    or [e['action'] for e in completed] != ['playback.chunk.completed']*3+['playback.completed']):
                raise RuntimeError('Unexpected receipt order')
            return dict(turns=2, interrupted_ms=30, unfinished_chunk_ms=10, completed=1)
        finally:
            try:
                if child and child.returncode is None:
                    child.terminate()
                    try:
                        await asyncio.wait_for(child.wait(), 3)
                    except TimeoutError:
                        child.kill()
                        await child.wait()
            finally:
                os.close(master)
                os.close(slave)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    print(json.dumps(asyncio.run(gateway(parser.parse_args().binary))))
