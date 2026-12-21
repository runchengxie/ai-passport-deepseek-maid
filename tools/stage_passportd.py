"""Stage a Linux user service for the offline lab. Never activate or replace a unit."""
import argparse
import os
from pathlib import Path
import shutil
import sys


def literal(value):
    if any(ord(c) < 32 for c in value):
        raise ValueError('Unexpected control character')
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%') + '"'


def stage(target, binary, port, pcm, subtitle):
    if any(ord(c) < 32 for c in str(target)):
        raise ValueError("Invalid target directory")
    if not all(path.is_absolute() for path in (target, binary, port, pcm, subtitle)):
        raise ValueError('Use absolute paths')
    if not all(path.is_file() for path in (binary, pcm, subtitle)) or not os.access(binary, os.X_OK):
        raise ValueError('Missing executable or fixture')
    target.mkdir(mode=0o700, parents=True)
    app = target/'passportd'
    shutil.copyfile(binary, app)
    app.chmod(0o700)
    modules = target/'passport_assistant'
    modules.mkdir(mode=0o700)
    root = Path(__file__).resolve().parents[1]/'backend'/'passport_assistant'
    for name in ('__init__', 'audio', 'config', 'diagnostics', 'endpointing', 'error_catalog',
                 'pacing', 'replay_lab', 'server', 'session', 'turn_protocol', 'usb_bridge',
                 'usb_wire', 'voices'):
        shutil.copyfile(root/(name+'.py'), modules/(name+'.py'))
    # Use the invoking virtual environment without resolving its interpreter symlink.
    args = [sys.executable, '-E', '-s', '-B', '-m', 'passport_assistant.replay_lab', '--watch', '--reserve',
            '--passportd', app, '--usb-port', port, '--pcm', pcm, '--subtitle', subtitle]
    unit = target/'passportd-lab.service'
    unit.write_text('''[Unit]
Description=AI Passport USB offline replay lab
StartLimitIntervalSec=60
StartLimitBurst=3

[Service]
Type=exec
UMask=0077
NoNewPrivileges=yes
Restart=on-failure
RestartSec=5
TimeoutStopSec=10
KillMode=mixed
WorkingDirectory={}
ExecStart=:{}

[Install]
WantedBy=default.target
'''.format(str(target).replace('%', '%%'), ' '.join(literal(str(a)) for a in args)))
    return unit


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('target', 'binary', 'port', 'pcm', 'subtitle'):
        parser.add_argument('--'+key, type=Path, required=True)
    print(stage(**vars(parser.parse_args())))
