# MOSS-Live speech check

[简体中文](moss-session.zh-CN.md)

The command below checks only the local file. Use the backend Python environment with libopus installed. Keep the owner's private TOML file outside Git (mode 0600), with a nonempty `api_key` under `[moss_live]`.

```sh
python -m tools.moss_session "$CONFIG_ROOT/projects/ai-passport-assistant/moss-live.toml"
```

Adding `--live` makes one real request. Check [pricing](https://platform.moss.cn/pricing) and the approved budget each time. The flag does not enforce a price. The [1.1 session](https://platform.moss.cn/docs/reference/moss-live/) requests server-managed playback timing without delegation, sends a fixed Mandarin sentence via `response.create`, converts received PCM16 to 60 ms Opus frames and decodes them in memory. It sends no microphone data, saves no recording and never starts the badge service. There is no automatic retry. A usage receipt only indicates that the server reported usage.

On 2026-12-14, one trial received the first audio 194 ms after the speech request, excluding connection and configuration. The 1,920 ms response yielded 32 frames. This measures first audio delivery for scripted speech. Conversation latency, interruption, speaker playback and DSH integration remain untested.
