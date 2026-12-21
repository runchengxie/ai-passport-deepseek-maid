"""Non-destructive migration and recovery of verified historical snapshot archives."""
import argparse
import ctypes
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tarfile
import uuid

HEX = re.compile(r'[a-f0-9]{64}')


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def sync_filesystem(path):
    """Commit new object files in one Linux filesystem barrier before catalog publication."""
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        sync = libc.syncfs
        sync.argtypes = (ctypes.c_int,)
        sync.restype = ctypes.c_int
        if sync(fd):
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error), str(path))
    finally:
        os.close(fd)


def publish_directory(source, destination):
    """Linux no-replace rename: even a newly appeared empty directory is protected."""
    libc = ctypes.CDLL(None, use_errno=True)
    rename = libc.renameat2
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(destination))
    sync_directory(destination.parent)


def digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Expected regular metadata or archive file')
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def plain(path):
    path = Path(path).absolute()
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('Linked paths are not eligible')
    return path


def read_bound(path, expected):
    path = plain(path)
    if not path.is_file():
        raise ValueError('Expected regular metadata file')
    payload = path.read_bytes()
    if not HEX.fullmatch(expected) or hashlib.sha256(payload).hexdigest() != expected:
        raise ValueError('Unapproved or changed metadata')
    return json.loads(payload)


def entries(data):
    result = {}
    for item in data['entries']:
        name = item['path']
        p = PurePosixPath(name)
        if (not name or '\\' in name or p.is_absolute() or '..' in p.parts
                or p.as_posix() != name or name in result
                or item['type'] not in ('dir', 'file')
                or not isinstance(item['mode'], int) or item['mode'] & ~0o777
                or not isinstance(item['mtime_ns'], int)):
            raise ValueError('Unsafe snapshot metadata')
        if item['type'] == 'file' and (not HEX.fullmatch(item['sha256'])
                or not isinstance(item['size'], int) or item['size'] < 0 or name == '.'):
            raise ValueError('Invalid file metadata')
        result[name] = item
    if '.' not in result or result['.']['type'] != 'dir':
        raise ValueError('Snapshot root missing')
    for name in result:
        if name != '.':
            parent = str(PurePosixPath(name).parent)
            if parent not in result or result[parent]['type'] != 'dir':
                raise ValueError('Missing or conflicting parent')
    return result


def object_path(store, checksum):
    if not HEX.fullmatch(checksum):
        raise ValueError('Invalid object digest')
    return plain(store / 'objects' / checksum[:2] / (checksum + '.gz'))


def save_json(path, data):
    with path.open('x') as stream:
        json.dump(data, stream, indent=2, sort_keys=True)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def migrate(root, index, expected, store):
    root, index, store = plain(root), plain(index), plain(store)
    old = read_bound(index, expected)
    if store.parent != root / 'archives' or store.exists():
        raise ValueError('Use a new direct child of the project archives directory')
    store.mkdir(mode=0o700)
    (store / 'objects').mkdir(mode=0o700)
    (store / 'manifests').mkdir(mode=0o700)
    records, sources = [], set()
    for record in old['records']:
        receipt, archive = plain(record['receipt']), plain(record['archive'])
        if receipt.parent != root / 'archives/snapshots' or archive.parent != receipt.parent:
            raise ValueError('Unexpected historical input location')
        data = read_bound(receipt, record['receipt_sha256'])
        expected_entries = entries(data)
        if (record['source'] != data['source'] or data['source'] in sources
                or digest(archive) != data['archive_sha256']):
            raise ValueError('Changed archive or conflicting source')
        sources.add(data['source'])
        seen = set()
        with tarfile.open(archive, 'r:gz') as tar:
            for member in tar:
                if member.name != 'snapshot' and not member.name.startswith('snapshot/'):
                    raise ValueError('Unexpected archive prefix')
                name = '.' if member.name == 'snapshot' else member.name.removeprefix('snapshot/')
                if name not in expected_entries or name in seen:
                    raise ValueError('Unexpected archive member')
                seen.add(name)
                item = expected_entries[name]
                if (stat.S_IMODE(member.mode) != item['mode']
                        or abs(int(member.mtime * 1e9) - item['mtime_ns']) > 2000):
                    raise ValueError('Archive metadata differs')
                if item['type'] == 'dir':
                    if not member.isdir():
                        raise ValueError('Expected directory')
                    continue
                if not member.isfile() or member.size != item['size']:
                    raise ValueError('Expected regular file')
                blob = object_path(store, item['sha256'])
                blob.parent.mkdir(mode=0o700, exist_ok=True)
                temporary = blob.with_name(blob.name + '.partial')
                output = None
                if not blob.exists():
                    output = temporary.open('xb')
                    os.chmod(temporary, 0o600)
                checksum, count = hashlib.sha256(), 0
                try:
                    compressor = gzip.GzipFile(filename='', mode='wb', fileobj=output, mtime=0, compresslevel=3) if output else None
                    with tar.extractfile(member) as source:
                        while chunk := source.read(1024 * 1024):
                            checksum.update(chunk)
                            count += len(chunk)
                            if compressor:
                                compressor.write(chunk)
                    if compressor:
                        compressor.close()
                    if checksum.hexdigest() != item['sha256'] or count != item['size']:
                        raise ValueError('Archive payload differs')
                    if output:
                        output.flush()
                finally:
                    if output:
                        output.close()
                if output:
                    temporary.rename(blob)
        if seen != set(expected_entries):
            raise ValueError('Incomplete archive')
        manifest = store / 'manifests' / (record['receipt_sha256'] + '.json')
        with manifest.open('xb') as output:
            output.write(receipt.read_bytes())
            output.flush()
            os.fsync(output.fileno())
        records.append({'source': data['source'], 'manifest_sha256': record['receipt_sha256'],
                        'manifest': manifest.relative_to(store).as_posix()})
    for directory in (store / 'objects').iterdir():
        sync_directory(directory)
    sync_directory(store / 'objects')
    sync_directory(store / 'manifests')
    sync_filesystem(store)
    save_json(store / 'catalog.json', {'schema': 1, 'format': 'sha256-gzip-files-v1',
              'source_index_sha256': expected, 'snapshots': records})
    sync_directory(store)
    sync_directory(store.parent)
    return digest(store / 'catalog.json')


