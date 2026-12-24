"""Use the pinned MaiWork checkout with an isolated store and deterministic model replies."""
import asyncio
from datetime import datetime
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace, ModuleType
from unittest.mock import AsyncMock
import os
import sys

import pytest
from test_policy import ROUTE  # select the Host under test
from src.plugin_runtime.behavior_policy.maiwork import bind_maiwork
from src.plugin_runtime.behavior_policy.tool_routing import handoff_sources

GID = '900000001'
NOW = 1790402700
SELFIE = '黑姐姐，帮我画一张自拍照'


def test_handoff_requires_current_source():
    def message(mid, text, age=0):
        return SimpleNamespace(message_id=mid, processed_plain_text=text, timestamp=datetime.fromtimestamp(NOW-age))
    assert not handoff_sources([], NOW)
    assert handoff_sources([
        message('old', '做调研', 10800), message('art', SELFIE), message('cmd', '/mw'),
        message('like', '给这条消息贴个赞'), message('', '没有编号'), message('now', '做一份调研报告'),
        message('later', '每天晚上八点提醒我发自拍'),
    ], NOW) == {'now', 'later'}


@pytest.fixture
def work(tmp_path, monkeypatch):
    source = Path(os.environ.get('MAIWORK_SOURCE', Path(__file__).resolve().parents[2]/'.implementation/vendor/MaiWork'))
    if not source.is_dir():
        pytest.skip('Set MAIWORK_SOURCE to the pinned checkout')
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    monkeypatch.delenv('TYPESAFE_API_KEY', raising=False)
    monkeypatch.delenv('TYPESAFE_KEY_FILE', raising=False)
    package = '_test_work_intake'
    module = ModuleType(package)
    module.__path__ = [str(source.resolve())]
    monkeypatch.setitem(sys.modules, package, module)
    meta = SimpleNamespace(module_name=package, version='0.17.1')
    bind_maiwork(meta)
    bind_maiwork(meta)
    def mod(name):
        return import_module(f'{package}.maiwork.{name}')
    monkeypatch.setattr(mod('clock'), 'now', lambda: NOW)
    settings, problems = mod('config').load_settings({
        'plugin': {'enabled': True}, 'groups': {'serve': [{'group': 'qq:' + GID}]},
    })
    assert not problems
    def get_settings():
        return settings
    fakes = import_module(f'{package}.tests.fakes')
    host, models = fakes.FakeHost(), fakes.FakeModelsQueue()
    store = mod('store').Store(tmp_path/'maiwork.db')
    store.migrate()
    try:
        tasks = mod('tasks').Tasks(store, get_settings)
        goals = mod('goals').Goals(store, get_settings)
        approvals = mod('approvals').Approvals(store, get_settings, tasks, goals)
        profiles = mod('app')._import_profiles_cls()(store, host, models, get_settings)
        profiles.set_request_deps(approvals=approvals, goals=goals, outbox=object())
        commands = mod('commands').Commands(store, approvals, tasks, goals, None, host, get_settings)
        yield SimpleNamespace(mod=mod, store=store, models=models, host=host, approvals=approvals,
                              profiles=profiles, commands=commands)
    finally:
        store.close()


@pytest.mark.parametrize('auto', [False, True])
def test_history_cannot_create_work(work, auto):
    w = work
    if auto:
        w.approvals._group_approvals.save(GID, w.mod('group_approval').GroupApproval(exempt_group=True))
    def msg(mid, age, text, bot=False):
        return w.mod('host').Msg(id=mid, ts=NOW-age, text=text, user_id='bot' if bot else 'u1',
                                 user_name='MaiBot' if bot else '阿一', is_bot=bot,
                                 is_at=False, is_picture=False, reply_to='')
    messages = [msg('old',10800,SELFIE), msg('sent',10700,'发给你啦',True),
                msg('thanks',10680,'收到了'), msg('chat',8100,'今天聊了摄影'), msg('query',4,'/mw')]
    w.profiles._host = type(w.host)(messages)
    w.profiles.ensure_group(GID)
    with w.store.tx() as conn:
        conn.execute("UPDATE groups SET session_id='sess-1', last_refresh_ts=?, profile_ready_ts=?,"
                     "cursor_ts=?, read_since=? WHERE group_id=?", (NOW-11000,NOW-13000,NOW-11000,NOW-13000,GID))
    asyncio.run(w.commands._dispatch(GID, 'u1', '阿一', ['/mw']))
    assert not w.models.calls
    w.models.reply_queue.append('新增 | recent | 群里聊摄影 | 4\n请求 | 1 | prepare | 画自拍 | '
                                '\n请求 | 4 | goal | 跟踪摄影 | ')
    assert asyncio.run(w.profiles.tick(GID)).refreshed
    assert SELFIE in w.models.calls[0][1][1]['content']
    db = w.store.read()
    assert db.execute('SELECT count(*) FROM profile_entries').fetchone()[0] == 1
    for table in ('pending_asks', 'requests', 'tasks'):
        assert not db.execute(f'SELECT 1 FROM {table}').fetchone()
    w.host.message_by_id = AsyncMock(return_value={'processed_plain_text':SELFIE})
    for _ in range(2):
        asyncio.run(w.commands._dispatch(GID, 'u1', '阿一', ['/mw','do'], raw='/mw do',
                                         message_id='explicit', reply_to='old'))
    rows = db.execute('SELECT message_id, quote FROM requests').fetchall()
    assert [tuple(row) for row in rows] == [('explicit', SELFIE)]
    assert db.execute('SELECT count(*) FROM tasks').fetchone()[0] == int(auto)


def test_recovery_keeps_real_pending_but_filters_legacy_and_dedicated(work):
    w = work
    pa = w.profiles.pending_asks
    for mid, text in [('art', SELFIE), ('past', '整理一份清单'), ('live','帮我写调研报告')]:
        pa.record_pending(GID, dict(message_id=mid, user_id='u1', text=text), '收到 @，等判断')
    pa.decide(GID, 'past', dict(kind='prepare', title='旧记录', via=w.profiles._ASK_VIA))
    with w.store.tx() as conn:
        conn.execute("UPDATE pending_asks SET first_seen=?, ts=?", (NOW-3700,NOW-3700))
    w.models.reply_queue.append('{"asks":[{"i":1,"kind":"prepare","title":"调研报告"}]}')
    assert asyncio.run(w.profiles.recover_pending_asks(GID)) == 1
    assert pa.get(GID, 'art')['state'] == 'none'
    assert pa.get(GID, 'past')['state'] == 'screened'
    assert pa.get(GID, 'live')['state'] == 'completed'
    assert [r[0] for r in w.store.read().execute('SELECT message_id FROM requests')] == ['live']
