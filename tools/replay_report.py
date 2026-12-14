"""Extract count and timing evidence from one C3 bench boot, excluding payloads."""
from pathlib import Path
import argparse
import json
import re


def join_timings(result, boot, server):
    if not boot:
        raise ValueError('No boot ID for matching')
    keys = ('tcp_retransmits', 'max_srtt_us', 'max_credit_us', 'max_yield_us', 'stalls', 'frames')
    optional = ('loop_lag_us', 'full_tcp_pending', 'full_tcp_clear', 'full_tcp_unknown',
                'progress_age_ms', 'full_at_frame')
    for line in server:
        if not line.startswith('{'):
            continue
        event = json.loads(line)
        if not isinstance(event, dict) or event.get('boot') != boot:
            continue
        rid = event.get('rid')
        if type(rid) is not int or rid not in result:
            raise ValueError('Unmatched round')
        if 'host' in result[rid]:
            raise ValueError('Duplicate host round')
        values = {}
        labels = keys + optional if any(k in event for k in optional) else keys
        for key in labels:
            value = event.get(key)
            if key not in event:
                raise ValueError('Incomplete host measurement')
            if value is None and key in ('tcp_retransmits', 'max_srtt_us'):
                values[key] = None
            elif type(value) is int and value >= 0:
                values[key] = value
            else:
                raise ValueError('Invalid host measurement')
        result[rid]['host'] = values
    if not result or any('host' not in row for row in result.values()):
        raise ValueError('Missing host round')


def links(lines):
    """Extract only setup counters, including boots that failed before round one."""
    records = []
    fields = {'link_failed': ('attempt', 'ms', 'native'), 'upgrade_ok': ('attempt', 'ms'),
              'hello_send_failed': (), 'hello_done': ('valid', 'ms')}
    for line in lines:
        match = re.search(r'PassportLab:? event=(\w+)(.*)', line)
        if not match or match[1] not in fields:
            continue
        data = dict(re.findall(r'(\w+)=(\w+)', match[2]))
        row = {key: int(data[key]) for key in fields[match[1]]}
        if match[1] == 'link_failed':
            error = data.get('error')
            row['error'] = error if error in ('timeout', 'connect_failed', 'protocol_error',
                                               'transmit_failed', 'dns_failed') else 'other'
        records.append(dict(event=match[1], **row))
    return records


def summarize(lines, server=None):
    boot = None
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
        if 'boot' in data:
            if boot is not None and boot != int(data['boot']):
                raise ValueError('Multiple boots')
            boot = int(data['boot'])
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
        if event == 'prefill' and int(data['id']) == current:
            row['prefill_packets'] = int(data['packets'])
            row['prefill_wait_us'] = int(data['wait_us'])
        if event == 'audio_write' and int(data['rid']) == current:
            row['first_write_ms'] = stamp - row['start_ms']
        if event == 'receive' and int(data['id']) == current:
            row['receive_frames'] = int(data['frames'])
            row['receive_gap_us'] = int(data['gap_us'])
            row['dispatch_us'] = int(data['dispatch_us'])
        if event == 'page':
            row['pages'] += 1
            row['page_bytes'] = row.get('page_bytes', 0) + int(data['bytes'])
            if 'cancel_done' in row:
                row['pages_after_cancel'] = row.get('pages_after_cancel', 0) + 1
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
    if server is not None:
        join_timings(result, boot, server)
    complete = set(result) == set(range(1, 7))
    for rid, row in result.items():
        if rid == 5:
            complete &= ('cancel_sent' in row and 'cancel_done' in row and
                         row['cancel_done'] >= row['cancel_sent'] and 'reply_done' not in row)
        else:
            if server is not None:
                complete &= row['host']['frames'] == row.get('receive_frames') == 192
            complete &= ('reply_done' in row and 'cancel_done' not in row and
                         all(row.get(key) == 192 for key in ('enqueue_frames', 'decode_frames', 'frames')))
    return dict(complete=complete, rounds=result)


def device_results(lines):
    """Compare sent packets with driver returns, without assuming cancelled audio drained."""
    boot = None
    sent, written = {}, {}
    full = (1, 2, 3, 4, 6)
    for line in lines:
        device = line.startswith('device ')
        if not device and not line.startswith('{'):
            continue
        event = json.loads(line[7:] if device else line)
        if not isinstance(event, dict):
            raise ValueError('Expected replay object')
        fields = ('first_us', 'gap_us', 'wait_us', 'target', 'packets') if device else ()
        if any(type(event.get(k)) is not int or event[k] < 0 for k in ('boot', 'rid', 'frames', *fields)):
            raise ValueError('Invalid replay measurement')
        rid = event['rid']
        if boot is None:
            boot = event['boot']
        if event['boot'] != boot or not 1 <= rid <= 6 or event['frames'] > 192:
            raise ValueError('Expected a single replay boot')
        if device:
            if rid not in full or rid in written:
                raise ValueError('Unexpected drain report')
            written[rid] = {k: event[k] for k in ('frames', *fields)}
        else:
            if rid in sent:
                raise ValueError('Duplicate sender report')
            sent[rid] = event['frames']
    rows = {rid: dict(sent=sent.get(rid), **written.get(rid, {})) for rid in full}
    return dict(full_replies=sum(row['sent'] == row.get('frames') == 192 for row in rows.values()),
                cancel_round_sent=sent.get(5), rounds=rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--device', action='store_true', help='Read one server log with drain reports')
    mode.add_argument('--server', type=Path)
    mode.add_argument('--link-only', action='store_true')
    args = parser.parse_args()
    with args.log.open(errors='replace') as stream:
        if args.device:
            report = device_results(stream)
        elif args.link_only:
            report = links(stream)
        elif args.server:
            with args.server.open(errors='replace') as server:
                report = summarize(stream, server)
        else:
            report = summarize(stream)
        print(json.dumps(report, indent=2))
