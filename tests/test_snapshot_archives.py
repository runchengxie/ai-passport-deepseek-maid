import json
from pathlib import Path
import pytest
from test_performance_report import tool


def snapshot(tmp_path):
    root=tmp_path/'project-data';p=root/'experiments/old/source';p.mkdir(parents=True)
    (p/'CMakeLists.txt').write_text('project(old)')
    (p/'main').mkdir();(p/'main/main.cc').write_text('unique retained source')
    (p/'build').mkdir();(p/'build/app.elf').write_bytes(b'debug\0'*1000)
    return root,p


def test_verified_archive_is_readable_before_any_source_removal(tmp_path):
    m=tool('snapshot_archives');root,p=snapshot(tmp_path)
    result=m.archive_snapshot(root,p.relative_to(root))
    assert p.exists()
    receipt=Path(result['receipt']);assert receipt.is_file()
    d=json.loads(receipt.read_text());assert d['source']=='experiments/old/source'
    assert any(x['path']=='build/app.elf' for x in d['entries'])
    m.retire_snapshot(root,receipt,result['receipt_sha256'],writers_quiesced=True,quiescence_basis='isolated test fixture; no external writers')
    assert not p.exists() and Path(result['archive']).is_file()
    assert json.loads(Path(result['retirement']).read_text())['status']=='retired'


def test_source_changes_and_tampered_archives_are_never_removed(tmp_path):
    m=tool('snapshot_archives');root,p=snapshot(tmp_path)
    a=m.archive_snapshot(root,p.relative_to(root))
    (p/'main/main.cc').write_text('new user change')
    with pytest.raises(ValueError):m.retire_snapshot(root,Path(a['receipt']),a['receipt_sha256'],writers_quiesced=True,quiescence_basis='isolated test fixture; no external writers')
    assert (p/'main/main.cc').read_text()=='new user change'
    b=m.archive_snapshot(root,p.relative_to(root))
    Path(b['archive']).write_bytes(b'broken')
    with pytest.raises(ValueError):m.retire_snapshot(root,Path(b['receipt']),b['receipt_sha256'],writers_quiesced=True,quiescence_basis='isolated test fixture; no external writers')
    assert p.exists()


def test_protected_link_escape_git_and_data_roots_are_rejected(tmp_path):
    m=tool('snapshot_archives');root,p=snapshot(tmp_path)
    with pytest.raises(ValueError):m.archive_snapshot(root,p.relative_to(root),protected=[p])
    with pytest.raises(ValueError):m.archive_snapshot(root,Path('../escape'))
    with pytest.raises(ValueError):m.archive_snapshot(root,Path('backups'))
    (p/'link').symlink_to(tmp_path/'outside')
    with pytest.raises(ValueError):m.archive_snapshot(root,p.relative_to(root))
    (p/'link').unlink();(p/'.git').write_text('gitdir: retained')
    with pytest.raises(ValueError):m.archive_snapshot(root,p.relative_to(root))
    assert p.exists()


def test_wrong_receipt_digest_is_rejected_before_mutation(tmp_path):
    m=tool('snapshot_archives');root,p=snapshot(tmp_path)
    a=m.archive_snapshot(root,p.relative_to(root))
    with pytest.raises(ValueError):m.retire_snapshot(root,Path(a['receipt']),'0'*64,writers_quiesced=True,quiescence_basis='isolated test fixture; no external writers')
    assert p.exists()


def test_archive_directory_link_is_rejected_before_writing_outside(tmp_path):
    m=tool('snapshot_archives');root,p=snapshot(tmp_path)
    outside=tmp_path/'outside';outside.mkdir()
    (root/'archives').symlink_to(outside,target_is_directory=True)
    with pytest.raises(ValueError):m.archive_snapshot(root,p.relative_to(root))
    assert list(outside.iterdir())==[] and p.exists()


def test_source_mutation_after_quarantine_is_restored_not_deleted(tmp_path,monkeypatch):
    m=tool('snapshot_archives');root,p=snapshot(tmp_path)
    a=m.archive_snapshot(root,p.relative_to(root));original=m.inventory
    def changed(path):
        if path.parent.name=='retired':(path/'new-user-file').write_text('retain me')
        return original(path)
    monkeypatch.setattr(m,'inventory',changed)
    with pytest.raises(ValueError):m.retire_snapshot(root,Path(a['receipt']),a['receipt_sha256'],writers_quiesced=True,quiescence_basis='isolated test fixture; no external writers')
    assert (p/'new-user-file').read_text()=='retain me'
    assert json.loads(Path(a['retirement']).read_text())['status']=='changed_source_restored'


def test_active_open_file_consumer_prevents_removal(tmp_path):
    m=tool('snapshot_archives');root,p=snapshot(tmp_path)
    a=m.archive_snapshot(root,p.relative_to(root))
    with (p/'main/main.cc').open('rb'):
        with pytest.raises(ValueError,match='active'):
            m.retire_snapshot(root,Path(a['receipt']),a['receipt_sha256'],writers_quiesced=True,quiescence_basis='isolated test fixture; no external writers')
    assert p.exists()


def test_no_removal_without_external_writer_quiescence_even_after_final_inventory(tmp_path,monkeypatch):
    m=tool('snapshot_archives');root,p=snapshot(tmp_path)
    a=m.archive_snapshot(root,p.relative_to(root))
    original=m.inventory
    def possible_writer(path):
        result=original(path)
        (path/'late-write').write_text('not quiesced')
        return result
    monkeypatch.setattr(m,'inventory',possible_writer)
    with pytest.raises(ValueError,match='quiescence'):
        m.retire_snapshot(root,Path(a['receipt']),a['receipt_sha256'])
    assert p.exists() and not Path(a['retirement']).exists()


def test_consumer_before_rename_journal_can_be_retried_after_quiescence(tmp_path,monkeypatch):
    m=tool('snapshot_archives');root,p=snapshot(tmp_path)
    a=m.archive_snapshot(root,p.relative_to(root));calls=[]
    def consumer(path):calls.append(path);return len(calls)==2
    monkeypatch.setattr(m,'process_references',consumer)
    with pytest.raises(ValueError,match='active'):
        m.retire_snapshot(root,Path(a['receipt']),a['receipt_sha256'],writers_quiesced=True,quiescence_basis='fixture writer coordinator')
    assert p.exists() and Path(a['retirement']).exists()
    monkeypatch.setattr(m,'process_references',lambda path:False)
    m.retire_snapshot(root,Path(a['receipt']),a['receipt_sha256'],writers_quiesced=True,quiescence_basis='fixture writer stopped')
    assert not p.exists()


def test_dangling_registry_submodule_markers_are_archived_but_live_git_is_protected(tmp_path):
    m=tool('snapshot_archives');root,p=snapshot(tmp_path)
    vendor=p/'managed_components/vendor';vendor.mkdir(parents=True)
    marker=vendor/'.git';marker.write_text('gitdir: ../missing-metadata\n')
    a=m.archive_snapshot(root,p.relative_to(root))
    assert any(e['path']=='managed_components/vendor/.git' for e in json.loads(Path(a['receipt']).read_text())['entries'])
    (vendor.parent/'missing-metadata').mkdir()
    with pytest.raises(ValueError):m.retire_snapshot(root,Path(a['receipt']),a['receipt_sha256'],writers_quiesced=True,quiescence_basis='isolated fixture')
    assert p.exists()
