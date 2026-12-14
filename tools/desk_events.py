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


if __name__ == '__main__':
    while line := sys.stdin.buffer.readline(513):
        try:
            if len(line) > 512:
                raise ValueError
            print(*project(json.loads(line)), flush=True)
        except (ValueError, TypeError, RecursionError):
            raise SystemExit('Invalid desk snapshot')
