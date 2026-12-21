"""Package approved ordinary C3 builds with an explicit public file allowlist."""
import argparse
import hashlib
import json
import os
from pathlib import Path,PurePosixPath
import re
import struct
import subprocess
import sys
import zipfile

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.flash_device import FlashPlan

OFFSETS={0,0x8000,0x10000,0x360000}
PARTITIONS={'nvs':(1,2,0x9000,0x6000),'phy_init':(1,1,0xf000,0x1000),
            'factory':(0,0,0x10000,0x340000),'cardid':(1,2,0x356000,0x4000),
            'assets':(1,0x82,0x360000,0x4a0000)}


def _json(value):return (json.dumps(value,indent=2,sort_keys=True)+'\n').encode()


def package(build,repo,output,*,notices,forbidden_values=()):
    build,repo,output=Path(build).resolve(),Path(repo).resolve(),Path(output)
    if output.exists() or output.is_symlink():raise FileExistsError('Output is never replaced')
    manifest=json.loads((build/'release-manifest.json').read_text())
    revision=manifest.get('source_revision','')
    if manifest.get('board')!='ai-passport-local' or not re.fullmatch('[a-f0-9]{40}',revision) or manifest.get('not_for_installation'):
        raise ValueError('Unapproved board/source/experiment')
    subprocess.run(['git','cat-file','-e',revision+'^{commit}'],cwd=repo,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    cfg=(build/'sdkconfig').read_text()
    if not all(x+'=y' in cfg.splitlines() for x in ('CONFIG_LOCAL_STANDALONE','CONFIG_USE_ESP_WAKE_WORD','CONFIG_HEAP_POISONING_DISABLED')) or any(x+'=y' in cfg.splitlines() for x in ('CONFIG_LOCAL_HEAP_CHECKS','CONFIG_LOCAL_USB_TRANSPORT','CONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT')):
        raise ValueError('Only ordinary standalone WakeNet builds may be packaged')
    args=json.loads((build/'flasher_args.json').read_text())
    settings=args.get('flash_settings',{})
    if any(settings.get(k)!=v for k,v in {'flash_size':'8MB','flash_mode':'dio','flash_freq':'80m'}.items()):raise ValueError('Only validated DIO/80MHz/8MB settings are supported')
    if {int(x,0) for x in args['flash_files']}!=OFFSETS:raise ValueError('Unexpected or private flash segment')
    paths={}
    for offset,name in args['flash_files'].items():
        rel=PurePosixPath(name)
        if rel.is_absolute() or '..' in rel.parts or rel.suffix!='.bin':raise ValueError('Unsafe segment path')
        cursor=build
        for part in rel.parts:
            cursor=cursor/part
            if cursor.is_symlink():raise ValueError('Linked segment path')
        if not cursor.resolve().is_relative_to(build):raise ValueError('Segment escapes build')
        paths[offset]=rel.as_posix()
    plan=FlashPlan.from_flash_args(build/'flasher_args.json','esp32c3',0x800000);plan.validate()
    actual={hex(s.offset):{'size':s.size,'sha256':s.digest} for s in plan.segments}
    if actual!=manifest['segments']:raise ValueError('Frozen artifact hash mismatch')
    limits={0:0x8000,0x8000:0x9000,0x10000:0x350000,0x360000:0x800000}
    if any(s.offset+s.size>limits[s.offset] for s in plan.segments):raise ValueError('Segment exceeds approved partition')
    table=next(s.path.read_bytes() for s in plan.segments if s.offset==0x8000);partitions={}
    for pos in range(0,len(table)-31,32):
        magic,t,st,start,size,label,flags=struct.unpack_from('<HBBII16sI',table,pos)
        if magic!=0x50aa:break
        label=label.split(b'\0')[0].decode('ascii')
        if flags or label in partitions:raise ValueError('Invalid partition table')
        partitions[label]=(t,st,start,size)
    if partitions!=PARTITIONS:raise ValueError('Layout does not preserve identity')
    payload={name:(build/name).read_bytes() for name in paths.values()}
    for offset,name in paths.items():
        expected=actual[hex(int(offset,0))]
        if len(payload[name])!=expected['size'] or hashlib.sha256(payload[name]).hexdigest()!=expected['sha256']:raise ValueError('Segment changed while packaging')
    public={'schema':1,'board':'ai-passport-local','source_revision':revision,'segments':actual}
    payload['release-manifest.json']=_json(public)
    payload['flasher_args.json']=_json({'flash_files':paths,'extra_esptool_args':{'chip':'esp32c3'},'flash_settings':{'flash_size':'8MB','flash_mode':'dio','flash_freq':'80m'}})
    payload['BUILD.json']=_json({'schema':1,'firmware_source_revision':revision,'corresponding_source':'https://github.com/runchengxie/ai-passport-deepseek-maid/tree/'+revision,'variant':'ai-passport-standalone-wakenet','chip':'esp32c3','flash_bytes':0x800000,'sdkconfig_sha256':hashlib.sha256((build/'sdkconfig').read_bytes()).hexdigest(),'framework':'ESP-IDF6.1.1','esp_sr':'2.4.7','device_approval_included':False})
    for name in ('LICENSE','NOTICE','firmware/LICENSE','firmware/NOTICE','firmware/vendor/esp-ml307/LICENSE','firmware/main/display/lvgl_display/gif/LICENSE.txt','firmware/main/local_terminal/assets/ASSET_LICENSE.txt','firmware/main/local_terminal/assets/sources.json'):
        path=repo/name
        if path.is_symlink() or not path.is_file():raise ValueError('Required notice missing')
        payload['licenses/project/'+name]=path.read_bytes()
    if not notices:raise ValueError('Explicit dependency/font/SDK notices are required')
    for name,path in notices.items():
        rel=PurePosixPath(name);path=Path(path)
        if rel.is_absolute() or '..' in rel.parts or not name.startswith('licenses/') or name in payload or path.is_symlink() or not path.is_file():raise ValueError('Invalid notice input')
        payload[name]=path.read_bytes()
    payload['README.txt']=('''Experimental preview for FoloToy AI Passport ESP32-C3 / 8 MiB, standalone Wi-Fi WakeNet.
Known limitation: an earlier eight-hour ordinary run crashed in the allocator; root cause remains unresolved. Short checks do not establish long-run reliability.
No credentials, NVS image, device identity or full flash dump is included. This manifest is build provenance, not device approval. Never erase the full chip. Do not blindly flash every bundled file.
For an already compatible configured device, use the app-only reviewed update workflow; preserve its existing bootloader, table, NVS, CardID and matching assets. Fresh/factory devices need the manual guarded installation/backup procedure and their own observed identity approval:
https://github.com/runchengxie/ai-passport-deepseek-maid/blob/main/docs/recovery.md
Backend code/settings/API/voice access are separate. Configure your own service credentials. Artwork remains CC BY-NC-SA4.0 with its included attribution; Espressif components are for Espressif products. Keep all third-party notices. No automatic installer is provided.
''').encode()
    needles=[x.encode() if isinstance(x,str) else x for x in forbidden_values]
    if any(not isinstance(x,bytes) or not x for x in needles):raise ValueError('Invalid private-value scan input')
    for name,data in payload.items():
        if any(x in data for x in needles):raise ValueError('Private-value scan failed for public payload')
    payload['SHA256SUMS']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n' for name,data in sorted(payload.items())).encode()
    fd=os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as stream:
        with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as zip:
            for name,data in sorted(payload.items()):
                info=zipfile.ZipInfo(name);info.compress_type=zipfile.ZIP_DEFLATED;info.external_attr=0o100644<<16
                zip.writestr(info,data)
        stream.flush();os.fsync(stream.fileno())
    with zipfile.ZipFile(output) as zip:
        if zip.testzip() is not None or set(zip.namelist())!=set(payload):raise ValueError('Package verification failed')
        for name,data in payload.items():
            if zip.read(name)!=data:raise ValueError('Package member changed')
    return {'source_revision':revision,'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'bytes':output.stat().st_size,'members':len(payload),'known_private_values_scanned':bool(needles)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--notice',action='append',required=True,help='Explicit licenses/path/NAME=local-license-file (repeat)')
    args=parser.parse_args()
    notices={}
    for item in args.notice:
        if '=' not in item:parser.error('--notice requires NAME=PATH')
        name,path=item.split('=',1)
        if name in notices:parser.error('Duplicate notice name')
        notices[name]=Path(path)
    print(json.dumps(package(args.build,args.repo,args.output,notices=notices)))


if __name__=='__main__':main()
