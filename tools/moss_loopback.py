"""Local-only MOSS audio framing exercise. No provider, microphone or API key."""
import asyncio
import json

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from passport_assistant.audio import OpusCodec
from tools.moss_playout_probe import Packetizer


async def consume(ws, run, turn):
    """Model an already negotiated PCM16/16k output stream on an ideal clock."""
    played = packets = 0
    with OpusCodec() as codec:
        stream = Packetizer(run, turn, codec)
        try:
            while True:
                raw = await ws.recv()
                if not isinstance(raw, str):
                    raise ValueError('Missing audio context')
                event = json.loads(raw)
                if not isinstance(event, dict):
                    raise ValueError('Expected event')
                if event.get('action') == 'response.audio.context':
                    frames = stream.chunk(event, await ws.recv())
                    receipts = []
                elif event.get('action') == 'response.audio.done':
                    frames, receipts = stream.finish(event)
                else:
                    raise ValueError('Unsupported mock event')
                for packet, valid in frames:
                    codec.decode(packet)
                    packets += 1
                    played += valid
                    receipts.extend(stream.progress(played))
                for receipt in receipts:
                    await ws.send(json.dumps(receipt))
                if stream.playout.closed:
                    return dict(packets=packets, samples=played)
        finally:
            stream.cancel()


async def exercise():
    # A simulated drop leaves an unpaired context. The second run must start clean.
    results = asyncio.Queue(maxsize=2)

    async def fixture(ws):
        run = ws.request.path.lstrip('/')
        ids = dict(run_id=run, turn_id='one')
        try:
            for i in range(10):
                await ws.send(json.dumps(dict(action='response.audio.context',
                                              data=dict(chunk_id=str(i), **ids))))
                if run == 'drop' and i == 1:
                    await ws.close()
                    return
                await ws.send(bytes(640 if i < 9 else 82))
            await ws.send(json.dumps(dict(action='response.audio.done', data=ids)))
            for i in range(10):
                expected = dict(action='playback.chunk.completed', chunk_id=str(i), **ids)
                if json.loads(await ws.recv()) != expected:
                    raise ValueError('Wrong chunk receipt')
            if json.loads(await ws.recv()) != dict(action='playback.completed', **ids):
                raise ValueError('Wrong completion receipt')
            results.put_nowait(10)
        except Exception as exc:
            results.put_nowait(exc)

    async with asyncio.timeout(10), serve(fixture, '127.0.0.1', 0, max_size=4096) as server:
        url = f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}'
        async with connect(url+'/drop', proxy=None, max_size=4096) as ws:
            try:
                await consume(ws, 'drop', 'one')
            except ConnectionClosed:
                pass
            else:
                raise ValueError('Expected interruption')
        async with connect(url+'/fresh', proxy=None, max_size=4096) as ws:
            result = await consume(ws, 'fresh', 'one')
            receipts = await results.get()
            if isinstance(receipts, Exception):
                raise receipts
            return dict(result, receipts=receipts, completed=1, interrupted=1)


if __name__ == '__main__':
    print(json.dumps(asyncio.run(exercise())))
