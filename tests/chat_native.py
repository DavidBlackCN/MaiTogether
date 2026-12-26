"""Official message reception continues; life policy controls only outgoing actions."""
import asyncio
import logging
import sys
import time
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, patch

from native_scenario import LIFE


async def memory_during_webui_startup(service, message, cases):
    """Hold the log modules between sys.modules registration and global assignment."""
    from src.common.logger import WebSocketLogHandler
    from src.services.memory_flow_service import memory_automation_service

    ws = ModuleType('src.webui.logs_ws')
    manager = ModuleType('src.webui.routers.websocket.manager')
    previous = {m.__name__: sys.modules.get(m.__name__) for m in (ws, manager)}
    root = logging.getLogger()
    handler = WebSocketLogHandler()
    handler.set_loop(asyncio.get_running_loop())
    root.addHandler(handler)
    try:
        sys.modules[ws.__name__] = ws
        sys.modules[manager.__name__] = manager
        await service.start()
        await service._startup_task
        assert service._runtime_state == 'ready', service._startup_error
        await memory_automation_service._observe_sender_identity(message)
        cases.append('memory_start_and_sender_identity_during_webui_import')

        ws.active_connections = set()
        ws.broadcast_log = AsyncMock()
        record = logging.makeLogRecord(dict(name='test', msg='fixture', levelname='INFO'))
        handler.emit(record)  # manager still importing
        manager.websocket_manager = SimpleNamespace(connections={})
        handler.emit(record)  # no subscriptions
        await asyncio.sleep(0)
        assert not handler._broadcast_tasks
        manager.websocket_manager.connections['test'] = SimpleNamespace(subscriptions={'logs:main'})
        handler.emit(record)
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        ws.broadcast_log.assert_awaited_once()
        cases.append('webui_log_broadcast_recovers_after_import')
    finally:
        root.removeHandler(handler)
        for key, module in previous.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module
        await handler.stop()
        handler.close()


async def check_reply_boundaries(cases):
    from src.chat.replyer.maisaka_generator_base import BaseMaisakaReplyGenerator
    from src.common.data_models.llm_service_data_models import LLMResponseResult
    from src.llm_models.model_client.openai_client import (
        _OpenAIStreamAccumulator, ReasoningParseMode, ToolArgumentParseMode,
    )
    from src.llm_models.reply_guard import ReplyBlocked
    from src.llm_models.utils_model import LLMOrchestrator, ResponseRequest

    # Feed the actual streaming parser both an empty refusal and a filtered partial output.
    for reason, refusal, text in [('stop', 'private diagnostic', ''), ('content_filter', None, 'partial')]:
        stream = _OpenAIStreamAccumulator(ReasoningParseMode.NONE, ToolArgumentParseMode.AUTO,
                                          'reasoning_content', 'fixture')
        try:
            stream.capture_event_metadata(SimpleNamespace(choices=[SimpleNamespace(finish_reason=reason)]))
            stream.process_delta(SimpleNamespace(content=text, refusal=refusal, tool_calls=None))
            client = SimpleNamespace(get_response=AsyncMock(side_effect=lambda request: stream.build_response()))
            model = SimpleNamespace(name='fixture', model_identifier='fixture')
            provider = SimpleNamespace(name='fixture', max_retry=3)
            config = SimpleNamespace(model_list=['fixture', 'second'], hard_timeout=5)
            request = ResponseRequest(model_info=model, context_items=[])
            with patch.object(LLMOrchestrator, '_get_task_config_or_raise', return_value=config):
                llm = LLMOrchestrator('replyer', 'maisaka.replyer')
                llm._adjust_model_usage('fixture', usage_penalty_delta=1)
                with patch.object(llm, '_select_model', AsyncMock(return_value=(model, provider, client))) as pick, \
                     patch.object(llm, '_build_client_request', return_value=request):
                    await llm.generate_response_with_context_async(context_factory=lambda client: [])
            raise AssertionError('filtered stream accepted')
        except ReplyBlocked as blocked:
            assert 'private diagnostic' not in str(blocked)
            client.get_response.assert_awaited_once()
            pick.assert_awaited_once()
            assert llm.model_usage['fixture'] == (0, 0, 0)
        finally:
            stream.close()
    cases.append('replyer_filtered_stream_and_empty_refusal_without_retry')

    async def hook(name, **kwargs):
        changes = {}
        if name.endswith('after_response') and not kwargs['response']:
            changes['response'] = 'ordinary fallback'
        return SimpleNamespace(kwargs=changes, aborted=False, raise_if_aborted=lambda: None)

    for text, expected in [
        ('A response attempt was blocked by content safety filters: The prompt could not be submitted. '
         "The prompt contains sensitive words that violate Google's [Generative AI Prohibited Use policy]"
         '(https://policies.google.com/terms/generative-ai/use-policy).Try rephrasing the prompt.', None),
        ('I would rather not do that.', 'I would rather not do that.'),
        ('', 'ordinary fallback'),
    ]:
        response = LLMResponseResult.from_portable_output(response=text)
        call = AsyncMock(return_value=response)
        manager = SimpleNamespace(invoke_hook=AsyncMock(side_effect=hook))
        generator = BaseMaisakaReplyGenerator(
            llm_client_cls=lambda **kw: SimpleNamespace(**kw, generate_response_with_context=call),
            load_prompt_func=lambda *a, **kw: '')
        with patch.object(generator, '_get_runtime_manager', return_value=manager):
            ok, result = await generator.generate_reply_with_context(chat_history=[], stream_id='fixture')
        call.assert_awaited_once()
        hooks = [item.args[0] for item in manager.invoke_hook.await_args_list]
        assert hooks == ['maisaka.replyer.before_request'] + (
            ['maisaka.replyer.after_response'] if expected else []), hooks
        if expected:
            assert ok and result.completion.response_text == expected, result
        else:
            assert not ok and result.error_code == 'upstream_reply_blocked', result
            assert not result.completion.response_text and text not in str(result)
    cases.append('replyer_blocks_before_segmentation_preserves_normal_and_empty_hooks')


