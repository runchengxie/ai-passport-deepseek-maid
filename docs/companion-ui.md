# Whale companion and voice settings

[中文](companion-ui.zh-CN.md)

Operation details: [reply review and troubleshooting](voice-ux.md).

The companion uses the actual blue-haired whale-maid artwork from the reference project, not the earlier simplified pixel draft. The user explicitly selected fidelity to [deepseek_in_esp32s3](https://github.com/Oliver649453661/deepseek_in_esp32s3), pinned at `0d14e6039c5f1ed497eddd212092ac4ed745799f`. The selected idle, cube/thinking, happy/reply and alert clips originate in [PC2005-cloud/dsh-pet](https://github.com/PC2005-cloud/dsh-pet); exact Git blob hashes are pinned in `firmware/main/local_terminal/assets/sources.json`.

The artwork is CC BY-NC-SA 4.0, separately from program code. Retain attribution to the original character creator @上善无形, whale-maid designer @ZipZipPipe and animation project PC2005-cloud/dsh-pet. The full attribution notice is beside the source manifest and accompanies generated releases. Converted assets are for personal noncommercial use.

## Interface

Network and battery indicators remain at the top. The middle shows the character at 1.5× the 96×112 frame size; the lower area contains only one current-conversation panel. Permanent character captions and operation hints are removed. Volume appears briefly in the top notification only when adjusted. The top status shows recording elapsed time toward 60 seconds; still press OK manually to submit before the deadline. Thinking/reply/error select corresponding animations; they indicate state, without claiming phoneme-level lip synchronization.

Long-press OK at idle to open settings. UP/DOWN choose an item; OK changes language, cycles voice or delivery style, opens Wi-Fi setup, or returns. Voice IDs and styles are persisted in terminal NVS and sent only at the next manual listen.start. Keys outside settings retain recording/submission/cancellation and volume behavior. English remains default; Chinese is selectable. Human-readable backend errors follow the selected locale, while protocol identifiers remain stable.

Voice identifiers are `marin`, `coral`, `shimmer`, `cedar`, `alloy`, `ash`, `ballad`, `echo`, `sage`, and `verse`. Delivery choices are natural, bright and soft. Bright/soft add descriptive adult feminine delivery instructions; they do not guarantee a particular perceived age, pitch or gender. A new immutable provider configuration is used per turn. No custom-voice cloning is implemented. Current official reference: [Realtime voice options](https://developers.openai.com/api/docs/guides/realtime-conversations#voice-options).

## Reproduce the asset build

Download only the four documented source clips to an external source-data directory, checking each file against the pinned Git blob hash; do not execute source-project plugin code. The converter uses system ffmpeg with libvpx-vp9 and libx264:

Save the pinned upstream files under these local names; compare each renamed file with its manifest Git blob hash using `git hash-object` (not a raw SHA1 checksum):

| Manifest `webm.path` | Local converter filename |
|---|---|
| `dsh-pet/assets/webm/待机呼吸休闲.webm` | `idle.webm` |
| `dsh-pet/assets/webm/原地专心玩魔方.webm` | `cube.webm` |
| `dsh-pet/assets/webm/点击回应-开心跃动.webm` | `happy.webm` |
| `dsh-pet/assets/webm/被吓一跳.webm` | `alert.webm` |

```sh
python tools/build_companion_assets.py --source "$DATA_ROOT/ai-passport/source/whale" --output "$DATA_ROOT/ai-passport/assets/whale"
python tools/build_firmware.py --output "$DATA_ROOT/ai-passport/builds/whale-release" --companion-pack "$DATA_ROOT/ai-passport/assets/whale/whale.pack"
```

Each clip preserves the common camera and full ten-second sequence at five frames per second. The WHALE02 pack preserves the original full alpha channel, including soft edges, as separate bounded RGB565 and A8 streams. No flat background is baked into frames. The scene uses one neutral light background. Saved brightness above 65% is reduced to 65%; lower settings and Sage selection are preserved. The pack has four clips/200 frames and is about 2.61 MB. A custom bounded RLE reader uses one 32,256-byte RGB565/A8 frame buffer and 256 bytes of streaming read scratch, rather than a full GIF decoder or an entire clip in RAM. The frame pack begins 2 MiB into the existing assets partition; the build refuses base-asset overlap or partition overflow. Current combined assets are about 4.71 MB, within the unchanged 0x4a0000 partition. App and identity partition offsets remain unchanged.

If animation resources or memory are unavailable, the scene disables animation and leaves voice operation available. Actual rendering, memory headroom during audio, menu persistence and selected-voice playback must be checked on the device; host tests and compilation do not establish physical acceptance. WHALE02 firmware and its matching alpha pack must be installed together; WHALE01 resources are rejected safely. The old draft preview is retained only as design history, never as the selected final artwork.

## Display lifecycle and selected default

The scene must attach in `LocalDisplay::SetupUI()` after `SpiLcdDisplay::SetupUI()` creates the real widget parents. Board construction initializes drivers, not the deferred UI. An earlier installation attached the scene before this lifecycle point and showed no character; a regression test now compiles the actual setup override and checks attachment order/idempotence. New terminal settings default to Sage with bright delivery at the user’s explicit request; existing saved menu choices remain preserved.
