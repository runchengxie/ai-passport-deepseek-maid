"""Run the staged lab under a temporary directory, without installing a unit."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import pty
import shlex
import tempfile
import termios

from passport_assistant.session import AUDIO
from passport_assistant.turn_protocol import decode_audio
from passport_assistant.usb_wire import Decoder, encode, unwrap_link, wrap_link
from tools.passportd_recovery import wait_raw
from tools.stage_passportd import stage


async def probe(binary):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        audio = root/'sample.pcm'
        audio.write_bytes(bytes(1920))
        text = root/'fixture.txt'
        text.write_text('Fixture')
        master, slave = pty.openpty()
        child = None
        try:
            async with asyncio.timeout(15):
                os.set_blocking(master, False)
                original = termios.tcgetattr(slave)
                unit = stage(root/'service', binary, Path(os.ttyname(slave)), audio, text)
                command = unit.read_text().split('ExecStart=:', 1)[1].splitlines()[0]
                child = await asyncio.create_subprocess_exec(*shlex.split(command), cwd=unit.parent)
                await wait_raw(slave, original, True)
                decoder = Decoder()

                def send(**data):
                    wire = encode(wrap_link(json.dumps(data), 77))
                    if os.write(master, wire) != len(wire):
                        raise RuntimeError('Short PTY write')

                async def receive():
                    while True:
                        try:
                            chunk = os.read(master, 256)
                        except BlockingIOError:
                            await asyncio.sleep(.005)
                            continue
                        for raw in decoder.feed(chunk, int(asyncio.get_running_loop().time()*1000)):
                            link, msg = unwrap_link(raw)
                            if link != 77:
                                raise ValueError('Unexpected link')
                            yield msg

                send(type='hello', version=1, transport='websocket', audio_params=AUDIO,
                     features={'turn_ids': True})
                messages = receive()
                if json.loads(await anext(messages))['type'] != 'hello':
                    raise RuntimeError('Missing server handshake')
                send(type='lab_replay', request_id=1, frames=0, window=12)
                async for msg in messages:
                    if isinstance(msg, bytes):
                        if decode_audio(msg)[0] != 1:
                            raise ValueError('Unexpected turn')
                        break
                # Terminate during active playback, not at a convenient idle boundary.
                child.terminate()
                if await child.wait() or termios.tcgetattr(slave) != original:
                    raise RuntimeError('Staged service failed to release the TTY')
                return dict(handshake=True, audio=True, restored=True)
        finally:
            try:
                if child and child.returncode is None:
                    child.kill()
                    await child.wait()
            finally:
                os.close(master)
                os.close(slave)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    print(json.dumps(asyncio.run(probe(parser.parse_args().binary.resolve(strict=True)))))
