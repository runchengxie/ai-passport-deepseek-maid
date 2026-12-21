"""Estimate dirty regions and reversible temporal storage on the real WHALE02 pack."""
import hashlib
import json
import sys
import zlib
from pathlib import Path

from tools.row_compression_probe import MAX_PACK_BYTES, read_pack


def dirty(a, b, w, h, tile=8):
    # Compare both RGB565 and alpha. Include pixels that become transparent.
    n = w * h
    changed = [i for i in range(n) if a[2*i:2*i+2] != b[2*i:2*i+2]
               or a[2*n+i] != b[2*n+i]]
    if not changed:
        return (0, 0, 0)
    xs, ys = [i % w for i in changed], [i // w for i in changed]
    tiles = {(x // tile, y // tile) for x, y in zip(xs, ys)}
    area = sum(min(tile, w-x*tile) * min(tile, h-y*tile) for x, y in tiles)
    return len(changed), (max(xs)-min(xs)+1)*(max(ys)-min(ys)+1), area


def scale(frame, w, h):
    # Nearest-neighbour size reference only, not LVGL's antialiased output.
    indices = [y*2//3*w + x*2//3 for y in range(h*3//2) for x in range(w*3//2)]
    return (b''.join(frame[2*i:2*i+2] for i in indices)
            + bytes(frame[2*w*h+i] for i in indices))


def xor(a, b):
    return bytes(x ^ y for x, y in zip(a, b, strict=True))


def measure(data):
    w, h, frames = read_pack(data)
    count = len(frames) // 4
    result = dict(sha256=hashlib.sha256(data).hexdigest(), pack_bytes=len(data),
                  frames=len(frames), clips=[], reuse=[])
    for start in range(0, len(frames), count):
        clip = frames[start:start+count]
        areas = [dirty(clip[i-1], f, w, h) for i, f in enumerate(clip)]
        # Include loop closure. A small changed area need not be imperceptible.
        result['reuse'].append(dict(identical=sum(a == 0 for a, _, _ in areas),
                                    below_one_percent=sum(a*100 < w*h for a, _, _ in areas)))
        result['clips'].append([round(sum(col)*100/(w*h*count), 2) for col in zip(*areas)])
    for name, source in [('native', frames), ('nearest', [scale(f, w, h) for f in frames])]:
        sizes = [32 + 8*len(frames)] * 2
        previous = None
        for i, frame in enumerate(source):
            full = zlib.compress(frame, 1)
            sizes[0] += len(full)
            key = i % count % 10 == 0
            encoded = full if key else zlib.compress(xor(frame, previous), 1)
            decoded = zlib.decompress(encoded)
            previous = decoded if key else xor(decoded, previous)
            if previous != frame:
                raise ValueError('Delta reconstruction mismatch')
            sizes[1] += len(encoded)
        result[name] = dict(full_bytes=sizes[0], xor_key10_bytes=sizes[1])
    return result


if __name__ == '__main__':
    with Path(sys.argv[1]).open('rb') as stream:
        print(json.dumps(measure(stream.read(MAX_PACK_BYTES+1)), indent=2))
