"""Exercise the detached reply path without retaining a live command or gateway reference."""
import asyncio

import pytest

from test_policy import policy, ROUTE
from src.plugin_runtime.behavior_policy import context
from src.plugin_runtime.behavior_policy.context import (
    TRANSPORT_KEY, contexts, current, host_payload, runner_payload, runner_scope, split_payload,
)
from src.plugin_runtime.behavior_policy.delivery import call_with_receipt
from src.plugin_runtime.behavior_policy.life import is_chat_source
from src.plugin_runtime.behavior_policy.runtime import ADAPTER


SMART = 'saberlights.smart-segmentation-plugin'
CATEYE = 'github.cateye.better-post-processing'
STREAM = 'real-session'


async def detached(p, capability, *, sent=True, stream=STREAM, source='guided_reply'):
    hook = {'hook_name': 'send_service.after_send', 'sent': sent,
            'message': {'session_id': STREAM, 'message_id': 'first'}}
    payload = {'capability': capability, 'args': {'stream_id': stream, 'maisaka_source_kind': source},
               TRANSPORT_KEY: {'reference': 'forged', 'reply_stream': stream}}

    async def child():
        return split_payload(runner_payload(payload))

    control = p.control_for('plugin.invoke_hook', hook)
    with runner_scope(host_payload('observer', hook, 'finished', control)):
        task = asyncio.create_task(child())
    request, metadata = await task
    assert not metadata['reference']
    return request['args'], metadata.get('reply_stream')


@pytest.mark.asyncio
@pytest.mark.parametrize('plugin,capability,options,eligible', [
    (SMART, 'send.text', {}, True),
    (CATEYE, 'send.emoji', {}, True),
    (CATEYE, 'send.hybrid', {}, True),
    ('other', 'send.text', {}, False),
    (SMART, 'send.emoji', {}, False),
    (SMART, 'send.text', {'sent': False}, False),
    (SMART, 'send.text', {'source': 'plugin_send'}, False),
    (SMART, 'send.text', {'stream': 'other'}, False),
])
async def test_detached_reply_requires_valid_origin(plugin, capability, options, eligible):
    p = policy()
    args, stream = await detached(p, capability, **options)

    async def send(*_):
        origin = current.get().origin
        assert origin['kind'] == 'background'
        assert is_chat_source(origin, STREAM) is eligible
        assert not is_chat_source(origin, 'other')
        with pytest.raises(PermissionError, match='BACKGROUND_TARGET_DENIED'):
            p.check_origin(origin, STREAM, p.targets[0])

    with contexts.receive('', plugin) as invocation:
        await call_with_receipt(send, plugin, capability, args, stream)
        assert current.get() is invocation
        assert not is_chat_source(invocation.origin, STREAM)


@pytest.mark.asyncio
@pytest.mark.parametrize('blocked_by', ['life', 'hush'])
async def test_recheck_sleep_and_mute_between_segments(blocked_by):
    p = policy()
    p.targets[0]['autonomous_plugins'].append(SMART)
    args, stream = await detached(p, 'send.text')
    calls = []

    async def provider(name, request):
        assert is_chat_source(request['origin'], STREAM)
        calls.append(name)
        if name == blocked_by:
            return {'decision': 'deny', 'reason': 'sleeping' if name == 'life' else 'muted'}
        return {'decision': 'allow', 'reason': 'available'}

    async def send(*_):
        with p.output('next'):
            ticket = await p.prepare(ADAPTER, {'action': 'send_group_msg', 'route': ROUTE,
                                               'connection': 'one', 'digest': 'content'})
            result = await p.final(ADAPTER, {**ticket, 'connection': 'one', 'digest': 'content'})
            assert not result['allowed'] and result['reason'].startswith(blocked_by + ':')

    p._provider = provider
    with contexts.receive('', SMART):
        await call_with_receipt(send, SMART, 'send.text', args, stream)
    assert calls == (['life'] if blocked_by == 'life' else ['life', 'hush'])


def test_no_reply_marker_for_expired_or_unrelated_task(monkeypatch):
    p = policy()
    message = {'session_id': STREAM, 'message_id': 'first'}
    args = {'hook_name': 'send_service.after_send', 'message': message, 'sent': True}
    with contexts.receive('', 'independent'):
        assert 'reply_stream' not in p.control_for('plugin.invoke_hook', args)
    control = p.control_for('plugin.invoke_hook', args)
    with runner_scope(host_payload('observer', args, 'ref', control)):
        assert 'reply_stream' not in runner_payload({'capability': 'api.call'})[TRANSPORT_KEY]
        monkeypatch.setattr(context.time, 'monotonic', lambda: float('inf'))
        assert 'reply_stream' not in runner_payload({'capability': 'send.text'})[TRANSPORT_KEY]
