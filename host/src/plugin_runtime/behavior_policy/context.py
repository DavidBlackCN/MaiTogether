"""Internal invocation references; business arguments never grant authority."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Dict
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


def host_payload(component, args, reference, control):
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
    return {**payload, TRANSPORT_KEY: metadata}


def split_payload(payload, *, from_host=False):
    clean = dict(payload)
    metadata = clean.pop(TRANSPORT_KEY, {})
    permitted = {'reference', 'control'} if from_host else {'reference', 'reply_stream'}
    if (not isinstance(metadata, dict) or set(metadata) - permitted
            or not isinstance(metadata.get('reference', ''), str)
            or not isinstance(metadata.get('reply_stream', ''), str)
            or (from_host and not isinstance(metadata.get('control', {}), dict))):
        raise PermissionError('BEHAVIOR_METADATA_INVALID')
    return clean, metadata


class Contexts:
    def __init__(self):
        self.generation = secrets.token_hex(16)
        self.entries: Dict[str, Invocation] = {}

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
