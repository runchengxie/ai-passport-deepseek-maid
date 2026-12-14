import pytest

from tools.desk_events import project
from tools.moss_playout_probe import Playout
from tools.wake_gate_probe import windows


def test_wake_pre_roll_merge_and_silence():
    quiet = bytes(320)
    loud = b'\xff\x7f'*160
    assert windows(quiet*80, 450) == []
    assert windows(quiet*40 + loud + quiet*70 + loud + quiet*100, 450) == [[10, 172]]
    assert windows(loud, 450) == [[0, 1]]
    with pytest.raises(ValueError):
        windows(loud[:-2], 450)


def test_read_only_projection():
    s = dict(source='codex', slot=0, revision=7, state='waiting')
    assert project(s) == (0, 7, 1)
    assert project(dict(s, source='hermes', slot=3, state='done')) == (3, 7, 2)
    for change in (dict(slot=True), dict(revision=0), dict(slot=2), dict(state='approve'),
                   dict(command='x'), dict(transcript='x')):
        with pytest.raises(ValueError):
            project(dict(s, **change))


def test_receipts_follow_played_samples_across_frame_boundaries():
    p = Playout('run', 'turn')
    done = dict(action='response.audio.done', data=p.ids)
    for i in range(3):
        p.chunk(dict(action='response.audio.context', data=dict(chunk_id=str(i), **p.ids)), bytes(640))
    assert p.progress(319) == []
    assert p.progress(320) == [dict(action='playback.chunk.completed', chunk_id='0', **p.ids)]
    assert p.finish(done) == []
    with pytest.raises(ValueError):
        p.progress(961)
    assert [a.get('chunk_id') for a in p.progress(960)] == ['1', '2', None]
    with pytest.raises(ValueError):
        p.progress(960)


def test_cancel_rejects_stale_audio_and_overflow():
    p = Playout('a', 'b')
    event = dict(action='response.audio.context', data=dict(chunk_id='c', **p.ids))
    with pytest.raises(BufferError):
        p.chunk(event, bytes(320002))
    with pytest.raises(ValueError):
        p.chunk(dict(event, data=dict(event['data'], run_id='wrong')), bytes(640))
    p.chunk(event, bytes(640))
    p.cancel()
    assert not p.pending
    with pytest.raises(ValueError):
        p.progress(320)


def test_replay_evidence_requires_every_stage_and_cancellation():
    from tools.replay_report import summarize

    lines = []
    for rid in range(1, 7):
        lines.append(f'{rid} PassportTrace rid={rid} event=reply_start')
        if rid == 5:
            lines.extend(f'5 PassportTrace rid=5 event=cancel_{s}' for s in ('sent', 'done'))
            continue
        lines += [f'{rid} PassportLab event=enqueue id={rid} frames=192 peak=2 pcm=1 max_us=62000',
                  f'{rid} PassportLab event=decode id={rid} frames=192 max_us=5000',
                  f'{rid} PassportAudio event=write_return playback_id={rid} frames=192 max_gap_us=20000 max_write_us=60000',
                  f'{rid} PassportTrace rid={rid} event=reply_done']
    assert summarize(lines)['complete']
    assert not summarize(lines[:-1])['complete']
    with pytest.raises(ValueError):
        summarize(lines + ['FAULT'])
    with pytest.raises(ValueError):
        summarize(lines + lines)


def test_playout_malformed_context_does_not_advance():
    p = Playout('a', 'b')
    for data in [None, [], 3, {}]:
        with pytest.raises(ValueError):
            p.chunk(dict(action='response.audio.context', data=data), bytes(640))
        with pytest.raises(ValueError):
            p.finish(dict(action='response.audio.done', data=data))
    assert p.samples == 0 and not p.done


def test_cards_ignore_stale_revisions_and_never_echo_untrusted_text():
    from tools.desk_events import cards
    first = dict(source='codex', slot=1, revision=9, state='waiting')
    last = dict(source='hermes', slot=3, revision=3, state='done')
    assert cards([last, first, dict(first, revision=8, state='running')]) == (
        'Codex 2 waiting. Hermes 2 done.')
    for bad in ([], [first] * 257, [dict(last, command='run')]):
        with pytest.raises(ValueError):
            cards(bad)


def test_moss_opus_roundtrip_excludes_padding_and_handles_exact_boundary():
    from tools.moss_playout_probe import simulate
    for n in (1, 959, 960, 961, 32000):
        assert simulate(bytes(2*n)) == dict(chunks=(n+319)//320, packets=(n+959)//960,
                                            samples=n, receipts=(n+319)//320, completed=1)


def test_moss_cancel_drops_partial_packet_and_rejects_early_receipt():
    from tools.moss_playout_probe import Packetizer
    bridge = Packetizer('a', 'b', None)
    event = dict(action='response.audio.context', data=dict(chunk_id='1', **bridge.playout.ids))
    assert bridge.chunk(event, bytes(640)) == []
    with pytest.raises(ValueError):
        bridge.progress(320)
    bridge.cancel()
    assert not bridge.tail
    with pytest.raises(ValueError):
        bridge.finish(dict(action='response.audio.done', data=bridge.playout.ids))


def test_gate_stress_exposes_quiet_speech_and_noise_failure_modes():
    from tools.wake_gate_probe import stress
    results = list(stress(b'\x00\x04' * 161))
    assert results[0]['frames'] == results[0]['retained'] == 2
    assert results[3]['retained'] == 0 and results[3]['first'] is None
    assert results[4]['retained'] == 0
    assert results[-1]['retained'] == 1000


def test_page_coverage_includes_idle_but_stops_at_next_reply():
    from tools.replay_report import summarize
    result = summarize([
        '1 PassportTrace rid=1 event=reply_start',
        '2 PassportLab event=page bytes=24',
        '3 PassportTrace rid=1 event=reply_done',
        '4 PassportLab event=page bytes=17',
        '5 PassportTrace rid=2 event=reply_start',
        '6 PassportLab event=page bytes=15',
    ])
    assert result['rounds'][1]['page_bytes'] == 41
    assert result['rounds'][2]['page_bytes'] == 15
    assert not result['complete']


def test_stop_receipt_reports_only_unfinished_head_and_discards_pending():
    p = Playout('r', 't')
    ids = dict(run_id='r', turn_id='t')
    for i in range(3):
        p.chunk(dict(action='response.audio.context', data=dict(**ids, chunk_id=str(i))), bytes(640))
    assert p.stop(480) == [dict(action='playback.chunk.completed', **ids, chunk_id='0'),
                           dict(action='playback.stopped', played_audio_ms=10, **ids)]
    assert p.closed and not p.pending
    with pytest.raises(ValueError):
        p.stop(480)


def test_finish_then_stop_at_end_emits_completion_only():
    p = Playout('r', 't')
    ids = dict(run_id='r', turn_id='t')
    p.chunk(dict(action='response.audio.context', data=dict(**ids, chunk_id='1')), bytes(640))
    assert not p.finish(dict(action='response.audio.done', data=ids))
    assert p.stop(320)[-1] == dict(action='playback.completed', **ids)
