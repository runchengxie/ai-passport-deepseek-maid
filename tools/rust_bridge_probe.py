"""Linux-only isolated PTY comparison. No device, persistent token or provider."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import pty
import secrets
import sys
import termios
import time

from websockets.asyncio.server import serve
from passport_assistant.usb_wire import Decoder, encode, wrap_link, unwrap_link


async def probe(executable, count):
    token = secrets.token_urlsafe(32)
    received = []

    async def echo(ws):
        if ws.request.headers.get('Authorization') != 'Bearer '+token:
            await ws.close(1008)
            return
        async for item in ws:
            received.append(len(item))
            await ws.send(item)

    master, slave = pty.openpty()
    before = termios.tcgetattr(slave)
    os.set_blocking(master, False)
    decoder = Decoder()
    loop = asyncio.get_running_loop()

    async def transfer(data, expected):
        responses = []
        while data or len(responses) < len(expected):
            try:
                if data:
                    data = data[os.write(master, data):]
                else:
                    chunk = os.read(master, 256)
                    responses.extend(unwrap_link(m) for m in decoder.feed(chunk, int(loop.time()*1000)))
            except BlockingIOError:
                ready = loop.create_future()
                add, remove = ((loop.add_writer, loop.remove_writer) if data
                               else (loop.add_reader, loop.remove_reader))
                add(master, lambda: None if ready.done() else ready.set_result(None))
                try:
                    await ready
                finally:
                    remove(master)
        if responses != expected:
            raise ValueError('USB echo mismatch')

    def frame(item, link=17):
        return encode(wrap_link(item, link))

    try:
        async with serve(echo, '127.0.0.1', 0) as server, asyncio.timeout(30):
            number = str(server.sockets[0].getsockname()[1])
            command = [str(executable)] if executable else [
                sys.executable, '-c', 'import asyncio,sys;from passport_assistant.usb_bridge import bridge;'
                '\ntry: asyncio.run(bridge(sys.argv[1],"ws://127.0.0.1:"+sys.argv[2]+"/xiaozhi/v1/",sys.stdin.read()))\nexcept KeyboardInterrupt: pass']
            child = await asyncio.create_subprocess_exec(*command, os.ttyname(slave), number,
                                                        stdin=asyncio.subprocess.PIPE)
            try:
                child.stdin.write(token.encode())
                child.stdin.close()
                while termios.tcgetattr(slave) == before:
                    if child.returncode is not None:
                        raise RuntimeError('Bridge failed to start')
                    await asyncio.sleep(.005)
                hello = '{"type":"hello"}'
                broken = bytearray(frame('invalid'))
                broken[-1] ^= 1
                await transfer(b'boot'+broken+frame(hello), [(17, hello)])
                await transfer(frame('你好')+frame(bytes(4088)), [(17, '你好'), (17, bytes(4088))])
                await transfer(frame(hello, 33)+frame(b'stale')+frame(b'next', 33),
                               [(33, hello), (33, b'next')])
                if len(received) != 5:
                    raise ValueError('Stale or duplicate upload')
                proc = Path('/proc')/str(child.pid)

                def cpu():
                    return sum(map(int, (proc/'stat').read_text().split()[13:15]))/os.sysconf('SC_CLK_TCK')

                start = cpu()
                durations = []
                for index in range(count):
                    data = index.to_bytes(4, 'little') + bytes(156)
                    now = time.perf_counter_ns()
                    await transfer(frame(data, 33), [(33, data)])
                    durations.append((time.perf_counter_ns()-now)//1000)
                durations.sort()
                return dict(bridge='rust' if executable else 'python', packets=count,
                            cpu_ms=round(1000*(cpu()-start)), median_us=durations[count//2],
                            p95_us=durations[(count*95-1)//100],
                            rss_kib=int((proc/'statm').read_text().split()[1])*os.sysconf('SC_PAGE_SIZE')//1024)
            finally:
                if child.returncode is None:
                    child.send_signal(2)
                try:
                    await asyncio.wait_for(child.wait(), 4)
                except TimeoutError:
                    child.kill()
                    await child.wait()
                if termios.tcgetattr(slave) != before:
                    raise RuntimeError('TTY settings not restored')
    finally:
        os.close(master)
        os.close(slave)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('passportd', type=Path)
    parser.add_argument('--count', type=int, default=2000)
    args = parser.parse_args()
    if not 1 <= args.count <= 100000:
        parser.error('count must be between 1 and 100000')
    for binary in (None, args.passportd.resolve(strict=True)):
        print(json.dumps(asyncio.run(probe(binary, args.count))))
