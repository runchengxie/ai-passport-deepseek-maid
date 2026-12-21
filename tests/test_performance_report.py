import importlib.util
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def tool(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/'tools'/f'{name}.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def test_reports_separate_clocks_missing_coverage_and_private_lines():
    m=tool('analyze_performance')
    report=m.analyze(['PassportTrace: boot=1 link=1 rid=1 event=request_start t_us=1000\n',
        'PassportTrace: boot=1 link=1 rid=1 event=reply_done t_us=11000\n',
        'PassportBackend boot=1 link=1 rid=1 event=provider_started t_us=999999000\n',
        'PassportTrace: boot=1 link=1 rid=2 event=request_start t_us=20000\n',
        'PassportPerf: state_start=1 state_end=1 cpu_pct=70 idle_pct=30\n',
        'PassportPerf: state_start=1 state_end=2 cpu_pct=90 idle_pct=10\n',
        'PassportPerf: heap_internal=50000 heap_min=40000 heap_largest=30000\n',
        'PassportPerf: task=opus_codec cpu_pct=20 stack_min_bytes=8000\n',
        'Authorization: secret-private-transcript\n'])
    assert report['latency']['Trace.turn_ms']['median']==10
    assert report['latency']['Backend.provider_ms']['count']==0
    assert report['latency']['Backend.provider_ms']['median'] is None
    assert report['coverage']['Trace.turn_ms']=={'complete':1,'observed_turns':2}
    assert report['metrics']['cpu_pct_state_1']['max']==70
    assert report['task_stack_min_bytes']['opus_codec']==8000
    assert report['mixed_state_intervals_excluded']==1
    assert 'secret' not in str(report)


def test_malformed_out_of_order_and_duplicate_records_are_visible():
    m=tool('analyze_performance');report=m.analyze([
        'PassportTrace: boot=1 link=1 rid=1 event=cancel_sent t_us=200',
        'PassportTrace: boot=1 link=1 rid=1 event=cancel_sent t_us=300',
        'PassportTrace: boot=1 link=1 rid=1 event=cancel_done t_us=100',
        'PassportPerf: state_start=1 state_end=1 cpu_pct=101 idle_pct=0'])
    assert report['malformed_records']==2 and report['duplicate_events']==1
    assert report['latency']['Trace.cancel_ms']['count']==0


def test_backup_audit_hash_and_size_never_claim_physical_restore(tmp_path):
    import hashlib
    m=tool('recovery_audit');p=tmp_path/'backup.bin';p.write_bytes(b'fixture')
    result=m.audit(p,hashlib.sha256(b'fixture').hexdigest())
    assert not result['backup_verified'] and not result['hardware_restore_tested']
    p.write_bytes(bytes(8*1024*1024))
    digest=hashlib.sha256(p.read_bytes()).hexdigest()
    result=m.audit(p,digest)
    assert result['backup_verified'] and result['identity_range_in_full_image']
    assert not result['hardware_restore_tested']


async def test_mock_stress_retains_history_without_external_endpoint():
    report=await tool('voice_stress').run(12)
    assert report['completed']==8 and report['cancelled']==4
    assert report['connections']==1 and report['history_preserved']


def test_task_names_do_not_export_unrecognized_log_content():
    m=tool('analyze_performance')
    report=m.analyze(['private PassportPerf: task=secretToken123 cpu_pct=0 stack_min_bytes=1',
                      'PassportPerf: task=opus_codec cpu_pct=12 stack_min_bytes=9000'])
    assert 'secretToken123' not in str(report)
    assert report['task_stack_min_bytes']=={'opus_codec':9000}


def test_recovery_audit_rejects_devices_symlinks_and_pipes(tmp_path):
    import os
    import pytest
    m=tool('recovery_audit')
    pipe=tmp_path/'pipe';os.mkfifo(pipe)
    link=tmp_path/'link';link.symlink_to('/dev/null')
    for path in (pipe,link,Path('/dev/null')):
        with pytest.raises(ValueError):m.audit(path,'0'*64)


def test_audit_cli_cannot_overwrite_input_backup(tmp_path, monkeypatch):
    import hashlib
    import sys
    import pytest
    m=tool('recovery_audit');p=tmp_path/'backup.bin';p.write_bytes(b'preserved')
    monkeypatch.setattr(sys,'argv',['audit',str(p),'--expected-sha256',hashlib.sha256(p.read_bytes()).hexdigest(),'--output',str(p)])
    with pytest.raises(FileExistsError):m.main()
    assert p.read_bytes()==b'preserved'


def test_actual_c3_lvgl_task_name_is_exported_but_unknown_names_are_hidden():
    report = tool('analyze_performance').analyze([
        'I (29914554) PassportPerf: task=taskLVGL cpu_pct=31 stack_min_bytes=2048\n',
        'I (29914554) PassportPerf: task=PRIVATE_TASK cpu_pct=20 stack_min_bytes=1234\n',
    ])
    assert report['task_stack_min_bytes']['taskLVGL'] == 2048
    assert report['metrics']['task_cpu_pct_taskLVGL']['max'] == 31
    assert 'PRIVATE_TASK' not in str(report)
