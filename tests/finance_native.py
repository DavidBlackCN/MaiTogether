"""Run both unmodified finance plugins through the Host and a loopback QQ transport."""
import asyncio
from datetime import datetime
from types import SimpleNamespace

EXP = "davidblackcn.maibot-expenses-summary-plugin"
BAL = "davidblackcn.maibot-api-balance-plugin"


def configure(configs):
    for name, version in (("expenses", "2.1.0"), ("balance", "2.2.0")):
        configs[name] = {"plugin": {"enabled": True, "config_version": version},
                         "private": {"ids": ["10001"], "mode": "text"}}
    configs["expenses"]["private"].update(unit="元", commentary=True, task="test")
    configs["expenses"]["group"] = {"enabled": True, "ids": ["987654321"], "tool": True,
                                    "unit": "元", "mode": "text"}
    configs["balance"]["private"]["channel_mode"] = "all"
    configs["balance"]["settings"] = {"channels": [
        {"type": "deepseek", "alias": "主号", "enabled": True, "api_key": "fixture-only"},
        {"type": "newapi", "alias": "自建站", "enabled": True, "api_key": "fixture-site",
         "base_url": "https://newapi.invalid", "user_id": "12345", "threshold": 20}]}


def seed_usage():
    from src.common.database.database import engine
    from src.common.database.database_model import StatisticsModelHourly
    from sqlmodel import Session
    with Session(engine) as session:
        hour = datetime.now().replace(minute=0, second=0, microsecond=0)
        for name, calls, prompt, reply, cost in [
            ("DeepSeek-Chat", 324, 527000, 43800, 1.53),
            ("Qwen-Plus", 89, 223840, 11200, 0.54),
            ("Vision-Mini", 17, 38800, 6400, 0.18),
            ("Local-Embedding", 532, 280000, 0, 0),
        ]:
            session.add(StatisticsModelHourly(bucket_time=hour, request_type="chat", module_name="test",
                        provider_name="fixture", model_name=name, request_count=calls, prompt_tokens=prompt,
                        completion_tokens=reply, total_tokens=prompt + reply, cost=cost))
        session.commit()


