"""Internal invocation references; business arguments never grant authority."""
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Dict
import asyncio
import re
import secrets
import time


@dataclass
class Invocation:
    root: str
    plugin: str
    origin: Dict[str, Any] = field(default_factory=dict)
    active: bool = True
    deadline: float = 0
    results: list = field(default_factory=list)
    parent: Any = None


def live(invocation, now):
    while invocation is not None:
        if not invocation.active or invocation.deadline <= now:
            return False
        invocation = invocation.parent
    return True


current: ContextVar[Invocation | None] = ContextVar('behavior_invocation', default=None)
outbound: ContextVar[Dict[str, Any] | None] = ContextVar('behavior_outbound', default=None)
provider_request: ContextVar[Dict[str, Any] | None] = ContextVar('behavior_provider', default=None)
runner_call: ContextVar[Dict[str, Any] | None] = ContextVar('behavior_runner', default=None)

# Reserved transport metadata, outside component/capability args. The Runner
# replaces this key on every outbound request; plugins cannot supply authority.
TRANSPORT_KEY = '_maitogether'
CHAT_SENDS = frozenset(('send.text', 'send.image', 'send.emoji', 'send.hybrid', 'send.forward'))
RESULT_WINDOW = 600
PROVIDER_TIMEOUT_MS = 500


async def invoke_provider(supervisor, plugin, handler, args, request):
    """Bound one policy RPC including runner queueing. Never retry a quota decision."""
    token = provider_request.set(request)
    try:
        async with asyncio.timeout(PROVIDER_TIMEOUT_MS / 1000):
            return await supervisor.invoke_api(plugin, handler, args, timeout_ms=PROVIDER_TIMEOUT_MS)
    finally:
        provider_request.reset(token)


def host_payload(component, args, reference, control):
    if control.get('enabled') and (tag := contexts.result_tag(reference, args or {})):
        control = {**control, 'result_tag': tag}
    return {'component_name': component, 'args': args or {},
            TRANSPORT_KEY: {'reference': reference, 'control': control}}


def runner_payload(payload):
    metadata = {'reference': runner_reference()}
    # An after_send child may finish the reply after the hook returns. Carry only
    # its chat identity, never a stale invocation reference or human authority.
    state = runner_call.get()
    if (state and state.get('reply_stream') and time.monotonic() < state['reply_until']
            and payload.get('capability') in ('send.text', 'send.emoji', 'send.hybrid')):
        metadata['reply_stream'] = state['reply_stream']
    if (state and state.get('result_tag')
            and payload.get('capability') in CHAT_SENDS):
        metadata['result_tag'] = state['result_tag']
    return {**payload, TRANSPORT_KEY: metadata}


def split_payload(payload, *, from_host=False):
    clean = dict(payload)
    metadata = clean.pop(TRANSPORT_KEY, {})
    permitted = {'reference', 'control'} if from_host else {'reference', 'reply_stream', 'result_tag'}
    if (not isinstance(metadata, dict) or set(metadata) - permitted
            or not isinstance(metadata.get('reference', ''), str)
            or not isinstance(metadata.get('reply_stream', ''), str)
            or not isinstance(metadata.get('result_tag', ''), str)
            or (from_host and not isinstance(metadata.get('control', {}), dict))):
        raise PermissionError('BEHAVIOR_METADATA_INVALID')
    return clean, metadata


