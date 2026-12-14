"""Offline MOSS-Live PCM16/16k playback receipt model, with no transport or API key."""
from collections import deque


class Playout:
    def __init__(self, run, turn):
        if not all(isinstance(v, str) and 0 < len(v) <= 128 for v in (run, turn)):
            raise ValueError('Invalid media identity')
        self.ids = dict(run_id=run, turn_id=turn)
        self.pending = deque()
        self.samples = self.played = self.confirmed = 0
        self.done = self.closed = False

    def chunk(self, context, pcm):
        # In pure audio mode, context belongs to the following binary message.
        if (self.closed or self.done or not isinstance(context, dict)
                or not isinstance(context.get('data'), dict) or context.get('action') != 'response.audio.context'
                or not isinstance(pcm, bytes) or not pcm or len(pcm) % 2):
            raise ValueError('Invalid PCM chunk')
        data = context['data']
        chunk = data.get('chunk_id')
        if (any(data.get(k) != v for k, v in self.ids.items())
                or not isinstance(chunk, str) or not 1 <= len(chunk) <= 128
                or any(token == chunk for _, token in self.pending)):
            raise ValueError('Invalid context')
        end = self.samples + len(pcm)//2
        if len(self.pending) >= 128 or end - self.played > 160000:
            raise BufferError('Playback window full')
        self.pending.append((end, chunk))
        self.samples = end

    def progress(self, samples):
        # Only a real playout clock may call this in a live implementation.
        if self.closed or type(samples) is not int or not self.played <= samples <= self.samples:
            raise ValueError('Invalid playback position')
        self.played = samples
        result = []
        while self.pending and self.pending[0][0] <= samples:
            self.confirmed, token = self.pending.popleft()
            result.append(dict(action='playback.chunk.completed', chunk_id=token, **self.ids))
        if self.done and not self.pending:
            self.closed = True
            result.append(dict(action='playback.completed', **self.ids))
        return result

    def finish(self, event):
        if (self.closed or self.done or not isinstance(event, dict)
                or not isinstance(event.get('data'), dict) or event.get('action') != 'response.audio.done'
                or any(event['data'].get(k) != v for k, v in self.ids.items())):
            raise ValueError('Invalid audio completion')
        self.done = True
        return self.progress(self.played)

    def stop(self, samples):
        """After confirmed stop, report only the unfinished head chunk's offset."""
        receipts = self.progress(samples)
        if not self.closed:
            offset = samples - self.confirmed
            receipts.append(dict(action='playback.stopped', played_audio_ms=offset/16, **self.ids))
            self.cancel()
        return receipts

    def cancel(self):
        self.closed = True
        self.pending.clear()


class Packetizer:
    """Offline pure-audio input, explicitly negotiated 16 kHz mono PCM16 only."""

    def __init__(self, run, turn, codec):
        self.playout = Playout(run, turn)
        self.codec = codec
        self.tail = b''
        self.emitted = 0

    def _encode(self, pcm, valid):
        packet = self.codec.encode(pcm)
        self.emitted += valid
        return packet, valid

    def chunk(self, context, pcm):
        self.playout.chunk(context, pcm)
        data = self.tail + pcm
        end = len(data) // 1920 * 1920
        self.tail = data[end:]
        return [self._encode(data[i:i+1920], 960) for i in range(0, end, 1920)]

    def finish(self, event):
        receipts = self.playout.finish(event)
        tail, self.tail = self.tail, b''
        packets = [self._encode(tail.ljust(1920, b'\0'), len(tail)//2)] if tail else []
        return packets, receipts

    def progress(self, samples):
        if type(samples) is not int or samples > self.emitted:
            raise ValueError('Unsent audio')
        return self.playout.progress(samples)

    def stop(self, samples):
        if type(samples) is not int or samples > self.emitted:
            raise ValueError('Unsent audio')
        receipts = self.playout.stop(samples)
        self.tail = b''
        return receipts

    def cancel(self):
        self.tail = b''
        self.playout.cancel()


def simulate(data):
    """Loop through real Opus, advancing an ideal media clock after each decode."""
    from passport_assistant.audio import OpusCodec
    if not data or len(data) % 2 or len(data) > 320000:
        raise ValueError('Expected up to 10 seconds of mono PCM16')
    counts = dict(chunks=0, packets=0, samples=0, receipts=0, completed=0)
    with OpusCodec() as codec:
        bridge = Packetizer('fixture', 'one', codec)
        ids = bridge.playout.ids

        def collect(events):
            for event in events:
                key = 'completed' if event['action'] == 'playback.completed' else 'receipts'
                counts[key] += 1

        def decode(packets):
            for packet, valid in packets:
                codec.decode(packet)
                counts['packets'] += 1
                counts['samples'] += valid
                collect(bridge.progress(counts['samples']))

        for start in range(0, len(data), 640):
            context = dict(action='response.audio.context', data=dict(chunk_id=str(start), **ids))
            counts['chunks'] += 1
            decode(bridge.chunk(context, data[start:start+640]))
        packets, events = bridge.finish(dict(action='response.audio.done', data=ids))
        collect(events)
        decode(packets)
    return counts


if __name__ == '__main__':
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', type=Path)
    with parser.parse_args().fixture.open('rb') as stream:
        print(json.dumps(simulate(stream.read(320001))))