def catalog(store, expected):
    store = plain(store)
    data = read_bound(store / 'catalog.json', expected)
    if data.get('schema') != 1 or data.get('format') != 'sha256-gzip-files-v1':
        raise ValueError('Unknown store format')
    snapshots, objects = {}, {}
    for record in data['snapshots']:
        checksum = record['manifest_sha256']
        if not HEX.fullmatch(checksum) or record['manifest'] != 'manifests/' + checksum + '.json':
            raise ValueError('Invalid manifest location')
        manifest = read_bound(store / record['manifest'], checksum)
        if record['source'] != manifest['source'] or record['source'] in snapshots:
            raise ValueError('Conflicting snapshot')
        items = entries(manifest)
        snapshots[record['source']] = items
        for item in items.values():
            if item['type'] == 'file':
                previous = objects.setdefault(item['sha256'], item['size'])
                if previous != item['size']:
                    raise ValueError('Conflicting object lengths')
    return snapshots, objects


def copy_object(store, checksum, expected_size, target=None):
    path = object_path(store, checksum)
    if not path.is_file():
        raise ValueError('Expected regular object file')
    actual, count = hashlib.sha256(), 0
    with gzip.open(path, 'rb') as source:
        while chunk := source.read(1024 * 1024):
            count += len(chunk)
            if count > expected_size:
                raise ValueError('Oversized object')
            actual.update(chunk)
            if target:
                target.write(chunk)
    if count != expected_size or actual.hexdigest() != checksum:
        raise ValueError('Corrupt object')


def verify(store, expected):
    snapshots, objects = catalog(store, expected)
    for checksum, size in objects.items():
        copy_object(store, checksum, size)
    return {'snapshots': len(snapshots), 'unique_objects': len(objects),
            'unique_logical_bytes': sum(objects.values())}


def restore(store, expected, source, destination):
    snapshots, _ = catalog(store, expected)
    items = snapshots[source]
    destination = plain(destination)
    if destination.exists() or not destination.parent.is_dir() or destination.parent.stat().st_mode & 0o077:
        raise ValueError('Use a new destination under an existing private parent')
    staged = destination.with_name('.' + destination.name + '-restore-' + uuid.uuid4().hex)
    staged.mkdir(mode=0o700)
    # Failures preserve the incomplete staging tree; never overwrite or remove caller data.
    for name, item in sorted(items.items(), key=lambda pair: (len(PurePosixPath(pair[0]).parts), pair[0])):
        path = staged / name
        if item['type'] == 'dir':
            if name != '.':
                path.mkdir(mode=0o700)
        else:
            with path.open('xb') as target:
                copy_object(store, item['sha256'], item['size'], target)
                target.flush()
                path.chmod(item['mode'])
                os.utime(path, ns=(item['mtime_ns'], item['mtime_ns']))
                os.fsync(target.fileno())
    for name, item in sorted(items.items(), key=lambda pair: len(PurePosixPath(pair[0]).parts), reverse=True):
        if item['type'] == 'dir':
            path = staged / name
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
            try:
                path.chmod(item['mode'])
                os.utime(path, ns=(item['mtime_ns'], item['mtime_ns']))
                os.fsync(fd)
            finally:
                os.close(fd)
    if destination.exists():
        raise FileExistsError('Destination appeared; staging retained')
    publish_directory(staged, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('migrate', 'verify', 'restore'))
    parser.add_argument('--store', type=Path, required=True)
    parser.add_argument('--expected-sha256', required=True)
    parser.add_argument('--data-root', type=Path)
    parser.add_argument('--index', type=Path)
    parser.add_argument('--source')
    parser.add_argument('--destination', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    if args.action == 'migrate':
        if args.data_root is None or args.index is None:
            parser.error('Migration requires data root and original index')
        print(json.dumps({'catalog_sha256': migrate(args.data_root, args.index, args.expected_sha256, args.store)}))
    elif args.action == 'verify':
        print(json.dumps(verify(args.store, args.expected_sha256)))
    else:
        if args.source is None or args.destination is None:
            parser.error('Recovery requires source and destination')
        restore(args.store, args.expected_sha256, args.source, args.destination)
        print(json.dumps({'restored': args.source}))


if __name__ == '__main__':
    main()
