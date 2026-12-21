import gzip
import json
import os
from pathlib import Path

import pytest

from tools import deduplicate_snapshots as dedup
from tools.snapshot_archives import archive_snapshot, inventory


@pytest.fixture
def history(tmp_path):
    records = []
    originals = {}
    for i in range(2):
        relative = Path('experiments') / ('snapshot-' + str(i))
        source = tmp_path / relative
        (source / 'main').mkdir(parents=True)
        (source / 'CMakeLists.txt').write_text('project(test)\n')
        payload = source / 'main/shared.bin'
        payload.write_bytes(b'shared contents' * 200)
        payload.chmod(0o600 if i else 0o644)
        os.utime(payload, ns=(1700000000000000000 + i, 1700000000000000000 + i))
        (source / 'main/empty').write_bytes(b'')
        original = archive_snapshot(tmp_path, relative)
        original.update(source=relative.as_posix())
        records.append(original)
        originals[relative.as_posix()] = inventory(source)
    index = tmp_path / 'archives/index.json'
    index.write_text(json.dumps({'records': records}))
    return tmp_path, index, records, originals


def convert(history):
    root, index, _, _ = history
    store = root / 'archives/deduplicated'
    checksum = dedup.migrate(root, index, dedup.digest(index), store)
    return store, checksum


def test_round_trip_deduplicates_bytes_without_sharing_restored_metadata(history):
    store, checksum = convert(history)
    report = dedup.verify(store, checksum)
    assert report['snapshots'] == 2
    assert report['unique_objects'] == 3
    output = history[0] / 'private-recovery'
    output.mkdir(mode=0o700)
    for i, (source, expected) in enumerate(history[3].items()):
        destination = output / str(i)
        dedup.restore(store, checksum, source, destination)
        assert inventory(destination) == expected
    a, b = output/'0/main/shared.bin', output/'1/main/shared.bin'
    assert a.stat().st_ino != b.stat().st_ino
    assert a.stat().st_mode != b.stat().st_mode
    assert a.stat().st_mtime_ns != b.stat().st_mtime_ns
    assert all(Path(record['archive']).exists() for record in history[2])


def test_corrupt_original_cannot_publish_catalog_or_remove_inputs(history):
    archive = Path(history[2][0]['archive'])
    archive.write_bytes(archive.read_bytes() + b'tampered')
    with pytest.raises(ValueError):
        convert(history)
    assert not (history[0]/'archives/deduplicated/catalog.json').exists()
    assert all(Path(record['archive']).exists() for record in history[2])


def test_wrong_catalog_or_object_fails_without_publishing_recovery(history):
    store, checksum = convert(history)
    with pytest.raises(ValueError):
        dedup.verify(store, '0'*64)
    obj = next((store/'objects').rglob('*.gz'))
    obj.write_bytes(gzip.compress(b'wrong'))
    with pytest.raises(ValueError):
        dedup.verify(store, checksum)
    parent = history[0]/'recovery'
    parent.mkdir(mode=0o700)
    with pytest.raises(ValueError):
        dedup.restore(store, checksum, next(iter(history[3])), parent/'result')
    assert not (parent/'result').exists()


@pytest.mark.parametrize('path', ['../escape', '/absolute', 'main/../escape', 'main\\escape'])
def test_unsafe_manifest_paths_are_rejected(path):
    data = {'entries': [{'path':'.','type':'dir','mode':0o700,'mtime_ns':0},
                        {'path':path,'type':'dir','mode':0o700,'mtime_ns':0}]}
    with pytest.raises(ValueError):
        dedup.entries(data)


def test_existing_store_destination_and_racing_directory_are_preserved(history):
    store, checksum = convert(history)
    with pytest.raises(ValueError):
        dedup.migrate(history[0], history[1], dedup.digest(history[1]), store)
    parent = history[0]/'private'
    parent.mkdir(mode=0o700)
    destination = parent/'existing'
    destination.mkdir()
    with pytest.raises(ValueError):
        dedup.restore(store, checksum, next(iter(history[3])), destination)
    staged = parent/'staged'
    staged.mkdir()
    with pytest.raises(FileExistsError):
        dedup.publish_directory(staged, destination)
    assert staged.is_dir() and destination.is_dir()


def test_symlink_objects_and_special_metadata_are_rejected(history):
    store, checksum = convert(history)
    obj = next((store/'objects').rglob('*.gz'))
    target = obj.with_suffix('.original')
    obj.rename(target)
    obj.symlink_to(target)
    with pytest.raises(ValueError):
        dedup.verify(store, checksum)
    fifo = history[0]/'fifo'
    os.mkfifo(fifo)
    with pytest.raises(ValueError):
        dedup.digest(fifo)


def test_restore_syncs_final_file_metadata_and_directories_before_publication(history, monkeypatch):
    store, checksum = convert(history)
    source, expected = next(iter(history[3].items()))
    parent = history[0]/'durable-recovery'
    parent.mkdir(mode=0o700)
    synced = []
    original_sync, original_publish = dedup.os.fsync, dedup.publish_directory

    def sync(fd):
        path = Path(os.readlink('/proc/self/fd/' + str(fd)))
        if '-restore-' in str(path):
            info = os.fstat(fd)
            synced.append((path, info.st_mode & 0o777, info.st_mtime_ns))
        return original_sync(fd)

    def publish(staged, destination):
        for item in expected:
            wanted = (staged/item['path'], item['mode'], item['mtime_ns'])
            assert wanted in synced, item['path']
        return original_publish(staged, destination)

    monkeypatch.setattr(dedup.os, 'fsync', sync)
    monkeypatch.setattr(dedup, 'publish_directory', publish)
    dedup.restore(store, checksum, source, parent/'result')
    assert inventory(parent/'result') == expected


def test_bound_metadata_hashes_the_same_bytes_it_parses(tmp_path, monkeypatch):
    path = tmp_path/'metadata.json'
    path.write_text('{"approved":true}')
    checksum = dedup.digest(path)
    # A second text read after checksum verification would see unbound data.
    monkeypatch.setattr(Path, 'read_text', lambda *args, **kwargs: '{"approved":false}')
    assert dedup.read_bound(path, checksum) == {'approved': True}


def test_migration_requires_durability_barrier_before_catalog(history, monkeypatch):
    calls = []
    original_sync, original_save = dedup.sync_filesystem, dedup.save_json

    def sync(path):
        assert not (path/'catalog.json').exists()
        original_sync(path)
        calls.append('objects_durable')

    def save(path, data):
        assert calls == ['objects_durable']
        original_save(path, data)

    monkeypatch.setattr(dedup, 'sync_filesystem', sync)
    monkeypatch.setattr(dedup, 'save_json', save)
    store, checksum = convert(history)
    assert dedup.verify(store, checksum)['snapshots'] == 2


def test_failed_durability_barrier_never_publishes_catalog(history, monkeypatch):
    def fail(path):
        raise OSError('simulated flush failure')
    monkeypatch.setattr(dedup, 'sync_filesystem', fail)
    with pytest.raises(OSError):
        convert(history)
    assert not (history[0]/'archives/deduplicated/catalog.json').exists()
    assert all(Path(record['archive']).exists() for record in history[2])
