"""Exercise the two plugins on an unmodified Host with no outside connections."""
from pathlib import Path
import argparse
import base64
import asyncio
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from uuid import uuid4

import tomli_w

TESTS = Path(__file__).resolve().parents[1] / "tests"


REPOS = {"expenses": "maibot-expenses-summary-plugin", "balance": "maibot-api-balance-plugin"}


def stage(args):
    root, work = args.workspace.resolve(), args.output.resolve()
    work.mkdir(parents=True, exist_ok=False)
    for name, repo in REPOS.items():
        source = root / repo
        dest = work / "plugins" / repo
        dest.mkdir(parents=True)
        for path in ("_manifest.json", "plugin.py", "finance_runtime.py", "usage.py"):
            if (source / path).exists():
                shutil.copyfile(source / path, dest / path)
        if name == "balance":
            (dest / "libs").mkdir()
            for path in (source / "libs").glob("*.py"):
                shutil.copyfile(path, dest / "libs" / path.name)
    safety = work / "safety"
    safety.mkdir()
    (safety / "sitecustomize.py").write_text(
        "import sys\ndef guard(event,args):\n"
        "    if event == 'socket.connect' and (not isinstance(args[1],tuple) or args[1][0] not in ('127.0.0.1','::1')):\n"
        "        raise PermissionError('external network denied')\n"
        "sys.addaudithook(guard)\n" + (TESTS / "finance_http_fixture.py").read_text(encoding="utf8"), encoding="utf8")
    env = {k: v for k, v in os.environ.items() if k.upper() in
           ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "NUMBER_OF_PROCESSORS")}
    env.update(PYTHONPATH=os.pathsep.join(map(str, [safety, TESTS, *[p.resolve() for p in args.deps], args.host.resolve()])),
               MAIBOT_INSTANCE_DIR=str(work), PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1",
               TEMP=str(work), TMP=str(work), USERPROFILE=str(work))
    if args.browser:
        env["FINANCE_BROWSER"] = str(args.browser.resolve(strict=True))
    with (work / "console.log").open("wb") as log:
        subprocess.run([sys.executable, str(Path(__file__).resolve()), "--child"], cwd=work,
                       env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=120)
    print((work / "result.json").read_text(encoding="utf8"))


