"""Filter offline job snapshots into fixed-slot desk events. No agent or device I/O."""
import json
import sys

STATES = ('running', 'waiting', 'done', 'failed')


def project(snapshot):
    if not isinstance(snapshot, dict) or set(snapshot) != {'source', 'slot', 'revision', 'state'}:
        raise ValueError('Unexpected fields')
    source, slot = snapshot['source'], snapshot['slot']
    state, revision = snapshot['state'], snapshot['revision']
    if (type(slot) is not int or not 0 <= slot < 4 or
            source != ('codex' if slot < 2 else 'hermes') or state not in STATES or
            type(revision) is not int or not 1 <= revision <= 0xffffffff):
        raise ValueError('Invalid status')
    return slot, revision, STATES.index(state)


def cards(snapshots):
    """Render a bounded, read-only bench subtitle from curated status records."""
    slots = [None] * 4
    for n, snapshot in enumerate(snapshots):
        if n >= 256:
            raise ValueError('Too many snapshots')
        slot, revision, state = project(snapshot)
        if slots[slot] is None or revision > slots[slot][0]:
            slots[slot] = revision, state
    if not any(slots):
        raise ValueError('No snapshots')
    return ' '.join(f'{"Codex" if i < 2 else "Hermes"} {i%2+1} {STATES[row[1]]}.'
                    for i, row in enumerate(slots) if row)


def records(stream):
    while line := stream.readline(513):
        if len(line) > 512:
            raise ValueError
        yield json.loads(line)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cards', action='store_true', help='Print a single English lab subtitle')
    args = parser.parse_args()
    try:
        snapshots = records(sys.stdin.buffer)
        if args.cards:
            print(cards(snapshots), end='')
        else:
            for snapshot in snapshots:
                print(*project(snapshot), flush=True)
    except (ValueError, TypeError, RecursionError):
        raise SystemExit('Invalid desk snapshot')
