"""The Host consumes a MaiWeave verdict for this action, without reading a schedule."""
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
from test_life import backend, REQUEST
from src.plugin_runtime.behavior_policy.life import LifeProvider, weave_decision


def verdict(**changes):
    return {'version': 1, 'queried_at': datetime.now(timezone.utc).isoformat(),
            'decision': 'allow', 'reason': 'available', 'behavior': 'proactive', **changes}


@pytest.mark.asyncio
@pytest.mark.parametrize('plugin,component,kind,same_chat,expected', [
    ('github.cateye.set-msg-emoji-like', 'emoji_like', 'tool', True, 'conversation'),
    ('maibot-team.snowluma-adapter', 'react_emoji', 'tool', True, 'conversation'),
    ('github.cateye.set-msg-emoji-like', 'emoji_like', 'tool', False, 'proactive'),
    ('github.cateye.set-msg-emoji-like', 'emoji_like', 'event', True, 'proactive'),
    ('github.cateye.set-msg-emoji-like', 'other', 'tool', True, 'proactive'),
    ('other', 'emoji_like', 'tool', True, 'proactive'),
])
async def test_reaction_scope(plugin, component, kind, same_chat, expected):
    manager, supervisor, entry = backend(verdict(behavior=expected))
    entry.public = True
    origin = dict(kind=kind, plugin=plugin, component=component,
                  stream_id=REQUEST['stream_id'] if same_chat else 'elsewhere')
    await LifeProvider().evaluate(manager, {**REQUEST, 'origin': origin, 'action': 'set_msg_emoji_like'})
    assert supervisor.invoke_api.await_args.args[2] == {'behavior': expected}


@pytest.mark.asyncio
@pytest.mark.parametrize('kind', ['tool', 'command'])
@pytest.mark.parametrize('same_chat', [True, False])
async def test_interactive_response_only_in_original_chat(kind, same_chat):
    behavior = 'conversation' if same_chat else 'proactive'
    manager, supervisor, entry = backend(verdict(behavior=behavior))
    entry.public = True
    origin = {'kind': kind, 'stream_id': REQUEST['stream_id'] if same_chat else 'elsewhere'}
    await LifeProvider().evaluate(manager, {**REQUEST, 'origin': origin, 'action': 'send_group_msg',
                                            'message_id': 'outgoing'})
    assert supervisor.invoke_api.await_args.args[2] == {'behavior': behavior}


@pytest.mark.parametrize('kind,action,message,expected', [
    ('host', 'platform.message', 'msg', 'conversation'),
    ('host', 'send_msg', 'msg', 'conversation'),
    ('host', 'send_group_msg', 'msg', 'conversation'),
    ('host', 'send_private_msg', 'msg', 'conversation'),
    ('host', 'send_group_msg', '', 'proactive'),
    ('background', 'send_group_msg', 'msg', 'proactive'),
    ('command', 'platform.message', 'msg', 'proactive'),
    ('tool', 'send_private_msg', 'msg', 'proactive'),
    ('host', 'send_poke', 'msg', 'proactive'),
    ('host', 'set_msg_emoji_like', 'msg', 'proactive'),
    ('host', 'send_qzone_msg', 'msg', 'proactive'),
])
@pytest.mark.asyncio
async def test_one_query_of_registered_api(kind, action, message, expected):
    manager, supervisor, entry = backend(verdict(behavior=expected))
    entry.public = True
    registry = Mock(return_value=[entry])
    supervisor.api_registry.get_apis = registry
    result = await LifeProvider().evaluate(manager, {
        **REQUEST, 'origin': {'kind': kind}, 'action': action, 'message_id': message})
    assert result == {'version': 1, 'decision': 'allow', 'reason': 'available'}
    assert all(call.kwargs['name'] == 'evaluate_behavior' for call in registry.call_args_list)
    supervisor.invoke_api.assert_awaited_once_with('ilworkcn.maiweave', 'handler', {'behavior': expected}, timeout_ms=150)


@pytest.mark.parametrize('decision,reason', [('defer','busy'), ('defer','farewell'), ('defer','sleeping'),
    ('defer','new_upstream_reason'), ('unknown','not_ready'), ('abstain','disabled')])
def test_only_explicit_permission_allows(decision, reason):
    assert weave_decision(verdict(decision=decision, reason=reason), 'proactive', 180) == {
        'version': 1, 'decision': 'deny', 'reason': reason}


