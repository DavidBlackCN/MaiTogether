"""Latest pinned upstream MaiWeave + real Host/Runner, without Vita installed."""
import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from native_scenario import HUSH, IDENTITY, POKE, CATEYE, ADAPTER
VITA='davidblackcn.maibot-maivita-plugin'
COORD='davidblackcn.maibot-maicoordinate-plugin'

WEAVE='ilworkcn.maiweave'


async def check_host(c):
    from src.llm_models.model_client.base_client import ClientRegistry
    from src.plugin_runtime.capabilities.data import RuntimeDataCapabilityMixin
    from src.plugin_runtime.transport.base import MAX_FRAME_SIZE
    registry = ClientRegistry()
    client = SimpleNamespace(aclose=AsyncMock())
    registry._store_cached_client("fixture", client)
    registry.retain_client(client)
    registry.retain_client(client)
    registry.clear_client_instance_cache()
    assert registry._lookup_cached_client("fixture") is None
    await asyncio.sleep(0)
    registry.release_client(client)
    registry.clear_client_instance_cache()
    await asyncio.sleep(0)
    client.aclose.assert_not_called()
    registry.release_client(client)
    await asyncio.sleep(0)
    client.aclose.assert_awaited_once()
    c.cases.append('hot_reload_closes_client_only_after_last_request')

    cap = RuntimeDataCapabilityMixin()
    manager = SimpleNamespace(emojis=list(range(60)))
    item = dict(base64="A" * 720_000, description="描述", emotion="开心")
    with patch("src.emoji_system.emoji_manager.emoji_manager", manager), patch.object(
            cap, "_serialize_emoji_payload", return_value=item) as serialize:
        async def sample(count):
            result = await cap._cap_emoji_get_random("fixture", "emoji.get_random", {"count": count})
            assert result["success"], result.get("error")
            return result["emojis"]
        assert len(await sample(2)) == 2
        batch = await sample(60)
        assert 0 < len(batch) < 60 and len(batch)*720_000 < MAX_FRAME_SIZE
        serialize.side_effect = [dict(item,base64="A"*MAX_FRAME_SIZE), item]
        assert await sample(2) == [item]
    c.cases.append('emoji_sample_bounded_skips_oversized_entry')


