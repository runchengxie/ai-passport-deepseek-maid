"""Offline playback pacing benchmark. No microphone, device or provider access."""
import asyncio
import json
import os
from unittest.mock import patch

from passport_assistant.realtime import playback


async def trial(mode, stall):
    loop = asyncio.get_running_loop()
    timestamps = []
    with patch.dict(os.environ, {'PASSPORT_LAB_PACING': mode}):
        async for event in playback(bytes(1920 * 50), 'test', 'test'):
            if isinstance(event, bytes):
                timestamps.append(loop.time())
                await asyncio.sleep(.15 if stall and len(timestamps) == 20 else .003)
    gaps = [b-a for a, b in zip(timestamps, timestamps[1:])]
    return dict(mode=mode, stall=stall, frames=len(timestamps),
                final_offset_ms=round(1000*(sum(gaps)-.06*len(gaps)), 2),
                max_gap_ms=round(max(gaps)*1000, 2),
                min_gap_ms=round(min(gaps)*1000, 2))


async def main():
    for stall in (False, True):
        for mode in ('relative', 'deadline', 'lead60'):
            print(json.dumps(await trial(mode, stall)), flush=True)


if __name__ == '__main__':
    asyncio.run(main())
