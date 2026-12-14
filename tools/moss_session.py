"""One opt-in MOSS-Live fixed speech trial. No microphone, files or task tools."""
import argparse
import asyncio
import json
import logging
import os
from pathlib import Path
import stat
import time
import tomllib

from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from passport_assistant.audio import OpusCodec

URL = "wss://api.mosi.cn/v1/realtime?model=moss-live-1.1"
FORMAT = dict(format="pcm16", sample_rate=16000, channels=1)
SPEECH = "你好，语音测试完成。"


def key_from(path):
    with path.open("rb") as source:
        info = os.fstat(source.fileno())
        if (path.is_symlink() or not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise ValueError("Private file required")
        key = tomllib.load(source)["moss_live"]["api_key"]
    if not isinstance(key, str) or not key or not all(33 <= ord(c) <= 126 for c in key):
        raise ValueError("Invalid key format")
    return key


async def send(ws, action, **fields):
    await ws.send(json.dumps(dict(action=action, **fields)))


async def expect(ws, action):
    for _ in range(128):
        raw = await ws.recv()
        if not isinstance(raw, str):
            raise ValueError("Unexpected binary")
        event = json.loads(raw)
        data = event.get("data") or {}
        name = event["action"]
        if name == "error" or name.endswith(".error") or data.get("error"):
            raise ValueError("Provider rejected request")
        if name == action:
            return data
        if name in ("session.closed", "response.audio.done", "response.audio.context"):
            raise ValueError("Unexpected event")
    raise ValueError("Event limit")


async def read_audio(ws, metrics):
    start = time.monotonic()
    await send(ws, "response.create", response={"speech": SPEECH})
    tail = b""
    samples = packets = 0
    with OpusCodec() as codec:
        for _ in range(512):
            raw = await ws.recv()
            if isinstance(raw, bytes):
                if not raw or len(raw) % 2 or samples + len(raw)//2 > 160000:
                    raise ValueError("Invalid PCM")
                if not samples:
                    metrics["first_pcm_ms"] = round((time.monotonic() - start)*1000)
                samples += len(raw)//2
                block = tail + raw
                end = len(block)//1920 * 1920
                for i in range(0, end, 1920):
                    codec.decode(codec.encode(block[i:i+1920]))
                    packets += 1
                tail = block[end:]
                continue
            event = json.loads(raw)
            name = event["action"]
            if name == "response.audio.done" and samples:
                if tail:
                    codec.decode(codec.encode(tail.ljust(1920, b"\0")))
                    packets += 1
                metrics.update(audio_ms=samples/16, opus_packets=packets)
                return
            if name in ("error", "session.closed", "response.audio.done", "response.ended") or name.endswith(".error"):
                raise ValueError("Speech failed")
    raise ValueError("Event limit")


async def session(ws, metrics):
    metrics["stage"] = "attach"
    await send(ws, "attach_session", memory_scope="session", delegation={"type": "none"})
    try:
        attached = await expect(ws, "session_attached")
        if attached.get("delegation") != "none" or attached.get("memory_scope") != "session":
            raise ValueError("Unexpected session")
        metrics["stage"] = "media"
        await send(ws, "media.configure", output_audio={"format": "pcm16", "sample_rate": 16000},
                   input_audio={"format": "pcm16"}, playback="server")
        media = await expect(ws, "media.configured")
        if media.get("playback") != "server" or any(
            media.get(side, {}).get(k) != v for side in ("input_audio", "output_audio")
            for k, v in FORMAT.items()
        ):
            raise ValueError("Unexpected media")
        metrics["stage"] = "speech"
        async with asyncio.timeout(12):
            await read_audio(ws, metrics)
        metrics["stage"] = "close"
    finally:
        async with asyncio.timeout(3):
            await send(ws, "session.close")
            closed = await expect(ws, "session.closed")
            metrics["usage_received"] = isinstance(closed.get("usage"), dict)
    metrics["stage"] = "complete"


class SingleConnection(connect):
    def process_redirect(self, exc):
        # Never forward authorization or start a second handshake.
        return exc


async def probe(key, metrics):
    metrics["stage"] = "connect"
    logger = logging.Logger("moss.session")
    logger.addHandler(logging.NullHandler())
    async with asyncio.timeout(25), SingleConnection(
        URL, additional_headers={"Authorization": "Bearer " + key},
        open_timeout=6, close_timeout=2, max_size=262144, max_queue=8,
        compression=None, logger=logger,
    ) as ws:
        await session(ws, metrics)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--live", action="store_true", help="Make one potentially billed request")
    args = parser.parse_args()
    metrics = {"stage": "config"}
    try:
        key = key_from(args.config)
        if args.live:
            asyncio.run(probe(key, metrics))
        else:
            metrics["stage"] = "config_only"
    except InvalidStatus as exc:
        metrics["http_status"] = exc.response.status_code
    except Exception as exc:
        metrics["failure"] = type(exc).__name__
    print(json.dumps(metrics))
    return int(metrics["stage"] not in ("complete", "config_only"))


if __name__ == "__main__":
    raise SystemExit(main())
