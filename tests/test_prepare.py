"""Exercise instance installs without network access or a running QQ account."""
from pathlib import Path
from contextlib import closing
import hashlib
import json
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import instance
import prepare
from install import Update


@pytest.fixture
def setup(tmp_path, monkeypatch):
    host = tmp_path / 'host'
    (host / 'config').mkdir(parents=True)
    (host / 'config/bot_config.toml').write_text('[bot]')
    original = {'_manifest.json': json.dumps({'id': instance.ADAPTER_ID}).encode(),
                'plugin.py': b'original\n'}
    patched = dict(original, **{'plugin.py': b'patched\n', 'extra.py': b'new\n'})
    locked = {name: hashlib.sha256(data).hexdigest() for name, data in patched.items()}
    lock = tmp_path / 'adapter-files.json'
    lock.write_text(json.dumps(locked))
    monkeypatch.setattr(prepare, 'lock_path', lambda kind: lock)
    monkeypatch.setattr(instance, 'lock_path', lambda kind: lock)
    monkeypatch.setattr(instance, 'upstream', lambda source, pin: original)
    def host_plan(root, staged):
        staged.mkdir()
        (staged / 'host.py').write_text('installed')
        return Update(root, staged, {} if (root / 'host.py').exists() else {'host.py': None})
    def assemble(source, kind, dest):
        dest.mkdir()
        for name, data in patched.items():
            (dest / name).write_bytes(data)
        return locked
    monkeypatch.setattr(prepare, 'plan_host', host_plan)
    monkeypatch.setattr(prepare, 'assemble', assemble)
    monkeypatch.setattr(prepare, 'fetch_adapter', lambda *args: pytest.fail('unexpected download'))
    monkeypatch.delenv('MAIBOT_INSTANCE_DIR', raising=False)
    monkeypatch.delenv('MAIBOT_BEHAVIOR_CONFIG', raising=False)
    return host, original


def test_export_check_then_apply_and_reuse(setup, tmp_path):
    host, _ = setup
    output = tmp_path / 'ready'
    result = prepare.prepare(host, output, adapter_source=host)
    assert not result['installed'] and (output / 'adapter/plugin.py').exists()
    assert list(host.iterdir()) == [host / 'config']
    assert prepare.prepare(host, output, apply=True)['written']
    assert json.loads((output / 'install-result.json').read_bytes())['written']
    assert not prepare.prepare(host, output, apply=True)['written']
    (output / 'adapter/plugin.py').write_text('edited')
    with pytest.raises(ValueError, match='输出目录'):
        prepare.prepare(host, output, apply=True)


def test_existing_or_nested_output_is_rejected(setup, tmp_path):
    host, _ = setup
    for target in (tmp_path, host / 'new'):
        with pytest.raises(ValueError):
            prepare.prepare(host, target, apply=True)
    assert list(host.iterdir()) == [host / 'config']


def test_instance_upgrade_keeps_user_files_and_rerun_needs_no_source(setup):
    host, original = setup
    dest = host / 'plugins/renamed'
    dest.mkdir(parents=True)
    for name, data in original.items():
        (dest / name).write_bytes(data)
    (dest / 'config.toml').write_text('port = 42')
    (dest / 'data.db').write_bytes(b'keep')
    result = prepare.prepare(host, apply=True, adapter_source=host, account='111', exclude_groups=['222', '333', '222'])
    assert result['adapter_changed'] and result['config_created']
    assert (Path(result['instance_backup']) / 'adapter/plugin.py').read_bytes() == original['plugin.py']
    config = Path(result['config'])
    from test_policy import BehaviorPolicy
    policy = BehaviorPolicy(json.loads(config.read_bytes()))
    assert [(t['chat_type'], t['account_id'], t['target_id']) for t in policy.targets] == [
        ('group', '111', '*'), ('space', '111', '111')]
    assert policy.targets[0]['excluded_groups'] == ['222', '333']
    assert policy.management == [] and policy.targets[0]['cross_target_plugins'] == []
    config.write_bytes(b'{"enabled":false}')
    result = prepare.prepare(host, apply=True)
    assert not any(result[k] for k in ('written', 'adapter_changed', 'config_created'))
    assert config.read_bytes() == b'{"enabled":false}'
    assert (dest / 'config.toml').read_text() == 'port = 42'
    assert (dest / 'data.db').read_bytes() == b'keep'


@pytest.mark.parametrize('issue', ['duplicate', 'edited', 'extra', 'invalid_account', 'occupied'])
def test_refuses_conflicts_before_writing_host(setup, issue):
    host, original = setup
    dest = host / 'plugins/one'
    dest.mkdir(parents=True)
    for name, data in original.items():
        (dest / name).write_bytes(data)
    if issue == 'duplicate':
        other = host / 'plugins/two'
        other.mkdir()
        (other / '_manifest.json').write_bytes(original['_manifest.json'])
    if issue == 'edited':
        (dest / 'plugin.py').write_text('custom')
    if issue == 'extra':
        (dest / 'custom.py').write_text('custom')
    if issue == 'occupied':
        (dest / '_manifest.json').unlink()
        dest.rename(host / 'plugins/MaiBot-SnowLuma-Adapter')
    with pytest.raises(ValueError):
        prepare.prepare(host, apply=True, adapter_source=host, account='111',
                        exclude_groups=['x' if issue == 'invalid_account' else '222'])
    assert not (host / 'host.py').exists()
    assert not (host / 'config/behavior_control.json').exists()


