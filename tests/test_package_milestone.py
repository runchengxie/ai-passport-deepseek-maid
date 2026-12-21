import hashlib,json,zipfile,subprocess
from pathlib import Path
import pytest
from test_flash_plan import release_fixture
from test_performance_report import tool,ROOT


def build(tmp_path):
    args,manifest,_=release_fixture(tmp_path)
    manifest.rename(tmp_path/'release-manifest.json')
    (tmp_path/'sdkconfig').write_text('CONFIG_LOCAL_STANDALONE=y\nCONFIG_USE_ESP_WAKE_WORD=y\nCONFIG_HEAP_POISONING_DISABLED=y\n')
    p=tmp_path/'release-manifest.json';d=json.loads(p.read_text());d['source_revision']=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip();p.write_text(json.dumps(d))
    p=tmp_path/'flasher_args.json';d=json.loads(p.read_text());d['flash_settings'].update(flash_mode='dio',flash_freq='80m');p.write_text(json.dumps(d))
    return tmp_path


def test_public_bundle_is_explicit_and_has_corresponding_source_and_checksums(tmp_path):
    m=tool('package_milestone');p=build(tmp_path)
    (p/'device-backup.bin').write_text('PRIVATE_DEVICE_DATA')
    out=tmp_path/'preview.zip'
    m.package(p,ROOT,out,notices={'licenses/test/LICENSE':ROOT/'LICENSE'})
    with zipfile.ZipFile(out) as z:
        names=set(z.namelist());assert 'release-manifest.json' in names and 'SHA256SUMS' in names
        assert not any(x.endswith(('.elf','.map')) or 'sdkconfig' in x or 'backup' in x for x in names)
        for row in z.read('SHA256SUMS').decode().splitlines():
            digest,name=row.split('  ',1);assert hashlib.sha256(z.read(name)).hexdigest()==digest
        assert 'PRIVATE_DEVICE_DATA' not in str([z.read(x) for x in names])
        assert json.loads((p/'release-manifest.json').read_text())['source_revision'].encode() in z.read('BUILD.json')
    before=out.read_bytes()
    with pytest.raises(FileExistsError):m.package(p,ROOT,out,notices={'licenses/test/LICENSE':ROOT/'LICENSE'})
    assert out.read_bytes()==before


def test_tampered_or_private_or_userdata_payloads_are_rejected(tmp_path):
    m=tool('package_milestone');p=build(tmp_path)
    out=tmp_path/'bad.zip'
    with pytest.raises(ValueError):m.package(p,ROOT,out,notices={'licenses/test/LICENSE':ROOT/'LICENSE'},forbidden_values=[bytes(8)])
    assert not out.exists()
    (p/'app.bin').write_bytes(b'changed')
    with pytest.raises(ValueError):m.package(p,ROOT,out,notices={'licenses/test/LICENSE':ROOT/'LICENSE'})
    assert not out.exists()


def test_source_path_escape_and_diagnostic_build_are_rejected(tmp_path):
    m=tool('package_milestone');p=build(tmp_path)
    with (p/'sdkconfig').open('a') as f:f.write('CONFIG_LOCAL_HEAP_CHECKS=y\n')
    with pytest.raises(ValueError):m.package(p,ROOT,tmp_path/'bad.zip',notices={'licenses/test/LICENSE':ROOT/'LICENSE'})


def test_nvs_and_path_escape_are_never_published(tmp_path):
    m=tool('package_milestone');p=build(tmp_path)
    args=p/'flasher_args.json';d=json.loads(args.read_text())
    d['flash_files']['0x9000']='private-nvs.bin';(p/'private-nvs.bin').write_text('private')
    args.write_text(json.dumps(d))
    with pytest.raises(ValueError):m.package(p,ROOT,p/'bad.zip',notices={'licenses/test/LICENSE':ROOT/'LICENSE'})
    d['flash_files'].pop('0x9000');d['flash_files']['0x10000']='../outside.bin';args.write_text(json.dumps(d))
    with pytest.raises(ValueError):m.package(p,ROOT,p/'bad.zip',notices={'licenses/test/LICENSE':ROOT/'LICENSE'})
    assert not (p/'bad.zip').exists()


@pytest.mark.parametrize('setting,value',[('flash_mode','qio'),('flash_freq','40m'),('flash_freq',None)])
def test_nonmatching_or_missing_flash_settings_are_rejected(tmp_path,setting,value):
    m=tool('package_milestone');p=build(tmp_path)
    f=p/'flasher_args.json';d=json.loads(f.read_text())
    if value is None:d['flash_settings'].pop(setting)
    else:d['flash_settings'][setting]=value
    f.write_text(json.dumps(d))
    with pytest.raises(ValueError):m.package(p,ROOT,p/'bad.zip',notices={'licenses/test/LICENSE':ROOT/'LICENSE'})
    assert not (p/'bad.zip').exists()
