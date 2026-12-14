import json
import sys

import pytest

from tools import moss_session as moss


class Socket:
    def __init__(self, audio, **media):
        self.sent = []
        self.events = iter([
            dict(action="session_attached", data=dict(memory_scope="session", delegation="none")),
            dict(action="media.configured", data={
                "input_audio": moss.FORMAT, "output_audio": moss.FORMAT, "playback": "server", **media}),
            *audio,
        ])

    async def send(self, data):
        self.sent.append(json.loads(data))

    async def recv(self):
        if self.sent[-1]["action"] == "session.close":
            return '{"action":"session.closed","data":{"usage":{}}}'
        event = next(self.events)
        return event if isinstance(event, bytes) else json.dumps(event)


async def test_speech_only():
    ws = Socket([dict(action="response.audio.context"), bytes(640), bytes(1282),
                 dict(action="response.audio.done")])
    metrics = {}
    await moss.session(ws, metrics)
    assert [e["action"] for e in ws.sent] == [
        "attach_session", "media.configure", "response.create", "session.close"]
    assert ws.sent[0]["delegation"] == {"type": "none"}
    assert ws.sent[2]["response"] == {"speech": moss.SPEECH}
    assert metrics["stage"] == "complete" and metrics["usage_received"]
    assert metrics["opus_packets"] == 2 and metrics["audio_ms"] == 961/16


@pytest.mark.parametrize("media", [{"playback": "client"}, {"input_audio": {}},
                                   {"output_audio": dict(moss.FORMAT, sample_rate=48000)}])
async def test_wrong_media_stops_before_speech(media):
    ws = Socket([], **media)
    with pytest.raises(ValueError):
        await moss.session(ws, {})
    assert [e["action"] for e in ws.sent] == ["attach_session", "media.configure", "session.close"]


@pytest.mark.parametrize("frame", [b"x", bytes(320002), dict(action="error"),
                                   dict(action="response.audio.done")])
async def test_bad_audio_closes(frame):
    ws = Socket([frame])
    with pytest.raises(ValueError):
        await moss.session(ws, {})
    assert ws.sent[-1]["action"] == "session.close"


def test_private_config_only(tmp_path, monkeypatch, capsys):
    path = tmp_path / "test.toml"
    path.write_text('[moss_live]\napi_key="example-private"')
    monkeypatch.setattr(sys, "argv", ["probe", str(path)])
    path.chmod(0o644)
    assert moss.main() == 1
    path.chmod(0o600)
    assert moss.main() == 0
    path.write_text('[moss_live]\napi_key=""')
    assert moss.main() == 1
    out = capsys.readouterr()
    assert "config_only" in out.out and "example-private" not in out.out + out.err
