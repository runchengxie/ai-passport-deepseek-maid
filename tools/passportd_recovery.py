"""Exercise one resident Rust process across synthetic USB and WebSocket loss."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import pty
import secrets
import tempfile
import termios

from websockets.asyncio.server import serve

from passport_assistant.usb_wire import Decoder, encode, wrap_link, unwrap_link


async def wait_raw(fd, original, raw):
    while (termios.tcgetattr(fd) != original) != raw:
        await asyncio.sleep(.01)


async def recover(binary):
    token = secrets.token_urlsafe(32)
    uploads = []
    hello = '{"type":"hello"}'

    async def echo(ws):
        if ws.request.headers.get('Authorization') != 'Bearer '+token:
            return
        async for msg in ws:
            uploads.append(msg)
            if msg == b'close':
                await ws.close()
                return
            await ws.send(msg)

    def frame(msg, link):
        return encode(wrap_link(msg, link))

    async def exchange(master, link, stale):
        wire = frame(b'obsolete', stale) + frame(hello, link) + frame(b'live', link)
        if os.write(master, wire) != len(wire):
            raise RuntimeError('Short fixture write')
        decoder = Decoder()
        got = []
        while len(got) < 2:
            try:
                data = os.read(master, 256)
            except BlockingIOError:
                await asyncio.sleep(.005)
                continue
            got.extend(unwrap_link(item) for item in decoder.feed(data, 0))
        if got != [(link, hello), (link, b'live')]:
            raise ValueError('Cross-session replay')

    async with asyncio.timeout(20), serve(echo, '127.0.0.1', 0) as server:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'serial'
            child = await asyncio.create_subprocess_exec(
                str(binary), str(path), str(server.sockets[0].getsockname()[1]), '--watch',
                stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            child.stdin.write(token.encode())
            child.stdin.close()
            try:
                # First try a missing device. Later replace its node, without changing the path.
                if not (await child.stderr.readline()).startswith(b'passportd event=retry'):
                    raise RuntimeError('No startup retry')
                for index in (1, 2):
                    master, slave = pty.openpty()
                    try:
                        os.set_blocking(master, False)
                        original = termios.tcgetattr(slave)
                        path.symlink_to(os.ttyname(slave))
                        await wait_raw(slave, original, True)
                        await exchange(master, index, index-1 or 7)
                        if index == 1:
                            os.write(master, frame(b'partial', 1)[:13])
                            path.unlink()
                        else:
                            os.write(master, frame(b'close', 2))
                            await wait_raw(slave, original, False)
                            await wait_raw(slave, original, True)
                            await exchange(master, 3, 2)
                            child.terminate()
                            if await child.wait() or termios.tcgetattr(slave) != original:
                                raise RuntimeError('Shutdown did not restore port')
                    finally:
                        os.close(master)
                        os.close(slave)
            finally:
                if child.returncode is None:
                    child.kill()
                    await child.wait()
            if uploads != [hello, b'live', hello, b'live', b'close', hello, b'live']:
                raise RuntimeError('Unexpected upload')
            return dict(sessions=3, device_replacements=1, backend_closures=1, stale_uploads=0)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    print(json.dumps(asyncio.run(recover(parser.parse_args().binary))))
