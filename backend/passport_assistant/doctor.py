"""Read-only offline startup checks. Never reads provider configuration."""

import argparse
import asyncio
import importlib
import json
import os
from pathlib import Path
import ssl
import sys

from .config import Config


GUIDANCE = """Firmware selection (not detected from the device):
  ai-passport-local: button-operated Wi-Fi backend bring-up.
  ai-passport-standalone: standalone firmware UI; still needs the computer backend.
  ai-passport-standalone-wakenet: opt-in wake-word variant.
  ai-passport-standalone-usb: separate experimental USB firmware and bridge;
    this command starts only the backend, never the bridge.
See docs/standalone-firmware.md, docs/usb-transport.md and docs/recovery.md.
"""


def check_dependencies():
    """Check actual runtime imports and codec without network or audio devices."""
    try:
        if sys.version_info < (3, 12):
            raise RuntimeError
        for module in ('websockets.asyncio.server', 'httpx'):
            importlib.import_module(module)
        from .audio import OpusCodec
        with OpusCodec() as codec:
            codec.decode(codec.encode(bytes(1920)))
    except (ImportError, OSError, ValueError, RuntimeError, AttributeError):
        print('FAIL runtime: use Python 3.12+, install this package and system libopus; see docs/setup.md.')
        return False
    print('OK runtime imports and libopus encode/decode.')
    return True


def start_offline(config, audio):
    # Invoke the owning CLI with only its offline flags; no provider options pass through.
    from .__main__ import main as runtime_main
    previous = sys.argv
    try:
        sys.argv = ['passport_assistant', '--config', str(config), '--audio', str(audio)]
        asyncio.run(runtime_main())
    finally:
        sys.argv = previous


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, help='Existing private server.toml')
    parser.add_argument('--audio', type=Path, help='Existing raw mono PCM16 speech at 16 kHz')
    parser.add_argument('--start-offline', action='store_true', help='After checks, explicitly start the offline backend')
    parser.add_argument('--report', type=Path, help='Export fixed offline check statuses to a new JSON file')
    args = parser.parse_args(argv)
    checks = dict.fromkeys(('paths','configuration','audio','runtime'), 'not_run')

    def finish(valid):
        if args.report is not None:
            try:
                fd = os.open(args.report, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, 'w') as stream:
                    json.dump({'schema':1, 'overall':'pass' if valid else 'fail', 'checks':checks,
                               'provider_calls':False, 'device_probed':False, 'network_probed':False}, stream, indent=2)
                    stream.write('\n')
            except OSError:
                print('FAIL report: choose a new writable output file. Existing files are never replaced.')
                return 1
        return 0 if valid else 1
    print(GUIDANCE)
    paths = []
    for explicit, root_name, suffix in (
        (args.config, 'CONFIG_ROOT', 'projects/ai-passport-assistant/server.toml'),
        (args.audio, 'DATA_ROOT', 'ai-passport/fixtures/welcome-16k.pcm'),
    ):
        if explicit is not None:
            paths.append(explicit)
        else:
            root = os.environ.get(root_name)
            if not root or not Path(root).is_absolute():
                print(f'FAIL paths: set absolute {root_name} or pass the corresponding explicit path.')
                checks['paths'] = 'fail'
                return finish(False)
            paths.append(Path(root) / suffix)
    checks['paths'] = 'pass'
    config_path, audio_path = paths
    valid = True
    try:
        if not config_path.is_file():
            raise ValueError
        config = Config.load(config_path)
        if config.token == 'REPLACE_WITH_A_RANDOM_DEVICE_TOKEN':
            raise ValueError
        if config.tls_cert:
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.minimum_version = ssl.TLSVersion.TLSv1_2
            # An empty password prevents an interactive prompt for encrypted keys.
            tls.load_cert_chain(config.tls_cert, config.tls_key, password='')
        checks['configuration'] = 'pass'
        print('OK server configuration and configured TLS inputs (values hidden).')
        if config.host in ('127.0.0.1', '::1'):
            print('NOTE loopback binding: a Wi-Fi badge needs a reachable LAN bind address.')
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        checks['configuration'] = 'fail'
        print('FAIL configuration: check [server], IP, port, private token and any TLS files; see docs/setup.md. Values hidden.')
        valid = False
    try:
        if not audio_path.is_file():
            raise ValueError
        with audio_path.open('rb') as stream:
            size = os.fstat(stream.fileno()).st_size
            if not audio_path.is_file() or size == 0 or size % 2 or not stream.read(2):
                raise ValueError
        checks['audio'] = 'pass'
        print('OK nonempty PCM16 fixture; raw PCM cannot prove sample rate/channels. Require mono 16 kHz.')
    except (OSError, ValueError):
        checks['audio'] = 'fail'
        print('FAIL audio: supply a readable nonempty raw mono PCM16 file at 16 kHz with an even byte count; see docs/setup.md.')
        valid = False
    dependencies_ok = check_dependencies()
    checks['runtime'] = 'pass' if dependencies_ok else 'fail'
    valid = dependencies_ok and valid
    result = finish(valid)
    if result:
        return result
    print('Offline ready: replies are prerecorded; no model/provider request is enabled. No port or device was probed.')
    if args.start_offline:
        start_offline(config_path, audio_path)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass
