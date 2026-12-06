"""Bounds regressions for the offline model inspector."""
import struct

import pytest

from tools import inspect_tflite as inspector


def minimal_model():
    # Root vtable (version only), then root table. No inference graph.
    return (b'\x10\x00\x00\x00TFL3' + struct.pack('<HHH', 6, 8, 4)
            + b'\0\0' + struct.pack('<iI', 8, 3))


def test_reports_schema_without_claiming_inference():
    report = inspector.inspect_bytes(minimal_model())
    assert report['schema_version'] == 3
    assert report['subgraphs'] == []
    assert report['runtime_verified'] is False
    assert report['tensor_arena_bytes'] is None


@pytest.mark.parametrize('blob', [
    b'', b'\0' * 24, b'\xff' * 4 + b'TFL3', minimal_model()[:-1],
    b'\xff' * 4 + b'TFL3' + b'\0' * 32,
])
def test_rejects_malformed_offsets(blob):
    with pytest.raises(ValueError):
        inspector.inspect_bytes(blob)


def test_refuses_symlink_and_oversized_file(tmp_path):
    path = tmp_path / 'model'
    path.write_bytes(minimal_model())
    link = tmp_path / 'link'
    link.symlink_to(path)
    with pytest.raises(ValueError):
        inspector.inspect_file(link)
    with pytest.raises(ValueError):
        inspector.inspect_bytes(b'x' * (inspector.MAX_BYTES + 1))


def test_rejects_unsupported_schema_version():
    blob = bytearray(minimal_model())
    struct.pack_into('<I', blob, 20, 0xffffffff)
    with pytest.raises(ValueError):
        inspector.inspect_bytes(blob)


def vector_model(count, *values):
    return (struct.pack('<I', 20) + b'TFL3'
            + struct.pack('<HHHH', 8, 12, 4, 8) + b'\0' * 4
            + struct.pack('<iIII', 12, 3, 4, count)
            + b''.join(struct.pack('<I', item) for item in values))


def test_rejects_excessive_vector_count():
    with pytest.raises(ValueError, match='Vector item limit'):
        inspector.inspect_bytes(vector_model(0xffffffff))


def test_refuses_directory(tmp_path):
    with pytest.raises(ValueError):
        inspector.inspect_file(tmp_path)


def test_repeated_table_vectors_have_total_budget(monkeypatch):
    monkeypatch.setattr(inspector, 'MAX_ITEMS', 1)
    reader = inspector.Reader(vector_model(1, 0))
    assert reader.vector(20, 1) == [0]
    with pytest.raises(ValueError, match='Vector item limit'):
        reader.vector(20, 1)


def test_scalar_cannot_read_past_its_table_into_following_bytes():
    blob = bytearray(minimal_model() + b'\0' * 4)
    struct.pack_into('<H', blob, 12, 7)  # uint32 field crosses 8-byte object
    with pytest.raises(ValueError, match='field offset'):
        inspector.Reader(blob).scalar(16, 0)