class Contexts:
    def __init__(self):
        self.generation = secrets.token_hex(16)
        self.entries: Dict[str, Invocation] = {}
        self.results = OrderedDict()

    def result_tag(self, reference, args):
        """Keep only the source and stream of an immediate request, never actor or privileges."""
        entry = self.entries.get(reference)
        if not entry or entry.parent is not None:
            return None
        source = entry.plugin, entry.origin.get('component')
        stream = entry.origin.get('stream_id')
        reply_to = ''
        if entry.origin.get('kind') in ('command', 'tool'):
            if source == ('chartyr.maiwork', 'maiwork_handoff'):
                return None
            if entry.plugin == 'ilworkcn.maiweave' and source[1] != 'maiweave_show_life':
                return None
        else:
            # Some command handlers are receive hooks. Never mark arbitrary messages or timers.
            message = args.get('message')
            if not isinstance(message, dict) or not message.get('message_id'):
                return None
            stream = message.get('session_id')
            text = str(message.get('processed_plain_text') or '').strip()
            hook = args.get('hook_name')
            if hook == 'chat.receive.after_process' and source == ('chartyr.maiwork', 'maiwork_intake'):
                if text.split(maxsplit=1)[:1] != ['/mw']:
                    return None
                reply_to = str(message['message_id'])
            elif hook == 'chat.receive.after_process' and source == ('ilworkcn.maiweave', 'maiweave_status'):
                if not re.fullmatch(r'/(?:maiweave|织生活)(?:\s+状态)?', text):
                    return None
            elif hook == 'chat.receive.before_process' and source == ('maimai-drawpic-plugin', 'prefixed_draw_command_fallback'):
                if not re.search(r'/(?:绘图|drawpic)(?:\s|$)', text):
                    return None
            else:
                return None
        if not isinstance(stream, str) or not stream:
            return None
        now = time.monotonic()
        while self.results and (len(self.results) >= 8192 or next(iter(self.results.values()))[0] <= now):
            self.results.popitem(last=False)
        tag = secrets.token_hex(24)
        self.results[tag] = (now + RESULT_WINDOW, entry.plugin, stream, reply_to)
        return tag

    def matches_result(self, tag, plugin, capability, args):
        record = self.results.get(tag)
        if not record or record[0] <= time.monotonic() or record[1:3] != (plugin, args.get('stream_id')):
            return False
        if not record[3]:
            return True
        # /mw can flush unrelated queued posts. Only the reply to this command qualifies.
        segments = args.get('segments')
        return (capability == 'send.hybrid' and isinstance(segments, list) and len(segments) == 2
                and segments[0] == {'type': 'reply', 'data': {'target_message_id': record[3]}}
                and isinstance(segments[1], dict) and segments[1].get('type') == 'text')

    @contextmanager
    def issue(self, plugin, method, component, origin=None):
        parent = current.get()
        now = time.monotonic()
        if parent is not None and live(parent, now):
            invocation = Invocation(parent.root, plugin, deepcopy(parent.origin))
            invocation.results = parent.results
            invocation.parent = parent
        else:
            default_kind = 'host' if method == 'plugin.invoke_message_gateway' else 'background'
            invocation = Invocation(secrets.token_hex(16), plugin,
                                    deepcopy(origin or {'kind': default_kind, 'plugin': plugin}))
        if outbound.get() is not None:
            invocation.origin['_outbound'] = deepcopy(outbound.get())
        invocation.origin.setdefault('plugin', plugin)
        invocation.origin.setdefault('component', component)
        invocation.deadline = min(now + 300, parent.deadline) if invocation.parent else now + 300
        reference = self.generation + ':' + secrets.token_hex(24)
        if len(self.entries) >= 8192:
            raise RuntimeError('BEHAVIOR_CONTEXT_CAPACITY')
        self.entries[reference] = invocation
        try:
            yield reference
        finally:
            invocation.active = False
            self.entries.pop(reference, None)

    @contextmanager
    def receive(self, reference, plugin):
        if reference:
            invocation = self.entries.get(reference)
            if invocation is None or invocation.plugin != plugin or not live(invocation, time.monotonic()):
                raise PermissionError('BEHAVIOR_CONTEXT_INVALID')
        else:
            invocation = Invocation(secrets.token_hex(16), plugin,
                                    {'kind': 'background', 'plugin': plugin}, deadline=time.monotonic()+300)
        token = current.set(invocation)
        output_token = outbound.set(invocation.origin.get('_outbound'))
        try:
            yield invocation
        finally:
            outbound.reset(output_token)
            current.reset(token)


contexts = Contexts()


@contextmanager
def runner_scope(payload):
    clean, metadata = split_payload(payload, from_host=True)
    state = {'reference': metadata.get('reference', ''),
             'control': deepcopy(metadata.get('control', {})), 'active': True}
    state['result_tag'] = state['control'].pop('result_tag', None)
    state['reply_stream'] = state['control'].get('reply_stream')
    state['reply_until'] = time.monotonic() + 120
    token = runner_call.set(state)
    try:
        yield clean
    finally:
        state['active'] = False  # Child tasks share the lifetime marker, not continuing human authority.
        runner_call.reset(token)


def runner_reference():
    state = runner_call.get()
    return state['reference'] if state and state['active'] else ''


def runner_control():
    state = runner_call.get()
    return deepcopy(state['control']) if state and state['active'] else {}
