from .pacing import PlaybackClock
from .audio import OpusCodec
from .diagnostics import mark_stage


class Pipeline:
    def __init__(self, provider):
        self.provider = provider

    async def respond(self, session):
        if not session.audio:
            raise ValueError("No recording received")
        with OpusCodec() as codec:
            pcm = b"".join(codec.decode(packet) for packet in session.audio)
        session.audio.clear()
        mark_stage(session, "asr_start")
        text = await self.provider.transcribe(pcm, 16000)
        mark_stage(session, "asr_done")
        del pcm
        if not text.strip():
            raise ValueError("No speech recognized")
        text = text[:4000]
        yield {"type": "stt", "text": text}
        messages = (session.history + [{"role": "user", "content": text}])[-11:]
        answer = ""
        mark_stage(session, "llm_start")
        async for delta in self.provider.answer(messages):
            answer += delta
            if len(answer) > 1000:
                raise ValueError("Answer limit reached")
        mark_stage(session, "llm_done")
        if not answer.strip():
            raise ValueError("Empty answer")
        yield {"type": "tts", "state": "start"}
        yield {"type": "tts", "state": "sentence_start", "text": answer}
        buffer = bytearray()
        clock = PlaybackClock()
        frames = 0
        mark_stage(session, "synthesis_start")
        with OpusCodec() as codec:
            async for chunk in self.provider.synthesize(answer, 16000):
                if len(chunk) > 320000:
                    raise ValueError("Audio chunk limit reached")
                buffer.extend(chunk)
                while len(buffer) >= 1920:
                    frames += 1
                    if frames > 1000:
                        raise ValueError("Speech duration limit reached")
                    yield clock.packet(codec.encode(bytes(buffer[:1920])))
                    del buffer[:1920]
                    # Pace delivery so the C3 never accumulates a large audio queue.
                    await clock.wait()
            if len(buffer) % 2:
                raise ValueError("Unaligned PCM output")
            if buffer:
                yield clock.packet(codec.encode(bytes(buffer) + bytes(1920 - len(buffer))))
        mark_stage(session, "synthesis_done")
        session.history = (messages + [{"role": "assistant", "content": answer}])[-12:]
        yield {"type": "tts", "state": "stop"}