async def run_cases(values):
    c = SimpleNamespace(**values)
    from src.plugin_runtime.component_query import component_query_service as service
    from src.core.tooling import ToolInvocation, ToolExecutionContext
    from src.common.data_models.mai_message_data_model import MessageInfo, UserInfo
    for plugin in (EXP, BAL):
        assert plugin in c.supervisor._registered_plugins, c.supervisor._registered_plugins
        assert not (await c.supervisor.inspect_plugin_config(plugin)).config_error
    seed_usage()
    c.cases.append("finance_native_config_schema_and_load")

    async def private(text, actor="10001"):
        session = await c.chat_manager.get_or_create_session("qq", actor, None, account_id="123456789", scope=None)
        msg = c.raw(text, actor)
        msg.message_info = MessageInfo(user_info=UserInfo(actor, "test"))
        msg.session_id = session.session_id
        executor, groups, _ = service.find_command_by_text(text)
        assert executor, text
        return await executor(message=msg, matched_groups=groups, plugin_config={})

    n = len(c.writes)
    await private("/余额", "10002")
    await private("/今日财报", "10002")
    assert len(c.writes) == n
    for text, expected in [("/余额", "23.45 CNY"), ("/今日财报", "本期花了2.25 元")]:
        result = await private(text)
        assert len(c.writes) == n + 1 and expected in str(c.writes[-1]), (text, result, c.writes[n:])
        if text == "/今日财报":
            assert "DeepSeek-Chat" in str(c.writes[-1]) and "324 次 · 570,800 Token" in str(c.writes[-1])
        n += 1
    c.cases.append("finance_identity_admin_private_balance_and_comment")
    result = await c.tool("expenses_summary", {"period": "today"})
    assert result.success and "962 次" in result.content and "1,131,040 Token" in result.content, result
    assert "DeepSeek-Chat · 324 次 · 570,800 Token" in result.content and len(c.writes) == n
    other = await service.invoke_tool_as_tool(
        ToolInvocation("expenses_summary", arguments={"stream_id": c.stream, "group_id": "987654321"}),
        ToolExecutionContext(session_id="other", stream_id="other", group_id="99999",
                             platform="qq", is_group_chat=True, user_id="10001"))
    assert not other.success and len(c.writes) == n, other
    c.cases.append("finance_read_only_tool_and_actual_session_scope")
    result = await c.command("/今日财报")
    assert len(c.writes) == n + 1 and "2.25 元" in str(c.writes[-1]), (result, c.writes[n:])
    assert "DeepSeek-Chat" in str(c.writes[-1])
    c.cases.append("finance_named_group_default")
    c.configs["expenses"]["group"]["details"] = "anonymous"
    assert await c.supervisor.notify_plugin_config_updated(EXP, config_data=c.configs["expenses"], config_version="2.1.0")
    result = await c.tool("expenses_summary", {"period": "today"})
    assert result.success and "DeepSeek-Chat" not in result.content and "模型 01" in result.content, result
    await c.command("/今日财报")
    assert "DeepSeek-Chat" not in str(c.writes[-1])
    assert "模型 01" in str(c.writes[-1]) and "324 次 · 570,800 Token" in str(c.writes[-1])
    c.cases.append("finance_redacted_group_report")
    n = len(c.writes)
    await c.command("/余额")
    assert len(c.writes) == n
    cfg = dict(c.configs["balance"], group=dict(enabled=True, ids=["987654321"], channel_mode="whitelist",
                                               channel_aliases=["主号"], mode="text"))
    assert await c.supervisor.notify_plugin_config_updated(BAL, config_data=cfg, config_version="2.2.0")
    await c.command("/余额")
    assert len(c.writes) == n + 1 and "23.45 CNY" in str(c.writes[-1])
    assert "DeepSeek · 主号" in str(c.writes[-1])
    assert "自建站" not in str(c.writes[-1])
    c.cases.append("finance_group_balance_opt_in")
    for mode, aliases, expected in (("blacklist", ["主号"], "没有匹配的启用渠道"),
                                    ("whitelist", [], "渠道白名单为空"), ("all", [], "23.45 CNY")):
        n = len(c.writes)
        cfg["group"].update(channel_mode=mode, channel_aliases=aliases)
        assert await c.supervisor.notify_plugin_config_updated(BAL, config_data=cfg, config_version="2.2.0")
        await c.command("/余额 1")
        assert len(c.writes) == n + 1 and expected in str(c.writes[-1])
        assert ("23.45 CNY" in str(c.writes[-1])) == (mode == "all")
    c.cases.append("finance_channel_modes_after_reload")
    n = len(c.writes)
    await c.command("/余额 自建站")
    assert len(c.writes) == n + 1
    assert all(s in str(c.writes[-1]) for s in ("New API · 自建站", "18 CNY", "低于提醒线"))
    c.cases.append("newapi_site_currency_and_threshold")
    assert (await c.command("/maihush mute 5m"))[0]
    n = len(c.writes)
    await c.command("/今日财报")
    assert len(c.writes) == n
    assert c.get_policy().audit[-1]["reason"].startswith("hush:")
    assert (await c.command("/maihush unmute"))[0]
    await c.command("/今日财报")
    assert len(c.writes) == n + 1
    c.cases.append("finance_hush_denies_report")
    if c.weave:
        await c.call("ilworkcn.maiweave", "acceptance_state", {"kind": "sleep"})
    else:
        await c.sleeping()
    n = len(c.writes)
    await c.command("/今日财报")
    assert len(c.writes) == n
    if c.weave:
        decision = await c.call("ilworkcn.maiweave", "evaluate_behavior", {"behavior": "conversation"})
        assert decision["decision"] != "allow"
        await c.call("ilworkcn.maiweave", "acceptance_state", {"kind": "leisure"})
    else:
        assert c.get_policy().audit[-1]["reason"].startswith("life:")
        await c.awake()
    await c.command("/今日财报")
    assert len(c.writes) == n + 1
    c.cases.append("finance_sleep_denies_report")
    for name, plugin in (("expenses", EXP), ("balance", BAL)):
        assert await c.supervisor.notify_plugin_config_updated(plugin, config_data=c.configs[name], config_version=c.configs[name]["plugin"]["config_version"])
    c.cases.append("finance_config_reload")
    # Exercise the timer in the real Runner and reconfigure in the same minute.
    for name, plugin in (("expenses", EXP), ("balance", BAL)):
        if datetime.now().second >= 56:
            await asyncio.sleep(61 - datetime.now().second)
        n = len(c.writes)
        section, target = ("group", "987654321") if name == "expenses" else ("private", "10001")
        cfg = dict(c.configs[name])
        cfg[section] = dict(cfg[section], daily=True, time=datetime.now().strftime("%H:%M"), recipients=[target])
        assert await c.supervisor.notify_plugin_config_updated(plugin, config_data=cfg, config_version=cfg["plugin"]["config_version"])
        async def sent():
            return len(c.writes) > n
        await c.wait(sent)
        assert await c.supervisor.notify_plugin_config_updated(plugin, config_data=cfg, config_version=cfg["plugin"]["config_version"])
        await asyncio.sleep(.4)
        assert len(c.writes) == n + 1
        assert ("昨日模型开销" if name == "expenses" else "23.45 CNY") in str(c.writes[-1])
        if name == "balance":
            assert "18 CNY" in str(c.writes[-1])
        c.cases.append("finance_daily_once_" + name)
