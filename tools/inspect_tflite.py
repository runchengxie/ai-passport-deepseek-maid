"""Bounded, offline TFLite structural inventory; never executes a model.

Field IDs follow tensorflow/lite/schema/schema.fbs (Model schema version 3).
This deliberately inventories a subset, not a complete FlatBuffer verifier.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import struct

MAX_BYTES = 4 * 1024 * 1024
MAX_ITEMS = 16384


class Reader:
    def __init__(self, blob):
        self.blob = blob
        self.remaining_items = MAX_ITEMS

    def unpack(self, fmt, offset):
        size = struct.calcsize(fmt)
        if offset < 0 or offset + size > len(self.blob):
            raise ValueError('FlatBuffer offset outside model')
        return struct.unpack_from(fmt, self.blob, offset)[0]

    def field(self, table, index, width=1):
        vtable = table - self.unpack('<i', table)
        size = self.unpack('<H', vtable)
        objsize = self.unpack('<H', vtable + 2)
        if size < 4 or size % 2 or objsize < 4:
            raise ValueError('Invalid table sizes')
        self.unpack(f'<{objsize}s', table)
        self.unpack(f'<{size}s', vtable)
        slot = 4 + index * 2
        offset = self.unpack('<H', vtable + slot) if slot < size else 0
        if offset and not (4 <= offset and offset + width <= objsize):
            raise ValueError('Invalid field offset')
        return table + offset if offset else None

    def scalar(self, table, index, fmt='<I', default=0):
        field = self.field(table, index, struct.calcsize(fmt))
        return self.unpack(fmt, field) if field is not None else default

    def indirect(self, offset):
        delta = self.unpack('<I', offset)
        if delta < 4:
            raise ValueError('Invalid indirect offset')
        target = offset + delta
        self.unpack('<B', target)
        return target

    def vector(self, table, index, fmt='<I', tables=False):
        field = self.field(table, index, 4)
        if field is None:
            return []
        start = self.indirect(field)
        count = self.unpack('<I', start)
        if count > self.remaining_items:
            raise ValueError('Vector item limit exceeded')
        self.remaining_items -= count
        width = struct.calcsize(fmt)
        if start + 4 + count * width > len(self.blob):
            raise ValueError('Truncated vector')
        return [self.indirect(start + 4 + i * width) if tables else
                self.unpack(fmt, start + 4 + i * width) for i in range(count)]


def inspect_bytes(blob):
    if not 8 <= len(blob) <= MAX_BYTES or blob[4:8] != b'TFL3':
        raise ValueError('Expected bounded TFL3 model')
    reader = Reader(blob)
    root = reader.indirect(0)
    version = reader.scalar(root, 0)
    if version != 3:
        raise ValueError('Only model schema version 3 is supported')
    codes = []
    for table in reader.vector(root, 1, tables=True):
        codes.append({'builtin_code': max(reader.scalar(table, 0, '<b'),
                                         reader.scalar(table, 3, '<i')),
                      'version': reader.scalar(table, 2, '<i', 1)})
    graphs = []
    for graph in reader.vector(root, 2, tables=True):
        tensors = []
        for tensor in reader.vector(graph, 0, tables=True):
            shape = reader.vector(tensor, 0, '<i')
            if any(d < 0 for d in shape):
                raise ValueError('Dynamic/negative tensor shape unsupported')
            tensors.append({'shape': shape, 'type': reader.scalar(tensor, 1, '<b'),
                            'buffer': reader.scalar(tensor, 2),
                            'variable': bool(reader.scalar(tensor, 5, '<?'))})
        operators = []
        for op in reader.vector(graph, 3, tables=True):
            code = reader.scalar(op, 0)
            if code >= len(codes):
                raise ValueError('Operator code index outside table')
            inputs = reader.vector(op, 1, '<i')
            outputs = reader.vector(op, 2, '<i')
            if any(i < -1 or i >= len(tensors) for i in inputs + outputs):
                raise ValueError('Operator tensor index outside graph')
            operators.append({'opcode_index': code, 'inputs': inputs, 'outputs': outputs})
        inputs = reader.vector(graph, 1, '<i')
        outputs = reader.vector(graph, 2, '<i')
        if any(i < 0 or i >= len(tensors) for i in inputs + outputs):
            raise ValueError('Graph tensor index outside graph')
        graphs.append({'tensors': tensors, 'operators': operators, 'inputs': inputs, 'outputs': outputs})
    return {'schema_version': version, 'bytes': len(blob),
            'sha256': hashlib.sha256(blob).hexdigest(), 'operator_codes': codes,
            'subgraphs': graphs, 'tensor_arena_bytes': None, 'runtime_verified': False,
            'scope': 'Subset structural inventory; no kernel, allocation, accuracy or timing validation'}


def inspect_file(path):
    # O_NOFOLLOW also closes the final-component lstat/open race.
    try:
        fd = os.open(Path(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as error:
        raise ValueError('Cannot open regular model without following symlink') from error
    status = os.fstat(fd)
    if not stat.S_ISREG(status.st_mode) or not 8 <= status.st_size <= MAX_BYTES:
        os.close(fd)
        raise ValueError('Expected bounded regular model file')
    with os.fdopen(fd, 'rb') as stream:
        blob = stream.read(MAX_BYTES + 1)
    return inspect_bytes(blob)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = inspect_file(args.model)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')


if __name__ == '__main__':
    main()