async def run_cases(values):
    c = SimpleNamespace(**values)
    from src.chat.heart_flow.heartflow_message_processor import HeartFCMessageReceiver
    from src.chat.heart_flow.heartflow_manager import heartflow_manager
    from src.services.memory_flow_service import memory_automation_service
    from src.common.database.database import get_db_session
    from src.common.database.database_model import Messages
    from src.platform_io.manager import get_platform_io_manager
    from sqlmodel import select

    await check_reply_boundaries(c.cases)
    registered = AsyncMock()
    memory = AsyncMock()
    chat = SimpleNamespace(register_message=registered,
                           chat_stream=SimpleNamespace(is_group_session=True))

    def stored(message_id):
        with get_db_session() as db:
            return db.exec(select(Messages).where(Messages.message_id == message_id)).first() is not None

    async def receive(text):
        message = c.raw(text)
        before = registered.await_count, memory.await_count
        await HeartFCMessageReceiver().process_message(message)
        assert stored(message.message_id)
        assert (registered.await_count, memory.await_count) == (before[0] + 1, before[1] + 1)

    with patch.object(heartflow_manager, 'get_or_create_heartflow_chat', AsyncMock(return_value=chat)), \
         patch.object(memory_automation_service, 'on_incoming_message', memory):
        await receive('awake reception')
        assert await c.probe()
        c.cases.append('awake_reception_memory_and_outbound_control')

        await c.sleeping()
        await receive('sleeping reception still reaches official chat and memory')
        before = len(c.writes)
        assert not await c.probe()
        assert not (await c.probe('api'))['success']
        assert len(c.writes) == before
        c.cases.append('sleep_keeps_chat_and_memory_entry_but_denies_outbound')

        io = get_platform_io_manager()
        io.set_inbound_dispatcher(c.manager._dispatch_platform_inbound)
        try:
            before = registered.await_count, memory.await_count
            await c.peers[-1].send_json({'time': int(time.time()), 'self_id': 123456789,
                'post_type': 'message', 'message_type': 'group', 'sub_type': 'normal',
                'group_id': 987654321, 'user_id': 10003, 'message_id': -77701,
                'message': [{'type': 'text', 'data': {'text': 'sleep incoming via real websocket'}}],
                'raw_message': 'sleep incoming via real websocket',
                'sender': {'user_id': 10003, 'nickname': 'test', 'card': '', 'role': 'member'}})
            async def received():
                return (stored('-77701') and registered.await_count == before[0] + 1
                        and memory.await_count == before[1] + 1)
            await c.wait(received)
            c.cases.append('real_websocket_sleep_reception_reaches_official_chat_and_memory')
        finally:
            io.set_inbound_dispatcher(None)

        assert (await c.supervisor.unload_plugins([LIFE], reason='native-chat-test')).success
        try:
            await receive('provider unavailable does not suppress incoming history')
            before = len(c.writes)
            assert not (await c.probe('api'))['success']
            assert len(c.writes) == before
            c.cases.append('missing_provider_denies_outbound_without_suppressing_reception')
        finally:
            assert await c.supervisor.reload_plugins([LIFE], reason='native-chat-restore')
            await c.wait(c.ready)

        await c.awake()
        await receive('awake reception restored')
        assert await c.probe()
        assert (await c.probe('api'))['success']
        c.cases.append('awake_resumes_outbound_without_special_history_replay')