async def run_cases(values):
    c=SimpleNamespace(**values)
    from src.plugin_runtime.behavior_policy.runtime import get_policy
    from src.platform_io.manager import get_platform_io_manager
    from src.platform_io.types import RouteKey
    from src.plugin_runtime.hook_payloads import serialize_session_message
    policy=get_policy()
    if os.environ.get('POST_PROCESSING_TEST') == '1':
        await check_host(c)
        for plugin in ('github.cateye.better-post-processing', 'saberlights.smart-segmentation-plugin'):
            assert plugin in c.supervisor._registered_plugins
            inspected = await c.supervisor.inspect_plugin_config(plugin)
            assert not inspected.config_error, (plugin, inspected.config_error)
        c.cases.append('cateye_and_smart_segmentation_actual_runner_coexist')
    assert VITA not in c.supervisor._registered_plugins and COORD not in c.supervisor._registered_plugins
    assert not (c.work/'plugins/maibot-maivita-plugin').exists()
    assert {WEAVE,HUSH,IDENTITY,POKE,CATEYE,ADAPTER} <= set(c.supervisor._registered_plugins)
    for plugin in (WEAVE,HUSH,IDENTITY):
        inspected=await c.supervisor.inspect_plugin_config(plugin)
        assert not inspected.config_error,(plugin,inspected.config_error)
    async def ready(): return bool(get_platform_io_manager().resolve_drivers(RouteKey('qq','123456789',None)))
    await c.wait(ready)
    if os.environ.get('POST_PROCESSING_TEST') == '1':
        from src.plugin_runtime.integration import get_plugin_runtime_manager
        import json
        from src.plugin_runtime.component_query import component_query_service
        from src.core.tooling import ToolAvailabilityContext
        specs = component_query_service.get_llm_available_tool_specs(ToolAvailabilityContext(
            platform='qq', is_group_chat=True, stream_id=c.stream, session_id=c.stream,
            group_id='987654321', user_id='10001'))
        assert specs['emoji_like'].metadata['visibility'] == 'visible', specs['emoji_like']
        assert 'react_emoji' not in specs
        async def discovered():
            return bool(c.supervisor.api_registry.get_apis(
                plugin_id=ADAPTER, name='adapter.onebot.raw.get_group_info', version='1',
                enabled_only=True, session_id=c.stream))
        await c.wait(discovered)
        assert 'get_supported_actions' in c.all_calls
        assert (await c.probe('api', '_get_group_notice', {'group_id': 987654321}))['success']
        assert '_get_group_notice' in c.all_calls
        assert not (await c.probe('api', 'unreviewed_extension'))['success']
        assert 'unreviewed_extension' not in c.all_calls
        c.cases.append('auto_discovery_preserves_notice_read_and_rejects_unreviewed_extension')
        segments = ['早上好呀', '今天读了几页书，', '准备休息一下再继续。']
        response = ''.join(segments)
        model_calls = []
        async def segmentation_model(plugin_id, capability, args):
            assert plugin_id == 'saberlights.smart-segmentation-plugin'
            model_calls.append(plugin_id)
            return {'success': True, 'response': json.dumps(segments), 'model_name': 'local-fake'}
        c.supervisor.capability_service.register_capability('llm.generate', segmentation_model)
        try:
            manager = get_plugin_runtime_manager()
            await manager.invoke_hook('maisaka.replyer.after_response', response=response, session_id=c.stream,
                                      reply_tool_args={})
            result = await manager.invoke_hook('maisaka.reply.before_post_process', response=response,
                session_id=c.stream, reply_message_id='-999', reply_tool_args={},
                skip_post_process=False, enable_splitter=True, enable_chinese_typo=True)
            assert model_calls == ['saberlights.smart-segmentation-plugin'], model_calls
            assert result.kwargs['skip_post_process'] is True, result
            assert result.kwargs['response'] == response, result
        finally:
            c.supervisor.capability_service.register_capability('llm.generate', c.model)
        c.cases.append('smart_segmentation_claims_reply_and_cateye_preserves_text')
        from src.services.send_service import text_to_stream
        await c.call(WEAVE, 'acceptance_state', {'kind': 'study'})
        start = len(c.writes)
        assert await text_to_stream(response, c.stream)
        async def complete():
            return len(c.writes) >= start + len(segments)
        await c.wait(complete)
        messages = [row['params']['message'] for row in c.writes[start:]]
        assert [''.join(part['data']['text'] for part in parts if part['type'] == 'text')
                for parts in messages] == segments, messages
        await c.call(WEAVE, 'acceptance_state')
        c.cases.append('study_sends_all_three_reply_segments_in_order')
    c.cases.append('maiweave_actual_runner_without_vita_or_coordinate')
    request={'category':'social','stream_id':c.stream,'route':dict(policy.targets[0]),'origin':{'kind':'host'}}
    async def decision(category='social'):
        return await policy._provider('life',{**request,'category':category})
    async def seed(**kwargs): return await c.call(WEAVE,'acceptance_state',kwargs)
    async def publish(suffix): return await c.call(WEAVE, 'acceptance_delivery', {'suffix': suffix})
    policy.targets.append({'platform': 'qq', 'account_id': '123456789', 'scope': None,
        'chat_type': 'space', 'target_id': '123456789', 'providers': ['life'],
        'autonomous_plugins': [WEAVE], 'cross_target_plugins': [WEAVE]})
    assert (await decision())['decision']=='allow'
    if policy.behavior_enabled:
        assert await c.probe()
        assert (await c.probe('api'))['success']
        n=len(c.writes)
        await c.tool('emoji_like',{'stream_id':c.stream,'target_message_id':'-999','emoji':'76'})
        assert len(c.writes)==n+1
        if os.environ.get('POST_PROCESSING_TEST') != '1':
            await c.tool('react_emoji',{'message_id':'-999','emoji_id':128512})
            assert len(c.writes)==n+2
    c.cases.append('public_behavior_api_controls_actual_tools')
    assert (await c.call(WEAVE, 'acceptance_delivery', {'mode': 'message', 'stream_id': c.stream}))['sent'] is True
    async def check_image(allowed):
        before = len(c.writes)
        result = await c.call(WEAVE, 'acceptance_delivery', {'mode': 'image', 'stream_id': c.stream})
        assert bool(result.get('sent')) == allowed, result
        assert len(c.writes) == before + int(allowed), c.writes[before:]
        if allowed:
            assert any(part['type'] == 'image' for part in c.writes[-1]['params']['message'])
    await check_image(True)
    result = await publish('normal')
    assert result['status'] == '已发布', result
    c.faults['client'] = 'NapCat'
    try:
        writes = len(c.writes)
        result = await publish('napcat')
        assert result['status'] == '发布失败' and '登录信息' in result['error'], result
        assert 'get_cookies' not in c.all_calls and len(c.writes) == writes
    finally:
        del c.faults['client']
    c.cases.append('napcat_diary_cannot_read_account_cookies')
    await seed(kind='sleep'); n = len(c.writes)
    await check_image(False)
    if os.environ.get('MAIWORK_TEST') == '1':
        from maiwork_native import check_paused_reply
        await check_paused_reply(c, '-803')
        c.cases.append('original_maiwork_processes_command_asleep_without_qq_output')
    result = await publish('sleep')
    assert result['status'] == '发布失败' and 'life:sleeping' in result['error'], result
    assert len(c.writes) == n
    await seed()
    assert (await c.command('/maihush mute 5m'))[0]
    await check_image(False)
    c.cases.append('maiweave_sdk_image_delivered_awake_and_blocked_asleep_or_muted')
    if os.environ.get('MAIWORK_TEST') == '1':
        await check_paused_reply(c, '-804')
        c.cases.append('original_maiwork_reply_blocked_in_muted_group')
    assert (await publish('group-muted'))['status'] == '已发布'
    assert (await c.command('/maihush unmute'))[0]
    c.faults['drop'] = 'send_qzone_msg'
    result = await publish('unknown')
    c.faults['drop'] = ''
    assert result['status'] == '待核对', result
    n = len(c.writes)
    assert (await publish('unknown'))['status'] == '待核对'
    assert len(c.writes) == n
    c.cases.append('maiweave_real_sdk_delivery_space_sleep_hush_unknown')
    entered, release = asyncio.Event(), asyncio.Event()
    async def reply_fixture(plugin_id, capability, args):
        entered.set()
        await release.wait()
        return {'success': True, 'text': 'isolated generated life sharing'}
    c.supervisor.capability_service.register_capability('maisaka.reply.generate', reply_fixture)
    task = asyncio.create_task(c.call(WEAVE, 'acceptance_share', {'stream_id': c.stream}))
    await asyncio.wait_for(entered.wait(), 4)
    await seed(kind='sleep'); n = len(c.writes)
    release.set()
    rows = await task
    assert rows[-1]['outcome'] == '发送失败', rows
    assert len(c.writes) == n
    await seed()
    c.cases.append('upstream_share_generation_sleep_race_blocked_before_submission')
    async def check_outbound(kind, chat_allowed, active_allowed, **settings):
        await seed(kind=kind, **settings)
        for behavior, expected in [('conversation', chat_allowed), ('proactive', active_allowed)]:
            verdict = await c.call(WEAVE, 'evaluate_behavior', {'behavior': behavior})
            assert (verdict['decision'] == 'allow') == expected, (kind, behavior, verdict)
        before = len(c.writes)
        batch = await get_platform_io_manager().send_message(c.raw('ordinary host reply'), RouteKey('qq', '123456789', None))
        assert len(c.writes) == before + int(chat_allowed), (kind, batch)
        before = len(c.writes)
        delivered = active_allowed or kind in ('work', 'study')
        assert bool(await c.probe()) == delivered, kind
        assert bool((await c.probe('api'))['success']) == delivered, kind
        await c.tool('emoji_like', {'stream_id': c.stream, 'target_message_id': '-999', 'emoji': '76'})
        assert len(c.writes) == before + 2 * int(delivered) + int(chat_allowed), (kind, c.writes[before:])
        if chat_allowed:
            assert c.writes[-1]['action'] == 'set_msg_emoji_like'
            assert str(c.writes[-1]['params']['message_id']) == '-999'

    for kind in ('work', 'study'):
        await check_outbound(kind, True, False)
        await check_image(False)
        before = len(c.writes)
        assert (await publish(kind))['status'] == '发布失败'
        assert len(c.writes) == before
    c.cases.append('busy_permits_plugin_text_poke_and_reaction_but_not_life_sharing_or_space')
    if os.environ.get('MAIWORK_TEST') == '1':
        from maiwork_native import check_queued_delivery
        await check_queued_delivery(c)
    await seed(kind='work')
    assert (await c.command('/maihush mute 5m'))[0]
    before = len(c.writes)
    assert not await c.probe()
    assert not (await c.probe('api'))['success']
    assert len(c.writes) == before
    assert (await c.command('/maihush unmute'))[0]
    c.cases.append('busy_plugin_delivery_still_checks_hush')
    await check_outbound('travel', True, True)
    async def check_delayed(kind, *, fail=False, muted=False):
        await seed(kind='work')
        args = {'stream_id': c.stream, 'fail': fail}
        event_id = await c.call(WEAVE, 'acceptance_delayed_image', args)
        call = await c.tool('maiweave_show_life', dict(stream_id=c.stream, action='send',
                            experience_id=event_id, framing='当时的画面'))
        assert call.success, call
        await seed(kind=kind)
        if muted:
            assert (await c.command('/maihush mute 5m'))[0]
        before = len(c.writes)
        status = await c.call(WEAVE, 'acceptance_delayed_image', {**args, 'release': True})
        allowed = kind != 'sleep' and not muted
        assert status == ('sent' if allowed else 'blocked'), (status, kind, list(policy.audit)[-2:])
        assert len(c.writes) == before + int(allowed), c.writes[before:]
        if allowed:
            assert any(x['type'] == ('text' if fail else 'image') for x in c.writes[-1]['params']['message'])
        if muted:
            assert (await c.command('/maihush unmute'))[0]
    await seed(kind='work')
    before = len(c.writes)
    forwarded = await c.command('/forward_test')
    assert forwarded[0] and len(c.writes) == before + 1, (forwarded, c.writes[before:])
    assert c.writes[-1]['action'] == 'send_group_forward_msg', c.writes[-1]
    c.cases.append('command_forward_as_busy_conversation')
    await check_delayed('work')
    await check_delayed('study', fail=True)
    await check_image(False)  # same stream, independent API, no inherited result
    c.cases.append('delayed_life_photo_and_failure_notice_while_busy_no_unrelated_send')
    await check_delayed('sleep')
    await check_delayed('work', muted=True)
    c.cases.append('delayed_photo_respects_sleep_and_mute_after_tool_returns')
    await check_outbound('sleep', False, False)
    await check_outbound('sleep', True, False, nap_quiet=False)
    c.cases.append('nap_setting_allows_only_ordinary_reply_and_quiet_sleep_blocks_both')
    # Native reception hook can wake without a model.
    await seed(kind='sleep')
    await c.call(WEAVE,'acceptance_person',{'stream_id':c.stream,'user_id':'10001'})
    await c.manager.invoke_hook('chat.receive.after_process',message=serialize_session_message(c.raw('今天心情不好，陪陪我')))
    status=await c.call(WEAVE,'get_life_status')
    assert status['awake_until'],status
    assert (await decision())['decision']=='allow'
    c.cases.append('upstream_keyword_wake_without_planner')
    replies = await c.call(WEAVE, 'acceptance_farewell', {'stream_id': c.stream})
    assert [item['action'] for item in replies] == ['continue', 'abort']
    assert (await decision())['reason'] == 'farewell'
    reply = await policy._provider('life', {**request, 'action': 'platform.message', 'message_id': 'reply'})
    assert reply['decision'] == 'allow'
    before = len(c.writes)
    assert not (await c.probe('api'))['success']
    assert (await publish('farewell'))['status'] == '发布失败'
    assert len(c.writes) == before
    c.cases.append('farewell_scopes_reply_and_defers_third_party_actions')
    gap=await c.call(WEAVE,'acceptance_expire_wake')
    assert gap['internal_sleeping'] and not gap['status']['sleeping']
    assert gap['status']['current'] is None and gap['status']['awake_until'] is None
    assert gap['status']['effective_sleeping'] and gap['status']['sleep_until']
    assert gap['behavior']['decision']=='defer' and gap['behavior']['reason']=='sleeping'
    assert gap['read_only']
    assert (await decision())['reason']=='sleeping'
    n=len(c.writes)
    assert not (await c.probe('api'))['success']
    await c.tool('react_emoji',{'message_id':'-999','emoji_id':128512})
    assert len(c.writes)==n
    c.cases.append('expired_real_wake_reports_effective_sleep_and_blocks_actions')
    await seed(kind=None)
    assert (await decision())['decision']=='allow'
    assert (await c.probe('api'))['success']
    await seed(kind=None,all_day=True)
    assert (await decision())['decision']=='allow'
    c.cases.append('scheduled_idle_and_all_day_idle_allowed')
    await seed(age=86400)
    assert (await decision())['decision']=='allow'
    c.cases.append('fresh_query_remains_valid_when_stored_body_state_is_old')
    await seed()
    if policy.behavior_enabled:
        assert (await c.command('/maihush mute 5m'))[0]
        n=len(c.writes)
        assert not await c.probe()
        await get_platform_io_manager().send_message(c.raw('ordinary reply in muted group'), RouteKey('qq', '123456789', None))
        assert len(c.writes)==n
        assert (await c.command('/maihush unmute'))[0]
        c.cases.append('hush_and_identity_command_authorization_retained')
        # Original Smart Poke receives a real notice; no source adaptation.
        from src.plugin_runtime.hook_payloads import serialize_session_message
        io=get_platform_io_manager();io.set_inbound_dispatcher(c.manager._dispatch_platform_inbound)
        import time
        counter=0
        async def poke_notice():
            nonlocal counter
            counter+=1
            await c.peers[-1].send_json({'time':int(time.time())+counter,'self_id':123456789,'post_type':'notice',
                'notice_type':'notify','sub_type':'poke','group_id':987654321,'user_id':10003,
                'target_id':123456789,'operator_id':10003})
        n=len(c.writes)
        await poke_notice()
        async def wrote(): return len(c.writes)>n
        await c.wait(wrote)
        await seed(kind='sleep');n=len(c.writes);a=len(policy.audit)
        await poke_notice()
        async def checked(): return len(policy.audit)>a
        await c.wait(checked)
        assert len(c.writes)==n
        io.set_inbound_dispatcher(None)
        c.cases.append('original_smart_poke_real_notice_allowed_awake_denied_asleep')
    await seed()
    entry=c.supervisor.api_registry.get_apis(plugin_id=WEAVE,name='evaluate_behavior',version='1')[0]
    for field,value in [('public',False),('version','2'),('enabled',False)]:
        old=getattr(entry,field);setattr(entry,field,value)
        try:
            try: await decision()
            except RuntimeError: pass
            else: raise AssertionError('bad public behavior contract allowed')
        finally: setattr(entry,field,old)
    c.cases.append('actual_public_registry_visibility_version_and_disabled_rejected')
    cfg=c.configs['maiweave']
    assert await c.supervisor.notify_plugin_config_updated(WEAVE,cfg,cfg['plugin']['config_version'])
    assert (await decision())['decision']=='allow'
    assert (await c.supervisor.unload_plugins([WEAVE],reason='life-unload')).success
    try: await decision()
    except RuntimeError: pass
    else: raise AssertionError('unloaded life allowed')
    assert await c.supervisor.reload_plugins([WEAVE],reason='life-reload')
    assert (await decision())['decision']=='allow'
    c.cases.append('configuration_reload_unload_and_restart_fail_closed')
