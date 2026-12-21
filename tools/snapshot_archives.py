"""Archive generated firmware snapshots; removal is a separate verified operation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tarfile
import uuid


def digest_file(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        while chunk:=stream.read(1024*1024):h.update(chunk)
    return h.hexdigest()


def _source(root, relative, protected):
    root=root.resolve()
    relative=Path(relative)
    if relative.is_absolute() or '..' in relative.parts or len(relative.parts)<2 or relative.parts[0] not in ('builds','experiments'):
        raise ValueError('Only explicit generated build/experiment snapshots are eligible')
    source=root/relative
    cursor=root
    for part in relative.parts:
        cursor=cursor/part
        if cursor.is_symlink():raise ValueError('Symlink source path')
    if not source.is_dir() or not (source/'CMakeLists.txt').is_file() or not (source/'main').is_dir():
        raise ValueError('Not a generated firmware source snapshot')
    for item in protected:
        p=Path(item)
        p=(root/p).resolve() if not p.is_absolute() else p.resolve()
        if source.is_relative_to(p) or p.is_relative_to(source):raise ValueError('Protected snapshot')
    if source.stat().st_dev!=root.stat().st_dev:raise ValueError('Snapshot is on another filesystem')
    return root,source


def inventory(source):
    entries=[]
    for parent,dirs,files in os.walk(source,followlinks=False):
        for p in [Path(parent),*(Path(parent)/n for n in files)]:
            relative=p.relative_to(source).as_posix()
            st=p.lstat();mode=stat.S_IMODE(st.st_mode)
            if '.git' in p.relative_to(source).parts:
                parts=p.relative_to(source).parts
                # Some registry packages retain nonfunctional relative submodule pointers.
                # Preserve them as ordinary data, never treat a valid Git directory as cache.
                if parts[0]!='managed_components' or parts[-1]!='.git' or not stat.S_ISREG(st.st_mode) or st.st_size>4096:raise ValueError('Git-managed content is protected')
                pointer=p.read_text().strip()
                if not pointer.startswith('gitdir: ') or '\n' in pointer:raise ValueError('Unknown Git marker')
                target=Path(pointer[8:])
                if target.is_absolute() or not str(target) or (p.parent/target).exists() or (p.parent/target).is_symlink():raise ValueError('Valid or unknown Git metadata is protected')
            if st.st_dev!=source.stat().st_dev:raise ValueError('Nested filesystem boundary')
            if stat.S_ISDIR(st.st_mode):
                entries.append({'path':relative,'type':'dir','mode':mode,'mtime_ns':st.st_mtime_ns})
            elif stat.S_ISREG(st.st_mode):
                checksum=digest_file(p);after=p.lstat()
                if (st.st_ino,st.st_size,st.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns):raise ValueError('Source changed while hashing')
                entries.append({'path':relative,'type':'file','mode':mode,'size':st.st_size,'sha256':checksum,'mtime_ns':st.st_mtime_ns})
            else:raise ValueError('Links and special files are not eligible')
        for name in dirs:
            p=Path(parent)/name
            if p.is_symlink() or name=='.git':raise ValueError('Links and Git-managed directories are protected')
    return sorted(entries,key=lambda x:x['path'])


def verify_archive(path, entries):
    expected={x['path']:x for x in entries};seen=set()
    with tarfile.open(path,'r:gz') as tar:
        for member in tar:
            if member.name=='snapshot':name='.'
            elif member.name.startswith('snapshot/'):name=member.name[9:]
            else:raise ValueError('Unexpected archive prefix')
            if name not in expected or name in seen:raise ValueError('Unexpected/duplicate member')
            seen.add(name);e=expected[name]
            if stat.S_IMODE(member.mode)!=e['mode']:raise ValueError('Archive mode mismatch')
            if abs(int(member.mtime*1e9)-e['mtime_ns'])>2000:raise ValueError('Archive timestamp mismatch')
            if e['type']=='dir':
                if not member.isdir():raise ValueError('Archive type mismatch')
            else:
                if not member.isfile() or member.size!=e['size']:raise ValueError('Archive type/size mismatch')
                h=hashlib.sha256();stream=tar.extractfile(member)
                while chunk:=stream.read(1024*1024):h.update(chunk)
                if h.hexdigest()!=e['sha256']:raise ValueError('Archive content mismatch')
    if seen!=set(expected):raise ValueError('Incomplete archive')


def sync_directory(path):
    if os.name == "posix":
        fd=os.open(path,os.O_RDONLY | os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)


def _json(path, data, exclusive=False):
    if exclusive:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as stream:
            json.dump(data,stream,indent=2);stream.write('\n');stream.flush();os.fsync(stream.fileno())
        sync_directory(path.parent)
    else:
        temp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
        _json(temp,data,True);os.replace(temp,path);sync_directory(path.parent)


def archive_snapshot(data_root, relative, protected=()):
    root,source=_source(Path(data_root),relative,protected)
    entries=inventory(source)
    signature=hashlib.sha256(json.dumps(entries,sort_keys=True).encode()).hexdigest()
    path_id=hashlib.sha256(source.relative_to(root).as_posix().encode()).hexdigest()[:12]
    destination=root/'archives'/'snapshots'
    for directory in (destination.parent,destination):
        if directory.is_symlink():raise ValueError('Symlink archive directory')
        directory.mkdir(exist_ok=True,mode=0o700)
    stem=path_id+'-'+signature[:20]
    archive=destination/(stem+'.tar.gz');receipt=destination/(stem+'.json');journal=destination/(stem+'.retirement.json')
    if archive.exists() or receipt.exists():raise FileExistsError('Retained archive already exists; inspect its receipt')
    size=sum(e.get('size',0) for e in entries)
    if shutil.disk_usage(destination).free<2*size+64*1024*1024:raise ValueError('Insufficient staging space')
    partial=archive.with_name(archive.name+'.partial')
    fd=os.open(partial,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    def normalize(info):
        info.uid=info.gid=0;info.uname=info.gname=''
        return info
    with os.fdopen(fd,'wb') as output:
        with tarfile.open(fileobj=output,mode='w:gz',compresslevel=3,dereference=True) as tar:
            tar.add(source,arcname='snapshot',filter=normalize)
        output.flush();os.fsync(output.fileno())
    verify_archive(partial,entries)
    if inventory(source)!=entries:raise ValueError('Source changed during archive')
    # Exclusive creation works without hardlink/rename-overwrite assumptions.
    checksum=digest_file(partial)
    fd=os.open(archive,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as output, partial.open('rb') as stream:
        shutil.copyfileobj(stream,output,1024*1024);output.flush();os.fsync(output.fileno())
    if digest_file(archive)!=checksum:raise ValueError('Archive publication mismatch')
    partial.unlink()
    data={'schema':1,'source':source.relative_to(root).as_posix(),'archive':archive.relative_to(root).as_posix(),'archive_sha256':digest_file(archive),'entries':entries,'logical_source_bytes':size,'source_digest':signature,'retirement':journal.relative_to(root).as_posix()}
    _json(receipt,data,True)
    return {'archive':str(archive),'receipt':str(receipt),'receipt_sha256':digest_file(receipt),'retirement':str(journal),'source_bytes':size,'archive_bytes':archive.stat().st_size}


def process_references(source):
    """Refuse known current-user cwd/open-file users; caller inventories service imports."""
    proc=Path('/proc')
    if not proc.is_dir():raise ValueError('Retirement requires Linux process inspection')
    source=source.resolve()
    for process in proc.iterdir():
        if not process.name.isdigit():continue
        try:
            if process.stat().st_uid!=os.getuid():continue
            candidates=[process/'cwd']
            try:candidates.extend((process/'fd').iterdir())
            except (PermissionError,FileNotFoundError):pass
            for item in candidates:
                try:
                    target=Path(os.readlink(item))
                    if target.is_absolute() and target.is_relative_to(source):return True
                except (PermissionError,FileNotFoundError,OSError):continue
        except (PermissionError,FileNotFoundError,ProcessLookupError):continue
    return False


def retire_snapshot(data_root, receipt, expected_digest, protected=(), *, writers_quiesced=False, quiescence_basis=None):
    if not writers_quiesced or not quiescence_basis:raise ValueError('Caller-established writer quiescence is required; archive only otherwise')
    root=Path(data_root).resolve();receipt=Path(receipt)
    if receipt.is_symlink() or not receipt.resolve().is_relative_to(root/'archives'/'snapshots') or digest_file(receipt)!=expected_digest:raise ValueError('Unapproved receipt')
    data=json.loads(receipt.read_text());root,source=_source(root,data['source'],protected)
    if process_references(source):raise ValueError('Snapshot has an active cwd/open-file consumer')
    archive=root/data['archive'];journal=root/data['retirement']
    if archive.is_symlink() or not archive.resolve().is_relative_to(root/'archives'/'snapshots') or digest_file(archive)!=data['archive_sha256']:raise ValueError('Archive changed')
    if journal.parent!=root/'archives'/'snapshots':raise ValueError('Unexpected journal path')
    verify_archive(archive,data['entries'])
    if inventory(source)!=data['entries']:raise ValueError('Source changed; retained without removal')
    parent=root/'archives'/'retired'
    if parent.is_symlink():raise ValueError('Symlink retirement directory')
    parent.mkdir(exist_ok=True,mode=0o700)
    if journal.is_symlink():raise ValueError('Linked retirement journal')
    if journal.exists():
        state=json.loads(journal.read_text());relative=Path(state.get('quarantine',''))
        if state.get('status')!='archive_verified' or any(state.get(k)!=data[k] for k in ('source','archive','archive_sha256')) or relative.is_absolute() or relative.parent!=Path('archives/retired') or len(relative.name)!=32 or any(c not in '0123456789abcdef' for c in relative.name):raise ValueError('Retained retirement journal needs manual recovery')
        quarantine=root/relative
        if quarantine.exists() or quarantine.is_symlink():raise ValueError('Existing quarantine must be preserved for recovery')
        state.update(writers_quiesced=True,quiescence_basis=quiescence_basis)
        _json(journal,state)
    else:
        quarantine=parent/uuid.uuid4().hex
        state={'schema':1,'source':data['source'],'archive':data['archive'],'archive_sha256':data['archive_sha256'],'quarantine':quarantine.relative_to(root).as_posix(),'status':'archive_verified','writers_quiesced':True,'quiescence_basis':quiescence_basis}
        _json(journal,state,True)
    if process_references(source):raise ValueError('Snapshot acquired an active consumer')
    source.rename(quarantine)
    sync_directory(source.parent);sync_directory(quarantine.parent)
    state['status']='quarantined';_json(journal,state)
    if inventory(quarantine)!=data['entries']:
        if not source.exists():quarantine.rename(source);state['status']='changed_source_restored'
        else:state['status']='changed_source_retained_in_quarantine'
        _json(journal,state);raise ValueError('Source changed while retiring; not removed')
    shutil.rmtree(quarantine)
    sync_directory(quarantine.parent)
    state['status']='retired';_json(journal,state)
    return state


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('archive','retire'));p.add_argument('--data-root',type=Path,required=True);p.add_argument('--snapshot',type=Path);p.add_argument('--receipt',type=Path);p.add_argument('--expected-sha256');p.add_argument('--protect',type=Path,action='append',default=[]);p.add_argument('--writers-quiesced',action='store_true',help='External precondition: coordinate/stop every writer; process scanning alone is not proof');p.add_argument('--quiescence-basis',help='Concrete caller audit record; not an automatic guarantee');args=p.parse_args()
    if args.action=='archive':
        if args.snapshot is None:p.error('--snapshot is required')
        result=archive_snapshot(args.data_root,args.snapshot,args.protect)
    else:
        if args.receipt is None or args.expected_sha256 is None:p.error('--receipt and --expected-sha256 are required')
        result=retire_snapshot(args.data_root,args.receipt,args.expected_sha256,args.protect,writers_quiesced=args.writers_quiesced,quiescence_basis=args.quiescence_basis)
    print(json.dumps(result))


if __name__=='__main__':main()
