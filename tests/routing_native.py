"""Real tool registry, Planner selection and original SDK plugins. No generation requests."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from contextlib import closing
import sqlite3
import json


async def check_routing(c):
    from src.core.tooling import ToolRegistry
    from src.maisaka.reasoning_engine import MaisakaReasoningEngine
    from src.plugin_runtime.behavior_policy.tool_routing import dedicated_tools, selfie_request, turn_tools
    from src.plugin_runtime.hook_payloads import serialize_session_message, serialize_tool_definitions
    from src.plugin_runtime.tool_provider import PluginToolProvider

    assert 'maimai-drawpic-plugin' in c.supervisor._registered_plugins
    registry = ToolRegistry()
    registry.register_provider(PluginToolProvider())
    runtime = SimpleNamespace(_tool_registry=registry, session_id=c.stream,
        chat_stream=SimpleNamespace(platform='qq', group_id='987654321', is_group_session=True),
        update_deferred_tool_specs=Mock(), set_current_action_tool_names=Mock(),
        sync_discovered_deferred_tools_with_context=Mock(), get_discovered_deferred_tool_specs=lambda: [],
        build_deferred_tools_reminder=lambda: '')
    engine = MaisakaReasoningEngine(runtime)
    start = len(c.writes)
    await c.call('ilworkcn.maiweave','acceptance_chat_images',{'enabled':True})
    if (c.work/'plugins/corpus').exists():
        assert 'com.0-hz.maibot-corpus-callosum' in c.supervisor._registered_plugins
        async def after(text):
            return await c.manager.invoke_hook('maisaka.replyer.after_response', session_id=c.stream,
                response=text, reply_tool_args={}, output_items=[], retry_count=0)
        rejected = await after('<reject>请改用图片工具</reject>')
        assert not rejected.errors and not rejected.aborted and rejected.kwargs['response'] == '', rejected
        normal = await after('下午好')
        assert not normal.errors and normal.kwargs['response'] == '下午好', normal
        if (c.work/'plugins/post_processing').exists():
            empty = await after('')
            assert not empty.errors and empty.kwargs['response'].strip(), empty
            c.cases.append('cateye_fallback_only_for_genuine_empty_reply')
        c.cases.append('corpus_veto_and_ordinary_reply_with_maiweave')
    for i,(text, expected) in enumerate([
        ('你能不能尝试画一张自拍图', 'maiweave_show_life'),
        ('用麦麦绘图画一张自拍', 'draw'),
        ('用水彩风格画一张自拍', 'draw'),
        ('把这张照片的背景换成蓝色', 'edit_image'),
        ('给我这条消息贴个赞', 'emoji_like'),
        ('帮我整理一份 AI 绘图调研报告', 'maiwork_handoff'),
        ('每天晚上八点提醒我发自拍', 'maiwork_handoff'),
        ('帮我画一张风景图', 'draw'),
        ('给我发张自拍', 'maiweave_show_life'),
    ]):
        message = c.raw(text)
        message.message_id = str(-9200-i)
        if expected != 'maiwork_handoff':
            message.is_at = message.is_mentioned = True
            original = serialize_session_message(message)
            received = await c.manager.invoke_hook('chat.receive.after_process', message=original)
            assert received.kwargs['message']['is_at'] and original['is_mentioned']
        definitions, _ = await engine._build_action_tool_definitions(
            selected_history=[], preferred_tools=dedicated_tools(text))
        items=[{'item_type':'UserMessageItem','meta':{'item_id':message.message_id},
                'parts':[{'type':'text','text':f'<message msg_id="{message.message_id}">\n{text}</message>'}]}]
        messages = [message]
        if i == 0:
            messages.append(c.raw('本小姐在呢'))
            items.append({'item_type':'UserMessageItem', 'meta':{'item_id':'-9199'},
                          'parts':[{'type':'text','text':'<message msg_id="-9199">本小姐在呢</message>'}]})
        preferred, request = turn_tools(messages)
        assert preferred == dedicated_tools(text)
        with selfie_request(preferred, request):
            out = await c.manager.invoke_hook('maisaka.planner.before_request', items=items,
                item_schema_version=1, tool_definitions=serialize_tool_definitions(definitions),
                selected_history_count=len(items), built_message_count=len(items), selection_reason='test', session_id=c.stream)
        assert not out.errors, out.errors
        names = {x['function']['name'] for x in out.kwargs['tool_definitions']}
        assert expected in names, (text, expected, names)
        assert ('maiwork_handoff' in names) == (expected=='maiwork_handoff'), (text, names)
        if expected!='maiwork_handoff':
            assert '派活规则' not in json.dumps(out.kwargs['items'],ensure_ascii=False)
        if expected in ('draw','edit_image'):
            assert 'maiweave_show_life' not in names
        if expected == 'maiweave_show_life':
            assert 'draw' not in names
        if i == 0:
            assert text in json.dumps(out.kwargs['items'], ensure_ascii=False)
            assert text in items[0]['parts'][0]['text']
            listing = await c.tool('maiweave_show_life', {'stream_id': c.stream, 'action': 'list'})
            assert listing.success and '应邀准备自拍' in str(listing), str(listing)[:450]
            details = await c.call('ilworkcn.maiweave', 'acceptance_selfie_details')
            assert any(row.get('地点') and row.get('正在做的事') == 'isolated fixture'
                       for row in details), details
            c.cases.append('plain_selfie_with_interruption_uses_current_maiweave_activity')
        if i == 1:
            assert '绘图提醒' in json.dumps(out.kwargs['items'],ensure_ascii=False), out.kwargs['items']
    await c.call('ilworkcn.maiweave','acceptance_chat_images',{'enabled':False})
    # A model may replay a handoff from an earlier turn even after it left the tool list.
    from src.maisaka.reasoning_engine import CycleRuntimeState
    from src.llm_models.payload_content.tool_option import ToolCall
    runtime.log_prefix = 'fixture'
    runtime.expand_message_id_aliases = lambda args: args
    runtime._update_stage_status = runtime._reset_consecutive_wait_count = Mock()
    runtime.is_action_tool_currently_available = lambda name: False
    engine._record_tool_execution_effects = engine._emit_planner_progress = AsyncMock()
    engine._append_tool_execution_result = Mock()
    engine._append_tool_post_history_messages = Mock()
    with patch.object(registry, 'invoke', new_callable=AsyncMock) as invoke:
        state = CycleRuntimeState(dedicated_tools=dedicated_tools('帮我画一张自拍图'))
        await engine._handle_tool_calls([ToolCall('replay','maiwork_handoff',{'kind':'task','msg_id':'-9200'})],
                                        '', Mock(), state)
        invoke.assert_not_awaited()
        result = engine._append_tool_execution_result.call_args.args[1]
        assert not result.success and '未创建后台任务' in result.error_message
        assert 'tool_search' not in result.error_message
        state = CycleRuntimeState(maiwork_sources={'-9250'})
        await engine._handle_tool_calls([ToolCall('old','maiwork_handoff',{'kind':'task','msg_id':'-9200'})],
                                        '', Mock(), state)
        invoke.assert_not_awaited()
        result = engine._append_tool_execution_result.call_args.args[1]
        assert not result.success and '本轮新收到' in result.error_message
        c.cases.append('planner_rejects_previous_message_id_on_unrelated_turn')
    c.cases.append('stale_handoff_rejected_before_plugin_invocation')
    db = (c.work/'maiwork-data/maiwork.db').as_uri()+'?mode=ro'
    with closing(sqlite3.connect(db, uri=True)) as conn:
        for table in ('pending_asks', 'requests', 'tasks'):
            assert conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] == 0, table
    assert len(c.writes)==start
    await c.call('ilworkcn.maiweave','acceptance_state',{'kind':'work'})
    message = c.raw('/mw 看进度')
    message.message_id = '-9220'
    await c.manager.invoke_hook('chat.receive.after_process', message=serialize_session_message(message))
    async def replied():
        return len(c.writes)>start
    await c.wait(replied)
    assert '没有「看进度」' not in json.dumps(c.writes[start:],ensure_ascii=False)
    c.cases.append('maiwork_progress_alias_while_busy')
    await c.call('ilworkcn.maiweave','acceptance_state')
    # Isolated instance has no platform configured. Exercise the actual draw entry, never a paid API.
    draw = await c.tool('draw', {'stream_id': c.stream, 'prompt': '冬日图书馆前的自拍'})
    assert not draw.success and '当前未配置任何可用图片模型' in str(draw), draw
    c.cases.append('draw_reaches_unconfigured_provider_without_real_generation')
    c.cases.append('planner_real_drawpic_and_maiwork_selfie_edit_reaction_report_reminder')
