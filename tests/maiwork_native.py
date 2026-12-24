"""Exercise the upstream plugin through its registered message hook."""
import json
import socket
import sqlite3
from contextlib import closing
from types import SimpleNamespace


def configure(work, configs):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    if (work/'plugins/drawpic').exists():
        configs['drawpic'] = {'plugin': {'enabled': True, 'config_version': '2.58.0'}}
    if (work/'plugins/corpus').exists():
        configs['corpus'] = {'plugin': {'enabled': True, 'config_version': '1.2.0'}}
    configs['maiwork'] = {
        'plugin': {'enabled': True, 'config_version': '0.5.4'},
        'groups': {'serve': [{'group': 'qq:987654321'}]},
        'approval': {'admins': ['qq:10003'], 'auto_review': False},
        'console': {'listen': f'127.0.0.1:{port}', 'update_check': False, 'herenow_share': False},
        'environments': {'railway': False, 'freestyle': False, 'workspace_root': str(work / 'workspaces')},
        'storage': {'data_dir': str(work / 'maiwork-data')},
        'jev': {'enabled': False},
    }


async def check_commands(values):
    from src.plugin_runtime.hook_payloads import serialize_session_message

    c = SimpleNamespace(**values)
    assert 'chartyr.maiwork' in c.supervisor._registered_plugins
    inspected = await c.supervisor.inspect_plugin_config('chartyr.maiwork')
    assert not inspected.config_error, inspected.config_error
    for message_id, actor, expected in [('-801', '10001', '只有'), ('-802', '10003', '没找到请求')]:
        before = len(c.writes)
        message = c.raw('/mw 批准 R-fixture', actor)
        message.message_id = message_id
        await c.manager.invoke_hook('chat.receive.after_process', message=serialize_session_message(message))

        async def replied():
            return any(expected in json.dumps(row['params'], ensure_ascii=False) for row in c.writes[before:])
        await c.wait(replied)
    c.cases.append('original_maiwork_group_approver_and_identity_admin_receive_distinct_qq_replies')
    if (c.work/'plugins/drawpic').exists():
        from routing_native import check_routing
        await check_routing(c)


async def check_paused_reply(c, message_id):
    """Wait until MaiWork itself has attempted delivery on the fake QQ route."""
    from src.plugin_runtime.hook_payloads import serialize_session_message

    message = c.raw('/mw 批准 R-fixture', '10003')
    message.message_id = message_id
    before = len(c.writes)
    await c.manager.invoke_hook('chat.receive.after_process', message=serialize_session_message(message))
    db = (c.work / 'maiwork-data/maiwork.db').as_uri() + '?mode=ro'
    async def attempted():
        with closing(sqlite3.connect(db, uri=True)) as conn:
            row = conn.execute('SELECT status, error FROM outbox WHERE key=?', ('cmd:' + message_id,)).fetchone()
        return row and row[0] in ('pending', 'failed', 'uncertain') and row[1]

    await c.wait(attempted)
    assert len(c.writes) == before, c.writes[before:]


async def check_queued_delivery(c):
    """Seed an already due retry in the isolated database, with no current command or reply tag."""
    import asyncio
    import time

    db = c.work / 'maiwork-data/maiwork.db'
    key = 'fixture:independent_delivery'
    body = 'isolated outbox result'
    start = len(c.writes)
    now = time.time()
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("""INSERT INTO outbox
            (key,group_id,kind,payload,status,attempts,not_before,created,updated)
            VALUES (?, '987654321', 'text', ?, 'pending', 1, ?, ?, ?)""",
            (key, json.dumps(dict(text=body, push_kind='awaited_delivery')), now-1, now-301, now-301))

    async def attempted():
        with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as conn:
            row = conn.execute('SELECT status, attempts, error FROM outbox WHERE key=?', (key,)).fetchone()
        if row[0] in ('pending', 'sending'):
            return False
        assert row[:2] == ('sent', 2), row
        return True

    # MaiWork polls its persistent queue every 30 seconds. Do not wake it with a command.
    async with asyncio.timeout(45):
        while not await attempted():
            await asyncio.sleep(.2)
    assert sum(body in json.dumps(row['params']) for row in c.writes[start:]) == 1
    c.cases.append('maiwork_persisted_retry_without_command_delivered_once_while_studying')
