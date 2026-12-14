"""Compare fixed and firmware gates on the same input. Does not run WakeNet."""
import argparse
from array import array
import json
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory

from tools.wake_gate_probe import windows


def compare(pcm, binary):
    if not pcm or len(pcm) % 2 or len(pcm) > 320000:
        raise ValueError('Expected up to 10 s PCM16')
    clip = array('h', pcm + bytes(-len(pcm) % 320))
    if sys.byteorder != 'little':
        clip.byteswap()
    for peak, offset in ((0, 0), (0, 500), (450, 0)):
        rng = random.Random(3)
        noise = [offset + rng.randint(-peak, peak) for _ in range(32000 + len(clip))]
        for divisor in (0, 1, 16, 64):
            data = array('h', noise)
            if divisor:
                for i, sample in enumerate(clip, 32000):
                    data[i] = min(32767, max(-32768, noise[i] + sample // divisor))
            # Host C++ consumes native shorts. The fixed gate takes little-endian bytes.
            result = subprocess.run([str(binary)], input=data.tobytes(), capture_output=True,
                                    check=True, timeout=5).stdout
            if sys.byteorder != 'little':
                data.byteswap()
            spans = windows(data.tobytes(), 250, pre=0, hold=60)
            first = result[200:].find(b'1')
            yield dict(peak=peak, offset=offset, divisor=divisor, frames=len(clip)//160,
                       fixed=sum(max(0, b-max(200, a)) for a, b in spans),
                       adaptive=result[200:].count(b'1'), first=None if first < 0 else first)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', type=Path)
    args = parser.parse_args()
    with args.fixture.open('rb') as stream, TemporaryDirectory() as directory:
        binary = Path(directory)/'probe'
        root = Path(__file__).resolve().parents[1]
        subprocess.run(['g++', '-std=c++17', '-I', str(root/'firmware/main'),
                        str(root/'tools/lab_gate_probe.cc'), '-o', str(binary)], check=True)
        for row in compare(stream.read(320001), binary):
            print(json.dumps(row))
