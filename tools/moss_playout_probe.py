"""Offline MOSS-Live PCM16/16k playback receipt model, with no transport or API key."""
from collections import deque


class Playout:
    def __init__(self, run, turn):
        if not all(isinstance(v, str) and 0 < len(v) <= 128 for v in (run, turn)):
            raise ValueError('Invalid media identity')
        self.ids = dict(run_id=run, turn_id=turn)
        self.pending = deque()
        self.samples = self.played = 0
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
            _, token = self.pending.popleft()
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

    def cancel(self):
        self.closed = True
        self.pending.clear()
