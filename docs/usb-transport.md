# USB transport experiment

[简体中文](usb-transport.zh-CN.md)

The opt-in USB firmware passed owner-operated recording, automatic submission, fixed replies, 60-second timeout/retry, long replies and interruption. **The device is back on normal Wi-Fi live conversation.** See [current validation status](validation-status.md) for evidence and remaining stability work.

ESP32-C3's [fixed USB Serial/JTAG interface](https://docs.espressif.com/projects/esp-idf/en/stable/esp32c3/api-guides/usb-serial-jtag-console.html) supports bidirectional CDC serial; it cannot become a standard USB sound card or network adapter. The bridge carries the existing JSON and binary Opus messages to the existing authenticated backend.

## Host bridge

Requires Linux/POSIX, the existing Python environment and a firmware implementing the [wire contract](superpowers/specs/2026-12-06-usb-transport-design.md). Stop every serial monitor first. Opening exclusively prevents subsequent opens; it does not evict processes which already hold the port. Explicit device selection is required. No reset/modem-control commands are issued; opening a serial device can still have device/driver-specific effects.

```sh
PYTHONPATH=backend python -m passport_assistant.usb_bridge \
  --port /dev/ttyACM0 --config "$CONFIG_ROOT/projects/ai-passport-assistant/server.toml"
```

This command does not start a backend. It uses its configured bind address (loopback for wildcard binds), token and port. TLS uses the configured certificate as the trust anchor and requires a matching certificate identity. No token is sent to the serial device. No automatic replay, transcript or audio persistence occurs. A fresh device hello explicitly creates a new backend session; a stopped bridge or host unplug still requires restarting the bridge.

Messages are limited to 4096 bytes, serial reads to 256 bytes, WebSocket receive queue high-water mark to 4 frames, and each send/write operation to 5 seconds. Partial writes are retried without duplicating bytes; disconnect, deadline or cancellation closes both directions and attempts to restore serial settings. Data corruption is checked with CRC32; CRC is not authentication. USB requires physical-access trust.

The bounded decoder discards boot noise and bad headers/checksums/UTF-8. Both ends discard pending partial framing after **6 seconds of total frame time**, checked on receive and idle polls. The deadline starts with the first retained possible prefix byte and does not extend when more fragments arrive; six seconds exceeds the device's 500 ms and host's 5-second frame-write limits. A caller clock rollback also discards pending framing. A damaged in-range length can still swallow valid frames received before expiry: those bytes are dropped, never replayed. A fresh prefix after expiry can recover without restarting the bridge; completed messages, session/link IDs and connection ownership are unchanged. There is no automatic reconnect or Wi-Fi failover. Application logs must not share the framed channel; noise recovery is not a log multiplexing design.

## Evidence

`tests/test_usb_transport.py` compares Python framing with the actual portable C++ header, including a 4096-byte payload, fragmented input, corruption, oversize/unknown headers and malformed UTF-8. `tests/test_usb_bridge.py` uses pseudoterminals and temporary local servers to verify bidirectional messages, existing backend request IDs, cancellation, stale audio isolation, subsequent reply, handshake failure, unplug, partial writes, serial and WebSocket backpressure deadlines, cancellation and settings restoration. No provider API or real device is used.

The standard Wi-Fi variant does not select the USB driver. The USB variant has a 6144-byte worker stack, fixed decoder/encoder buffers and 512-byte RX/TX rings, plus at most 8 queued messages/8192 aggregate bytes and one in-flight message. These are design budgets, not measured target peak heap or stack watermarks.

## Device experiment

Build `ai-passport-standalone-usb` with the canonical board build command and the existing `wn9s_nihaoxiaozhi` model. It is an explicit experimental build, not automatic USB/Wi-Fi failover. The console is disabled to keep logs out of the wire stream; the application does not start Wi-Fi, displays USB mode and omits Wi-Fi provisioning from its menu. Preserve partitions/NVS/CardID and follow the existing verified-backup/app-only installation process.

```sh
cd firmware
python scripts/build.py folotoy/ai-passport --name ai-passport-standalone-usb \
  --language en-US --wake-word wn9s_nihaoxiaozhi
```

