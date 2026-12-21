# Replies, review and troubleshooting

[简体中文](voice-ux.zh-CN.md)

Use matching firmware and backend builds for these features. See [validation status](validation-status.md) for installed-device evidence.

- Text-answer mode normally asks for one or two short sentences, up to 40 Chinese characters. Ask explicitly for an explanation, story or steps to allow up to 80. This is a model instruction, not a guaranteed character count. Token and speech-duration limits are unchanged; very long requests still need shorter parts. Direct audio-only Realtime retains its existing short-answer policy.
- After a reply finishes, hold OK to open Settings and choose **Review reply**. UP/DOWN changes static pages; OK returns to Settings. The existing volume and max/mute gestures outside settings are unchanged.
- Review holds only this turn's reply, up to 1 KiB, in RAM. Starting another recording clears it. Longer text is cut at a UTF-8 boundary and marked truncated. This is not conversation history; a failed next turn shows no reply for that turn. The bounded lifetime also prevents reuse of text after the device's dynamic glyph storage changes.
- Wi-Fi disconnects and computer-backend disconnects have different local messages. Model timeout, unavailable/busy service and rejected requests use separate fixed messages. A rejection does not prove which setting is wrong: check API configuration/quota on the computer. Unknown failures remain generic; raw provider exceptions are never displayed.

## Export offline checks

Choose a new report file under your external data directory:

```sh
PYTHONPATH=backend python -m passport_assistant.doctor \
  --report "$DATA_ROOT/ai-passport/experiments/doctor-check.json"
```

This checks paths, server configuration/TLS inputs, the prerecorded fixture, runtime imports and local Opus encode/decode. The JSON contains only fixed check statuses and explicit no-probe/no-provider flags, including failures and checks not run. It omits paths, hosts, tokens, voice IDs and speech. Existing files are never replaced. It does not test LAN reachability, the device, a model API or microphone quality. `--start-offline` remains a separate explicit action; report export completes first.

## Stability scope

The earlier eight-hour ordinary-firmware capture failed. The later finite LIGHT diagnostic checkpoint and owner-operated turns are useful evidence, not a permanent fix or an eight-hour pass. See [runtime stability](runtime-stability.md) and [refactoring decisions](runtime-refactoring.md). Do not infer power or battery life from CPU samples.
