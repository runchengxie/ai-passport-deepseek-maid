"""Export only fixed diagnostic stage counts; markers do not prove check completion."""
import argparse
import json
from pathlib import Path
import re

STAGES = {
    400: 'monitor_periodic',
    **dict(enumerate(('capture_before_disable', 'capture_after_disable',
                     'capture_before_release', 'capture_after_release',
                     'capture_before_reset', 'capture_after_reset'), 100)),
    **dict(enumerate(('audio_before_reset', 'audio_after_reset', 'audio_before_send',
                     'audio_after_send', 'audio_before_enable', 'audio_after_enable',
                     'audio_before_clear', 'audio_after_clear', 'audio_before_status',
                     'audio_after_status', 'audio_before_emotion', 'audio_after_emotion'), 200)),
    **dict(enumerate(('model_before_init', 'model_after_init', 'wakenet_before_create',
                     'wakenet_after_create', 'wakenet_before_destroy',
                     'wakenet_after_destroy', 'model_before_deinit', 'model_after_deinit'), 300)),
}
MARKER = re.compile(r'PassportHeap stage=(\d{3}) label=([a-z_]{1,32})')
ANSI = re.compile(r'\x1b\[[0-9;]*m')
MAX_LINE = 512


def analyze(lines):
    counts = {}
    last = None
    malformed = ignored = failures = 0
    headers = dict.fromkeys(('panic', 'corrupt_heap', 'rom_boot'), 0)
    for raw in lines:
        if len(raw) > MAX_LINE:
            if 'PassportHeap' in raw[:MAX_LINE]:
                malformed += 1
            else:
                ignored += 1
            continue
        line = ANSI.sub('', raw).rstrip('\r\n')
        match = MARKER.fullmatch(line)
        if match and STAGES.get(int(match[1])) == match[2]:
            last = f'{int(match[1])}:{match[2]}'
            counts[last] = counts.get(last, 0) + 1
        elif 'PassportHeap' in line:
            malformed += 1
        elif line.startswith("Guru Meditation Error: Core  0 panic'ed ("):
            headers['panic'] += 1
        elif line.startswith('CORRUPT HEAP:'):
            headers['corrupt_heap'] += 1
        elif re.fullmatch(r'ESP-ROM:esp32c3-[a-zA-Z0-9-]{1,64}', line):
            headers['rom_boot'] += 1
        elif line == 'Local heap integrity check failed':
            failures += 1
        else:
            ignored += 1
    return {
        'schema': 2, 'fault_headers': headers, 'stability_accepted': False, 'marker_count': sum(counts.values()), 'stage_entries': counts,
        'last_entered_stage': last, 'integrity_abort_messages': failures,
        'malformed_markers': malformed, 'ignored_lines': ignored,
        'completed_checks': None, 'corrupting_writer_identified': False,
        'limitations': [
            'Markers are printed before checking; entries are not completed checks.',
            'Concurrent task markers may interleave; adjacency does not identify a passing check.',
            'The last retained stage is not necessarily the failing check or corrupting writer.',
            'Only exact retained abort-detail lines are counted; zero is not proof of integrity.',
            'No uptime, reboot-free interval or hardware acceptance is inferred.',
            'Header counts are retained text observations, not authenticated crash or reset counts.',
        ],
    }


def bounded_lines(path):
    with path.open(errors='replace') as stream:
        while chunk := stream.readline(MAX_LINE + 1):
            if len(chunk) > MAX_LINE and not chunk.endswith('\n'):
                while tail := stream.readline(MAX_LINE + 1):
                    if tail.endswith('\n'):
                        break
            yield chunk


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = analyze(bounded_lines(args.log))
    with args.output.open('x') as stream:
        stream.write(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
