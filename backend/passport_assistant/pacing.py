"""Per-response 60 ms Opus clock. The normal backend retains relative sleeps."""
import asyncio
import os

FRAME = 0.060


class PlaybackClock:
    def __init__(self, mode=None):
        if mode is None:
            mode = os.getenv('PASSPORT_LAB_PACING')
        self.deadlines = mode in ('deadline', 'lead60')
        self.lead = FRAME if mode == 'lead60' else 0
        self.next_at = None

    def sent(self, now):
        # Allow a single extra packet at startup. After a stall, bound catch-up
        # to 2x realtime rather than flushing the entire accumulated debt.
        if self.next_at is None:
            self.next_at = now + FRAME - self.lead
        else:
            self.next_at = max(self.next_at + FRAME, now + FRAME / 2)

    def packet(self, encoded):
        if self.deadlines:
            self.sent(asyncio.get_running_loop().time())
        return encoded

    async def wait(self):
        delay = FRAME
        if self.deadlines:
            delay = max(0, self.next_at - asyncio.get_running_loop().time())
        await asyncio.sleep(delay)