The worker owns the driver until exit; main/audio tasks only enqueue. Partial writes have a 500 ms frame deadline. Closing a device link detaches callbacks without joining the worker, and a driver lease rejects overlapping opens until teardown finishes. Actual SDK-stub worker tests cover short writes, stalled host, queue limits, initialization/task failures and fast close/reopen. Both USB and ordinary Wi-Fi target build outcomes are recorded in the task's external validation artifacts.

Device messages use the 8-byte `UL2` session envelope described in the [device design](superpowers/specs/2026-12-06-usb-device-design.md); usable application payload is 4088 bytes. New link nonces reject retired downstream frames. The bridge replaces its backend session on a fresh hello and completes an in-flight frame before switching writers. Legacy unwrapped host-test messages remain supported by the bridge.

USB SOF only indicates host attachment, not an open bridge. Physical unplug is detected by the worker; closing only the computer program may be detected on the next bounded send or existing inactivity timeout. See the current validation status for bounded physical voice acceptance. Physical unplug/replug followed by restoring host access and restarting the bridge now has bounded owner acceptance below. Seamless reconnection, actual USB heap/stack and throughput still need measurement.

## Owner device installation record

Source c9f729e (ancestor of merged PR21) was installed at 0x10000 only. Fresh 8 MiB backup/readback and changed-app verification passed; bootloader, partition table, NVS and CardID were compared unchanged before boot. Assets were preserved. The previous application and its digest are retained for app-only restoration in private external records. USB tests used a temporary loopback fixed-reply server without paid providers. The temporary bridge and servers were stopped and the original live backend restored after testing.

The initial device-absence report came from the restricted execution namespace. A host-side read-only USB inventory found the expected serial device; chip/identity verification then passed. It was an observation error, not evidence that the badge was physically unplugged. The owner subsequently confirmed USB recording/reply, the 60-second limit and retry, interruption and a full subsequent long reply. A later recovery check below covers unplug/replug with explicit host intervention. No raw backup or identity value is published here.

## Partial-frame recovery check, 2026-12-06

The USB recovery application uses source `4a72e9d`, 2,176,544 bytes. A new full
8 MiB backup was readback-verified before application-only installation and
verification. Boot regions, partition table, NVS and CardID matched before boot;
assets were preserved. The live backend remained active; the experiment used a
separate loopback fixed-reply server without paid providers.

Before the first downstream message, the probe injected a header declaring
4,096 payload bytes without its body, waited 6.3 seconds, then sent a valid frame.
A subsequent hello, 156 upstream audio frames and listen stop were observed; the
owner confirmed recording, submission and the fixed spoken reply worked. This
is bounded evidence of a subsequent session completing after incomplete framing,
not seamless recovery of the same session or proof of the precise expiry instant.

The owner physically unplugged/replugged the device. The original bridge exited
on disconnect, then could not reopen the recreated serial node. After the owner
restored a temporary access ACL and the bridge was explicitly restarted, a fresh
hello and two completed mock replies were retained; the owner confirmed recording
and the fixed voice worked. This validates recovery with host intervention. The
probe's bridge restart supervisor is test-only, not product automatic reconnection. The
USB firmware does not fall back to Wi-Fi. Normal use should return to ordinary
Wi-Fi firmware; no extended reliability or power acceptance is inferred.

## Linux serial permissions after reconnect

In this device check, unplug/replug recreated the serial node as `root:dialout`
with mode `0660`; the current login had no access. The bridge stopped with
`PermissionError` and the badge kept showing Connecting. Restoring access and
restarting the bridge are host prerequisites, separate from firmware recovery.

Check permissions on the explicitly selected device. If an administrator chooses
a temporary ACL for a local test, use the correct verified port:

```sh
sudo setfacl -m "u:$(id -un):rw" /dev/ttyACM0
```

The administrator enters their password locally. Do not run the backend as root
or make the port world-writable. A device-specific ACL may disappear when the
node is recreated; reconnect does not guarantee access survives. Persistent
serial access should follow the host's existing device/group policy.