async def official():
    from finance_native import EXP, BAL, configure, seed_usage
    from src.config.config import config_manager
    from src.common.runtime_context import RuntimeContext, RUNTIME_CONTEXT_ENV
    from src.plugin_runtime import detect_host_application_version
    import src
    work = Path.cwd()
    assert str(work) == os.environ["MAIBOT_INSTANCE_DIR"] and (work / "safety/sitecustomize.py").is_file()
    config_manager.initialize()
    cfg = config_manager.get_global_config()
    cfg.telemetry.enable = False
    real_render = bool(os.environ.get("FINANCE_BROWSER"))
    if real_render:
        cfg.plugin_runtime.render.executable_path = os.environ["FINANCE_BROWSER"]
        cfg.plugin_runtime.render.headless = True
        cfg.plugin_runtime.render.auto_download_chromium = False
        from src.services.html_render_service import get_html_render_service
    from src.common.database.database import initialize_database
    initialize_database()
    from src.chat.message_receive.chat_manager import chat_manager
    session = await chat_manager.get_or_create_session("qq", "10001", None, account_id="123456789", scope=None)
    stream = session.session_id
    os.environ[RUNTIME_CONTEXT_ENV] = RuntimeContext(bot_id=uuid4().hex, http_endpoint="isolated",
        public_base_url="http://127.0.0.1:1", status_path=work / "status.json").to_env()
    config = {}
    configure(config)
    config["expenses"]["private"].update(tool_sessions=[stream], tool=True, tool_models=True)
    config["balance"]["settings"]["channels"].append(
        {"type": "deepseek", "alias": "备用号", "enabled": True, "api_key": "fixture-backup"})
    for folder, data in config.items():
        data["private"].update(admin_only=False, mode="image")
        (work / "plugins" / REPOS[folder] / "config.toml").write_text(tomli_w.dumps(data), encoding="utf8")
    from src.plugin_runtime.integration import get_plugin_runtime_manager
    from src.plugin_runtime.host.supervisor import PluginSupervisor
    from src.plugin_runtime.component_query import component_query_service as service
    from src.chat.message_receive.message import SessionMessage
    from src.common.data_models.mai_message_data_model import MessageInfo, UserInfo
    from src.common.data_models.message_component_data_model import MessageSequence, TextComponent
    from src.core.tooling import ToolInvocation, ToolExecutionContext
    manager = get_plugin_runtime_manager()
    manager.ensure_builtin_hook_specs_registered()
    supervisor = PluginSupervisor(plugin_dirs=[work / "plugins"], group_name="finance-check",
        hook_spec_registry=manager._hook_spec_registry, max_restart_attempts=0, runner_spawn_timeout_sec=25)
    manager._third_party_supervisor = supervisor
    manager._register_capability_impls(supervisor)
    outputs = []
    cards = {}

    async def capture(plugin_id, capability, args):
        if capability == "llm.generate":
            return {"success": True, "response": "今天调用了{次数}，花了{费用}。", "model_name": "fixture"}
        if capability == "render.html2png":
            cards[plugin_id] = args["html"]
            return {"success": True, "result": {"image_base64": "Zml4dHVyZQ=="}}
        if real_render and capability == "send.image":
            png = base64.b64decode(args["image_base64"], validate=True)
            assert png.startswith(b"\x89PNG") and len(png) > 5000
            (work / (plugin_id + ".png")).write_bytes(png)
        outputs.append((plugin_id, capability, args["stream_id"]))
        return {"success": True, "sent": True, "message_id": "fixture"}

    for key in ("llm.generate", "send.text", "send.image", "render.html2png"):
        if not real_render or key != "render.html2png":
            supervisor.capability_service.register_capability(key, capture)
    await supervisor.start()
    try:
        assert {EXP, BAL} <= supervisor._registered_plugins.keys()
        seed_usage()
        for plugin_id, text, expected in [(EXP, "/今日财报", "花了2.25 元"), (BAL, "/余额", "23.45 CNY")]:
            msg = SessionMessage(message_id=uuid4().hex, timestamp=datetime.now(), platform="qq")
            msg.message_info = MessageInfo(user_info=UserInfo("10001", "test"))
            msg.account_id, msg.session_id, msg.scope = "123456789", stream, None
            msg.raw_message, msg.processed_plain_text = MessageSequence([TextComponent(text)]), text
            executor, groups, _ = service.find_command_by_text(text)
            result = await executor(message=msg, matched_groups=groups, plugin_config={})
            if not real_render:
                assert expected in cards.get(plugin_id, ""), (result, outputs, cards.keys())
                if plugin_id == BAL:
                    assert "DeepSeek · 主号" in cards[BAL] and "DeepSeek · 备用号" in cards[BAL]
                    assert "8.6 CNY" in cards[BAL] and "fixture-" not in cards[BAL]
            assert outputs[-1] == (plugin_id, "send.image", stream), outputs
        result = await service.invoke_tool_as_tool(ToolInvocation("expenses_summary_private", arguments={"period": "today"}),
            ToolExecutionContext(stream_id=stream, session_id=stream, platform="qq", is_group_chat=False, user_id="10001"))
        assert result.success and "DeepSeek-Chat · 324 次 · 570,800 Token" in result.content and len(outputs) == 2, result
        assert "Local-Embedding · 532 次 · 280,000 Token · 0 元" in result.content
        other = await service.invoke_tool_as_tool(
            ToolInvocation("expenses_summary_private", arguments={"stream_id": stream, "user_id": "10001"}),
            ToolExecutionContext(stream_id="group", session_id="group", platform="qq",
                                 is_group_chat=True, group_id="987654321", user_id="10001"))
        assert not other.success and len(outputs) == 2, other
    finally:
        await supervisor.stop()
        if real_render:
            await get_html_render_service().reset_browser(restart_playwright=True)
    version = detect_host_application_version(Path(src.__file__).resolve().parents[1])
    (work / "result.json").write_text(json.dumps(dict(host=version, real_render=real_render, passed=["expenses", "balance", "tool"])), encoding="utf8")


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"]:
        asyncio.run(official())
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--host", type=Path, required=True)
        parser.add_argument("--workspace", type=Path, required=True)
        parser.add_argument("--browser", type=Path, help="Render PNG cards with an installed Chromium executable")
        parser.add_argument("--output", type=Path, required=True)
        parser.add_argument("--deps", type=Path, action="append", default=[])
        stage(parser.parse_args())
