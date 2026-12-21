import json
import re
from pathlib import Path

from test_performance_report import tool


def test_markers_are_entries_not_completed_checks_or_corruptors():
    report = tool('analyze_heap_checks').analyze([
        'PassportHeap stage=100 label=capture_before_disable\n',
        'PassportHeap stage=300 label=model_before_init\n',
        'Local heap integrity check failed\n',
    ])
    assert report['marker_count'] == 2
    assert report['stage_entries'] == {'100:capture_before_disable': 1, '300:model_before_init': 1}
    assert report['integrity_abort_messages'] == 1
    assert report['last_entered_stage'] == '300:model_before_init'
    assert report['completed_checks'] is None
    assert report['corrupting_writer_identified'] is False


def test_untrusted_text_mismatched_pairs_and_long_lines_are_not_exported():
    secret = 'PRIVATE-TOKEN-AND-SPEECH'
    report = tool('analyze_heap_checks').analyze([
        f'PassportHeap stage=100 label={secret}\n',
        'PassportHeap stage=100 label=model_before_init\n',
        'PassportHeap stage=999 label=unknown\n',
        f'PassportHeap stage=100 label=capture_before_disable {secret}\n',
        'PassportHeap ' + secret * 10000,
        f'unrelated {secret}\n',
        '\x1b[31mPassportHeap stage=101 label=capture_after_disable\x1b[0m\r\n',
    ])
    assert report['marker_count'] == 1
    assert report['malformed_markers'] == 5
    assert report['ignored_lines'] == 1
    assert secret not in json.dumps(report)


def test_known_stages_match_actual_diagnostic_wire_contract():
    mod = tool('analyze_heap_checks')
    source = (Path(__file__).resolve().parents[1] / 'firmware/main/local_terminal/heap_checks.h').read_text()
    ids = dict(re.findall(r'(\w+) = (\d+),', source))
    cases = re.findall(r'case Stage::(\w+):\s+label = "([a-z_]+)";', source)
    assert mod.STAGES == {int(ids[name]): label for name, label in cases}


def test_bounded_input_keeps_tail_after_oversized_line(tmp_path):
    mod = tool('analyze_heap_checks')
    path = tmp_path / 'serial.log'
    path.write_text('private' * 5000 + '\nPassportHeap stage=211 label=audio_after_emotion\n')
    report = mod.analyze(mod.bounded_lines(path))
    assert report['marker_count'] == 1
    assert report['last_entered_stage'] == '211:audio_after_emotion'


def test_idle_monitor_stage_and_fatal_headers_are_reported_without_raw_details():
    report = tool('analyze_heap_checks').analyze([
        'PassportHeap stage=400 label=monitor_periodic\n',
        "Guru Meditation Error: Core  0 panic'ed (Store access fault). Exception was unhandled.\n",
        'CORRUPT HEAP: private pointer dump\n',
        'ESP-ROM:esp32c3-api1-20210207\n',
        'speech about Guru Meditation Error: must not count\n',
        'private ESP-ROM: dump\n',
    ])
    assert report['stage_entries']['400:monitor_periodic'] == 1
    assert report['fault_headers'] == {'panic': 1, 'corrupt_heap': 1, 'rom_boot': 1}
    assert report['stability_accepted'] is False
    assert 'private' not in json.dumps(report)


def test_clean_or_incomplete_log_cannot_establish_stability():
    report = tool('analyze_heap_checks').analyze([])
    assert report['fault_headers'] == {'panic': 0, 'corrupt_heap': 0, 'rom_boot': 0}
    assert report['stability_accepted'] is False
