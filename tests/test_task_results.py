"""Detached task results can carry conversation identity but never caller authority."""
import asyncio
from unittest.mock import patch

import pytest
from test_policy import policy
from src.plugin_runtime.behavior_policy.context import (
    contexts, current, host_payload, runner_payload, runner_scope, split_payload, TRANSPORT_KEY,
)
from src.plugin_runtime.behavior_policy.delivery import call_with_receipt
from src.plugin_runtime.behavior_policy.life import is_chat_source


async def detached(plugin, component, kind, capability, stream='original', incoming=None):
    gate = asyncio.Event()

    async def child():
        await gate.wait()
        payload = runner_payload({'capability':capability, 'args':{'stream_id':stream},
                                  TRANSPORT_KEY:{'reference':'stale','result_tag':'forged'}})
        return split_payload(payload)

    origin = {'kind':kind,'stream_id':'original','actor':'admin'} if not incoming else None
    with contexts.issue(plugin, 'plugin.invoke_'+kind, component, origin) as reference:
        with runner_scope(host_payload(component, incoming or {}, reference, {'enabled':True})):
            task = asyncio.create_task(child())
    gate.set()
    request, metadata = await task
    assert metadata['reference'] == '' and reference not in contexts.entries
    assert metadata.get('result_tag') != 'forged'
    return request['args'], metadata.get('result_tag')


@pytest.mark.asyncio
@pytest.mark.parametrize('kind,plugin,component,capability,eligible', [
    ('tool','maimai-drawpic-plugin','draw','send.image',True),
    ('tool','maimai-drawpic-plugin','edit_image','send.text',True),
    ('command','maimai-drawpic-plugin','draw_command','send.image',True),
    ('tool','ilworkcn.maiweave','maiweave_show_life','send.image',True),
    ('tool','ilworkcn.maiweave','maiweave_show_life','send.text',True),
    ('tool','ilworkcn.maiweave','maiweave_create_plan','send.text',False),
    ('tool','chartyr.maiwork','maiwork_handoff','send.hybrid',False),
    ('command','wardrobe','query','send.forward',True),
    ('command','fixture','example','api.call',False),
    ('command','fixture','example','send.command',False),
    ('tool','fixture','example','send.custom',False),
    ('background','fixture','timer','send.image',False),
])
async def test_detached_chat_output(kind, plugin, component, capability, eligible):
    args, tag = await detached(plugin, component, kind, capability)
    async def capture(*_):
        origin = current.get().origin
        assert origin['kind'] == 'background' and 'actor' not in origin
        assert not is_chat_source(origin, 'another')
        return is_chat_source(origin, 'original')
    with contexts.receive('',plugin):
        assert await call_with_receipt(capture,plugin,capability,args,result_tag=tag) is eligible
        assert not is_chat_source(current.get().origin, 'original')
        assert not await call_with_receipt(capture,plugin,capability,{'stream_id':'another'},result_tag=tag)
        assert not await call_with_receipt(capture,plugin,capability,args,result_tag='fabricated')
        with patch('src.plugin_runtime.behavior_policy.context.time.monotonic', return_value=float('inf')):
            assert not await call_with_receipt(capture,plugin,capability,args,result_tag=tag)
    with contexts.receive('','other'):
        assert not await call_with_receipt(capture,'other',capability,args,result_tag=tag)


@pytest.mark.asyncio
async def test_work_outbox_binds_only_original_reply():
    message = {'session_id':'original','message_id':'-321','processed_plain_text':'/mw 帮助'}
    args, tag = await detached('chartyr.maiwork','maiwork_intake','hook','send.hybrid',
                               incoming={'hook_name':'chat.receive.after_process','message':message})
    args['segments'] = [{'type':'reply','data':{'target_message_id':'-321'}},{'type':'text','content':'answer'}]
    assert contexts.matches_result(tag,'chartyr.maiwork','send.hybrid',args)
    args['segments'][0]['data']['target_message_id']='-322'
    assert not contexts.matches_result(tag,'chartyr.maiwork','send.hybrid',args)
    assert not contexts.matches_result(tag,'chartyr.maiwork','send.text',args)


@pytest.mark.asyncio
async def test_detached_output_still_requires_background_permission():
    p = policy()
    args, tag = await detached('fixture','draw','tool','send.image')
    async def capture(*_):
        assert is_chat_source(current.get().origin,'original')
        p.check_origin(current.get().origin, 'original', p.targets[0])
    with contexts.receive('', 'fixture'), pytest.raises(PermissionError, match='BACKGROUND_TARGET_DENIED'):
        await call_with_receipt(capture,'fixture','send.image',args,result_tag=tag)



@pytest.mark.asyncio
async def test_two_sends_keep_individual_outcomes():
    async def send(*_):
        current.get().results.append({'action_id':'second','state':'denied','reason':'life:busy'})
        return {'sent':False,'error':None}
    with contexts.receive('', 'fixture') as invocation:
        invocation.results.append({'action_id':'first','state':'confirmed'})
        result = await call_with_receipt(send,'fixture','send.image',{'return_details':True})
        assert result == {'sent':False,'error':'life:busy','behavior_state':'not_submitted'}
        assert len(invocation.results)==2


@pytest.mark.asyncio
@pytest.mark.parametrize('plugin,component,hook,text,eligible', [
    ('ilworkcn.maiweave','maiweave_status','after','/织生活 状态',True),
    ('ilworkcn.maiweave','maiweave_status','after','起床啦',False),
    ('maimai-drawpic-plugin','prefixed_draw_command_fallback','before','@麦麦 /绘图 文生图 猫',True),
    ('maimai-drawpic-plugin','source_image_cache_handler','before','@麦麦 /绘图 文生图 猫',False),
    ('chartyr.maiwork','maiwork_intake','after','普通消息',False),
])
async def test_only_command_hooks_receive_a_tag(plugin,component,hook,text,eligible):
    _,tag = await detached(plugin,component,'hook','send.text',incoming={
        'hook_name': f'chat.receive.{hook}_process',
        'message': {'session_id':'original','message_id':'100','processed_plain_text':text}})
    assert bool(tag) is eligible
