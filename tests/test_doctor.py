import sys
from pathlib import Path

import pytest

from passport_assistant import doctor


def inputs(tmp_path):
    config = tmp_path / 'server.toml'
    config.write_text('[server]\nhost="127.0.0.1"\nport=18791\ntoken="' + 's' * 32 + '"\n')
    audio = tmp_path / 'speech.pcm'
    audio.write_bytes(bytes(1920))
    return config, audio


def test_check_defaults_to_read_only_and_never_starts(tmp_path, monkeypatch, capsys):
    config, audio = inputs(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    monkeypatch.setattr(doctor, 'start_offline', lambda *args: pytest.fail('started'))
    assert doctor.main(['--config', str(config), '--audio', str(audio)]) == 0
    assert before == {p: p.read_bytes() for p in tmp_path.iterdir()}
    assert 'prerecorded' in capsys.readouterr().out


@pytest.mark.parametrize('content', ['token="TOP_SECRET"', '[server]\nhost="TOP_SECRET"', '[server]\ntoken="unterminated TOP_SECRET'])
def test_invalid_config_is_redacted(tmp_path, capsys, content):
    config, audio = inputs(tmp_path)
    config.write_text(content)
    assert doctor.main(['--config', str(config), '--audio', str(audio)]) == 1
    assert 'TOP_SECRET' not in capsys.readouterr().out


@pytest.mark.parametrize('fault', ['missing-config', 'missing-audio', 'empty', 'odd', 'placeholder', 'tls'])
def test_rejects_unusable_inputs(tmp_path, capsys, fault):
    config, audio = inputs(tmp_path)
    if fault == 'missing-config': config.unlink()
    elif fault == 'missing-audio': audio.unlink()
    elif fault == 'empty': audio.write_bytes(b'')
    elif fault == 'odd': audio.write_bytes(b'123')
    elif fault == 'placeholder': config.write_text(config.read_text().replace('s' * 32, 'REPLACE_WITH_A_RANDOM_DEVICE_TOKEN'))
    elif fault == 'tls': config.write_text(config.read_text() + 'tls_cert="missing.crt"\ntls_key="missing.key"\n')
    assert doctor.main(['--config', str(config), '--audio', str(audio), '--start-offline']) == 1


def test_missing_roots_does_not_guess_paths(monkeypatch, capsys):
    monkeypatch.delenv('CONFIG_ROOT', raising=False)
    monkeypatch.delenv('DATA_ROOT', raising=False)
    assert doctor.main([]) == 1
    assert 'CONFIG_ROOT' in capsys.readouterr().out


def test_explicit_offline_start_forwards_checked_paths(tmp_path, monkeypatch):
    config, audio = inputs(tmp_path)
    called = []
    monkeypatch.setattr(doctor, 'start_offline', lambda *args: called.append(args))
    assert doctor.main(['--config', str(config), '--audio', str(audio), '--start-offline']) == 0
    assert called == [(config, audio)]


def test_dependency_failure_prevents_start(tmp_path, monkeypatch, capsys):
    config, audio = inputs(tmp_path)
    monkeypatch.setattr(doctor, 'check_dependencies', lambda: False)
    monkeypatch.setattr(doctor, 'start_offline', lambda *args: pytest.fail('started'))
    assert doctor.main(['--config', str(config), '--audio', str(audio), '--start-offline']) == 1


def test_variant_guidance(capsys, monkeypatch):
    monkeypatch.delenv('CONFIG_ROOT', raising=False)
    doctor.main([])
    output = capsys.readouterr().out
    for variant in ('ai-passport-local', 'ai-passport-standalone-usb', 'ai-passport-standalone', 'wakenet'):
        assert variant in output


def test_runtime_dependency_check_reports_missing_module_without_details(monkeypatch, capsys):
    def missing(name):
        raise ImportError('TOP_SECRET')
    monkeypatch.setattr(doctor.importlib, 'import_module', missing)
    assert doctor.check_dependencies() is False
    output = capsys.readouterr().out
    assert 'FAIL runtime' in output
    assert 'TOP_SECRET' not in output


def test_configured_roots_resolve_existing_contract(tmp_path, monkeypatch):
    config, audio = inputs(tmp_path)
    private = tmp_path / 'config'
    data = tmp_path / 'data'
    target = private / 'projects/ai-passport-assistant/server.toml'
    target.parent.mkdir(parents=True)
    target.write_bytes(config.read_bytes())
    fixture = data / 'ai-passport/fixtures/welcome-16k.pcm'
    fixture.parent.mkdir(parents=True)
    fixture.write_bytes(audio.read_bytes())
    monkeypatch.setenv('CONFIG_ROOT', str(private))
    monkeypatch.setenv('DATA_ROOT', str(data))
    assert doctor.main([]) == 0


def test_start_uses_runtime_cli_offline_flags_and_restores_argv(tmp_path, monkeypatch):
    from passport_assistant import __main__ as runtime
    config, audio = inputs(tmp_path)
    original = sys.argv
    observed = []
    async def capture():
        observed.extend(sys.argv)
    monkeypatch.setattr(runtime, 'main', capture)
    doctor.start_offline(config, audio)
    assert observed == ['passport_assistant', '--config', str(config), '--audio', str(audio)]
    assert sys.argv is original


def test_rejects_non_file_inputs_without_opening_them(tmp_path, monkeypatch):
    config, audio = inputs(tmp_path)
    original = Path.open
    def guarded(path, *args, **kwargs):
        if path == tmp_path:
            pytest.fail('opened a non-file input')
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', guarded)
    assert doctor.main(['--config', str(tmp_path), '--audio', str(audio)]) == 1


@pytest.mark.parametrize('field,value', [
    ('port', '18791.5'), ('port', 'true'),
    ('token', '[' + ','.join(['"TOP_SECRET"'] * 24) + ']'),
    ('host', '2130706433'), ('response_timeout', 'true'),
    ('recording_timeout', 'true'), ('tls_cert', 'false'),
])
def test_doctor_and_actual_runtime_cli_reject_wrong_config_types(tmp_path, monkeypatch, capsys, field, value):
    import asyncio
    from passport_assistant import __main__ as runtime
    config, audio = inputs(tmp_path)
    fields = {'host': '"127.0.0.1"', 'port': '18791', 'token': '"' + 's' * 32 + '"'}
    fields[field] = value
    config.write_text('[server]\n' + '\n'.join(f'{key}={val}' for key, val in fields.items()))
    monkeypatch.setattr(doctor, 'start_offline', lambda *args: pytest.fail('started'))
    assert doctor.main(['--config', str(config), '--audio', str(audio), '--start-offline']) == 1
    output = capsys.readouterr().out
    assert 'TOP_SECRET' not in output and 'Offline ready' not in output
    monkeypatch.setattr(sys, 'argv', ['passport_assistant', '--config', str(config), '--audio', str(audio)])
    with pytest.raises(ValueError) as error:
        asyncio.run(runtime.main())
    assert 'TOP_SECRET' not in str(error.value)


def test_fixed_json_export_redacts_inputs_and_refuses_overwrite(tmp_path, capsys):
    import json
    config, audio = inputs(tmp_path)
    report = tmp_path / 'report.json'
    args = ['--config',str(config),'--audio',str(audio),'--report',str(report)]
    assert doctor.main(args) == 0
    result = json.loads(report.read_text())
    assert result['checks'] == dict.fromkeys(('paths','configuration','audio','runtime'),'pass')
    assert result['provider_calls'] is False and result['device_probed'] is False
    assert str(tmp_path) not in report.read_text() and 's' * 32 not in report.read_text()
    original = report.read_bytes()
    assert doctor.main(args) == 1
    assert report.read_bytes() == original
    assert report.stat().st_mode & 0o777 == 0o600


def test_json_export_includes_failures_and_unrun_checks(tmp_path, monkeypatch):
    import json
    monkeypatch.delenv('CONFIG_ROOT',raising=False)
    report = tmp_path / 'failed.json'
    assert doctor.main(['--report',str(report)]) == 1
    d = json.loads(report.read_text())
    assert d['checks']['paths']=='fail' and d['checks']['configuration']=='not_run'
