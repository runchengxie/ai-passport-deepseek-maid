"""Extract count and timing evidence from one C3 bench boot, excluding payloads."""
from pathlib import Path
import argparse
import json
import re


def summarize(lines):
    result = {}
    current = None
    last = 0
    for line in lines:
        if 'FAULT' in line or 'PassportFault' in line:
            raise ValueError('Device fault')
        match = re.search(r'(?:\((\d+)\)|^(\d+)) (Passport(?:Lab|Audio|Trace)):? (.*)', line)
        if not match:
            continue
        stamp = int(match[1] or match[2])
        if stamp < last - 1000:
            raise ValueError('Multiple boots')
        last = stamp
        data = dict(re.findall(r'(\w+)=(\w+)', match[4]))
        event = data.get('event')
        if event == 'decode_full':
            raise ValueError('Decoder queue overflow')
        if event == 'reply_start':
            current = int(data['rid'])
            if current in result or not 1 <= current <= 6:
                raise ValueError('Unexpected round')
            result[current] = dict(start_ms=stamp, pages=0)
        if current is None:
            continue
        row = result[current]
        if event == 'page':
            row['pages'] += 1
            row['page_bytes'] = row.get('page_bytes', 0) + int(data['bytes'])
        if event in ('reply_done', 'cancel_done', 'cancel_sent') and int(data['rid']) == current:
            row[event] = stamp
        if event in ('enqueue', 'decode') and int(data['id']) == current:
            row[event+'_frames'] = int(data['frames'])
            row[event+'_max_us'] = int(data['max_us'])
            if event == 'enqueue':
                row['peak_depth'] = int(data['peak'])
        if event == 'write_return' and int(data['playback_id']) == current:
            for key in ('frames', 'max_write_us', 'max_gap_us'):
                row[key] = int(data[key])
    complete = set(result) == set(range(1, 7))
    for rid, row in result.items():
        if rid == 5:
            complete &= ('cancel_sent' in row and 'cancel_done' in row and
                         row['cancel_done'] >= row['cancel_sent'] and 'reply_done' not in row)
        else:
            complete &= ('reply_done' in row and 'cancel_done' not in row and
                         all(row.get(key) == 192 for key in ('enqueue_frames', 'decode_frames', 'frames')))
    return dict(complete=complete, rounds=result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    with parser.parse_args().log.open(errors='replace') as stream:
        print(json.dumps(summarize(stream), indent=2))