def test_failure_in_last_step_restores_host_and_new_instance(setup, monkeypatch):
    host, _ = setup
    apply = Update.apply
    def fail_config(self, backup, rollback):
        if backup.name == 'config':
            raise OSError('disk error')
        apply(self, backup, rollback)
    monkeypatch.setattr(Update, 'apply', fail_config)
    with pytest.raises(OSError, match='disk error'):
        prepare.prepare(host, apply=True, adapter_source=host, account='111')
    assert list(host.iterdir()) == [host / 'config']


def test_failed_upgrade_restores_existing_connector(setup, monkeypatch):
    host, original = setup
    dest = host / 'plugins/snowluma'
    dest.mkdir(parents=True)
    for name, data in original.items():
        (dest / name).write_bytes(data)
    (dest / 'config.toml').write_bytes(b'keep')
    apply = Update.apply
    def fail_config(self, backup, rollback):
        if backup.name == 'config':
            raise OSError('disk error')
        apply(self, backup, rollback)
    monkeypatch.setattr(Update, 'apply', fail_config)
    with pytest.raises(OSError, match='disk error'):
        prepare.prepare(host, apply=True, adapter_source=host, account='111')
    assert (dest / 'plugin.py').read_bytes() == original['plugin.py']
    assert (dest / 'config.toml').read_bytes() == b'keep'
    assert not (dest / 'extra.py').exists() and not (host / 'host.py').exists()


def test_failed_adapter_verification_does_not_write_host(setup, monkeypatch):
    host, _ = setup
    def broken_source(*args):
        raise ValueError('hash mismatch')
    monkeypatch.setattr(prepare, 'assemble', broken_source)
    with pytest.raises(ValueError, match='hash mismatch'):
        prepare.prepare(host, apply=True, adapter_source=host, account='111')
    assert list(host.iterdir()) == [host / 'config']


def test_first_install_with_only_account(setup):
    host, _ = setup
    result = prepare.prepare(host, apply=True, adapter_source=host, account='111')
    group, space = json.loads(Path(result['config']).read_bytes())['targets']
    assert (group['target_id'], group['excluded_groups']) == ('*', [])
    assert (space['chat_type'], space['target_id']) == ('space', '111')


def register_bots(root, *directories):
    (root / 'host').mkdir(parents=True)
    with closing(sqlite3.connect(root / 'host/registry.sqlite3')) as db:
        db.execute('CREATE TABLE bots (name TEXT, directory TEXT, initialization TEXT)')
        for number, directory in enumerate(directories, 1):
            folder = root / directory / 'config'
            folder.mkdir(parents=True, exist_ok=True)
            (folder / 'bot_config.toml').touch()
            db.execute('INSERT INTO bots VALUES (?, ?, ?)', (f'Bot {number}', str(directory), 'initialized'))
        db.commit()


def test_install_uses_registered_bot_even_if_root_has_old_config(setup):
    host, _ = setup
    register_bots(host, 'bots/one')
    (host / 'config/behavior_control.json').write_bytes(b'old root config')
    result = prepare.prepare(host, apply=True, account='111', adapter_source=host)
    bot = host / 'bots/one'
    assert Path(result['config']) == bot / 'config/behavior_control.json'
    assert (bot / 'plugins/MaiBot-SnowLuma-Adapter/plugin.py').is_file()
    assert (host / 'host.py').is_file() and not (host / 'plugins').exists()
    assert (host / 'config/behavior_control.json').read_bytes() == b'old root config'
    with pytest.raises(ValueError, match='--workspace'):
        instance.select_instance(host, instance=host)


def test_multiple_bots_with_external_workspace(setup, tmp_path, monkeypatch):
    host, _ = setup
    workspace = tmp_path / 'workspace'
    external = tmp_path / 'external bot'
    register_bots(workspace, '.', external)
    monkeypatch.setenv('MAIBOT_INSTANCE_DIR', str(workspace))
    with pytest.raises(ValueError, match='--instance') as error:
        prepare.prepare(host, apply=True, account='111', adapter_source=host)
    assert str(external) in str(error.value) and not (host / 'host.py').exists()
    assert instance.select_instance(host, instance=workspace) == workspace
    assert instance.select_instance(host, instance=external) == external
    monkeypatch.setattr('builtins.input', lambda prompt: '2')
    result = prepare.prepare(host, workspace=workspace, interactive=True, apply=True, account='111', adapter_source=host)
    assert Path(result['config']).parent.parent == external
    assert not (workspace / 'plugins').exists()


def test_uninitialized_workspace_or_broken_registry_never_falls_back(setup):
    host, _ = setup
    (host / 'config/bot_config.toml').unlink()
    with pytest.raises(ValueError, match='初始化'):
        prepare.prepare(host, apply=True, account='111', adapter_source=host)
    (host / 'config/bot_config.toml').touch()
    (host / 'host').mkdir()
    (host / 'host/registry.sqlite3').write_bytes(b'broken')
    with pytest.raises(ValueError, match='登记表'):
        prepare.prepare(host, apply=True, account='111', adapter_source=host)
    assert not (host / 'plugins').exists() and not (host / 'host.py').exists()
