"""Offline 10 ms RMS trigger with pre-roll and hangover. No model or microphone."""
import argparse
from array import array
import json
import random
from pathlib import Path
import sys


def windows(pcm, threshold, pre=30, hold=60):
    if not 1 <= threshold <= 32767 or not 0 <= pre <= 100 or not 0 <= hold <= 200:
        raise ValueError('Invalid gate')
    if len(pcm) % 320 or not pcm:
        raise ValueError('Expected whole 10 ms mono frames')
    samples = array('h', pcm)
    if sys.byteorder != 'little':
        samples.byteswap()
    count = len(pcm)//320
    spans = []
    for i in range(count):
        if sum(x*x for x in samples[i*160:(i+1)*160]) < 160*threshold**2:
            continue
        start, end = max(0, i-pre), min(count, i+1+hold)
        if spans and spans[-1][1] >= start:
            spans[-1][1] = end
        else:
            spans.append([start, end])
    return spans


def stress(pcm):
    """Match the lab's no-pre-roll gate, without running WakeNet or recording audio."""
    if not pcm or len(pcm) % 2 or len(pcm) > 320000:
        raise ValueError('Expected up to 10 s PCM16')
    samples = array('h', pcm + bytes(-len(pcm) % 320))
    if sys.byteorder != 'little':
        samples.byteswap()

    def trial(values):
        data = array('h', values)
        if sys.byteorder != 'little':
            data.byteswap()
        spans = windows(data.tobytes(), 250, pre=0, hold=60)
        return dict(frames=len(data)//160, retained=sum(b-a for a, b in spans),
                    first=spans[0][0] if spans else None)

    for divisor in (1, 4, 16, 64):
        yield dict(divisor=divisor, **trial(x//divisor for x in samples))
    for peak in (100, 300, 400, 450, 600):
        rng = random.Random(3)
        yield dict(noise_peak=peak, **trial(rng.randint(-peak, peak) for _ in range(160000)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', type=Path)
    parser.add_argument('--stress', action='store_true',
                        help='Run attenuation and deterministic noise checks for the C3 lab gate')
    args = parser.parse_args()
    with args.fixture.open('rb') as stream:
        data = stream.read(320001)
    if not data or len(data) % 2 or len(data) > 320000:
        raise ValueError('Expected up to 10 s PCM16')
    if args.stress:
        for result in stress(data):
            print(json.dumps(result))
        raise SystemExit(0)
    data = bytes(32000*3) + data + bytes(-len(data) % 320) + bytes(32000*3)
    for threshold in (100, 250, 450, 900):
        spans = windows(data, threshold)
        print(json.dumps(dict(threshold=threshold, frames=len(data)//320,
                              retained=sum(b-a for a,b in spans), spans=spans)))