@pytest.mark.parametrize('changes', [
    {'version': True}, {'version': 2}, {'behavior': 'conversation'}, {'decision': 'unexpected'},
    {'decision': 'allow', 'reason': 'not_ready'}, {'reason': ''}, {'queried_at': None},
    {'queried_at': 'unreadable'}, {'queried_at': '2026-11-23T12:00:00'},
])
def test_wrong_contract_never_allows(changes):
    with pytest.raises(RuntimeError):
        weave_decision(verdict(**changes), 'proactive', 180)


@pytest.mark.parametrize('seconds', [-181, 6])
def test_stale_or_future_verdict(seconds):
    at = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    result = weave_decision(verdict(queried_at=at.isoformat()), 'proactive', 180)
    assert (result['decision'], result['reason']) == ('deny', 'life_state_stale')


@pytest.mark.asyncio
async def test_public_api_only_for_maiweave():
    manager, _, entry = backend(verdict())
    with pytest.raises(RuntimeError):
        await LifeProvider().evaluate(manager, REQUEST)
    entry.public = True
    with pytest.raises(RuntimeError):
        await LifeProvider(protocol='decision_v1').evaluate(manager, REQUEST)
    with pytest.raises(ValueError):
        LifeProvider.from_config({'life_provider': {'plugin_id': 'other'}})


@pytest.mark.asyncio
@pytest.mark.parametrize('chat,plugin,action,expected', [
    ('group', 'chartyr.maiwork', 'send_msg', 'allow'),
    ('private', 'unknown.new-plugin', 'platform.message', 'allow'),
    ('group', 'unknown.new-plugin', 'send_group_forward_msg', 'allow'),
    ('private', 'unknown.new-plugin', 'upload_private_file', 'allow'),
    ('group', 'unknown.new-plugin', 'upload_group_file', 'allow'),
    ('group', 'unknown.new-plugin', 'set_msg_emoji_like', 'allow'),
    ('group', 'unknown.new-plugin', 'group_poke', 'allow'),
    ('private', 'unknown.new-plugin', 'friend_poke', 'allow'),
    ('group', 'ilworkcn.maiweave', 'send_msg', 'deny'),
    ('private', 'ilworkcn.maiweave', 'send_private_msg', 'deny'),
    ('space', 'unknown.new-plugin', 'send_qzone_msg', 'deny'),
    ('space', 'ilworkcn.maiweave', 'send_qzone_msg', 'deny'),
    ('group', '', 'send_msg', 'deny'),
])
async def test_busy_scope_without_reply_tag(chat, plugin, action, expected):
    manager, supervisor, entry = backend(verdict(decision='defer', reason='busy'))
    entry.public = True
    result = await LifeProvider().evaluate(manager, {
        **REQUEST, 'route':{**REQUEST['route'], 'chat_type':chat}, 'action':action,
        'origin':{'kind':'background', 'plugin':plugin}, 'message_id':'result'})
    assert result['decision'] == expected
    supervisor.invoke_api.assert_awaited_once_with('ilworkcn.maiweave', 'handler', {'behavior':'proactive'}, timeout_ms=150)


@pytest.mark.parametrize('decision,reason', [
    ('defer','sleeping'), ('defer','farewell'), ('defer','new_reason'), ('unknown','busy'),
    ('abstain','busy'), ('unknown','not_ready'), ('abstain','disabled'),
])
def test_other_stops_apply_to_delivery(decision, reason):
    res = weave_decision(verdict(decision=decision, reason=reason), 'delivery', 180)
    assert (res['decision'], res['reason']) == ('deny', reason)


def test_busy_cannot_override_invalid_or_expired_state():
    stale = datetime.now(timezone.utc) - timedelta(seconds=181)
    busy = verdict(decision='defer', reason='busy')
    assert weave_decision({**busy, 'queried_at': stale.isoformat()}, 'delivery', 180)['reason'] == 'life_state_stale'
    for invalid in ({'behavior':'conversation'}, {'version':2}, {'decision':'deny'}, {'queried_at':None}):
        with pytest.raises(RuntimeError):
            weave_decision({**busy, **invalid}, 'delivery', 180)


@pytest.mark.asyncio
async def test_private_decision_provider_still_controls_its_own_busy_state():
    refusal = {'version':1, 'decision':'deny', 'reason':'busy'}
    manager, _, _ = backend(refusal)
    provider = LifeProvider(plugin_id='other.life', protocol='decision_v1')
    request = {**REQUEST, 'origin':{'kind':'background', 'plugin':'chartyr.maiwork'}, 'action':'send_msg'}
    assert await provider.evaluate(manager, request) == refusal
