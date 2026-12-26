"""Host policy composition. No platform network calls occur inside the final check."""
from collections import deque
from copy import deepcopy
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict
import asyncio
import json
import os
import logging
import secrets
import time

from .actions import MESSAGE_TARGET, category, fingerprint, text_digest
from .context import contexts, current, invoke_provider, outbound, provider_request, live
from .life import LifeProvider, is_chat_source

ADAPTER = 'maibot-team.snowluma-adapter'
# Two serial provider checks plus routing, inside SnowLuma's 2 s capability RPC.
FINAL_TIMEOUT_SECONDS = 1.2
PROVIDERS = {
    'hush': 'davidblackcn.maibot-maihush-plugin',
    'identity': 'davidblackcn.maibot-maiidentity-plugin',
}


def route_from_message(message):
    info = message.get('message_info') or {}
    group = info.get('group_info') or {}
    additional = info.get('additional_config') or {}
    return dict(platform=message.get('platform', ''), account_id=message.get('account_id', ''),
                scope=message.get('scope') or None, chat_type='group' if group else 'private',
                target_id=str(group.get('group_id') or additional.get('platform_io_target_user_id') or ''))


class BehaviorPolicy:
    def __init__(self, config=None):
        if config is None:
            from src.common.paths import get_instance_root
            base = get_instance_root()
            path = Path(os.environ.get('MAIBOT_BEHAVIOR_CONFIG', base / 'config/behavior_control.json'))
            config = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'enabled': False}
        if type(config.get('enabled', False)) is not bool:
            raise ValueError('behavior_control.enabled must be boolean')
        self.enabled = config.get('enabled', False)
        self.life = LifeProvider.from_config(config)
        self.targets = deepcopy(config.get('targets', []))
        self.management = config.get('management_commands', [])
        if self.enabled and not self.targets:
            raise ValueError('Enabled behavior control requires explicit targets')
        seen = set()
        for target in self.targets:
            if (not all(target.get(k) for k in ('platform', 'account_id', 'chat_type', 'target_id'))
                    or target['chat_type'] not in ('group', 'private', 'space')
                    or not isinstance(target.get('providers'), list)):
                raise ValueError('Invalid behavior target/providers')
            key=tuple(target.get(k) or None for k in ('platform','account_id','scope','chat_type','target_id'))
            if key in seen: raise ValueError('Duplicate behavior target')
            seen.add(key)
            if target['target_id'] == '*':
                if target['platform'] != 'qq' or target['chat_type'] != 'group':
                    raise ValueError('Only QQ group targets support *')
                excluded = target.get('excluded_groups', [])
                if not isinstance(excluded, list) or any(
                    not isinstance(n, str) or not n.isascii() or not n.isdecimal() or n.startswith('0') for n in excluded
                ):
                    raise ValueError('excluded_groups must contain QQ group numbers as strings')
            elif 'excluded_groups' in target:
                raise ValueError('excluded_groups requires a QQ group target with target_id *')
            target['providers'] = self.life.normalize(target['providers'])
            if target['chat_type'] == 'space' and (target['platform'] != 'qq'
                    or target['target_id'] != target['account_id'] or target['providers'] != ['life']):
                raise ValueError('Space targets require the own QQ account and life policy only')
        self.actions: Dict[str, Dict[str, Any]] = {}
        self.audit = deque(maxlen=1024)
        self.manager = None

    def target(self, route):
        group_default = None
        target_id = route.get('target_id')
        for item in self.targets:
            if any((item.get(k) or None) != (route.get(k) or None)
                   for k in ('platform', 'account_id', 'scope', 'chat_type')):
                continue
            if item['target_id'] == '*':
                if target_id:
                    group_default = item
            elif item['target_id'] == target_id:
                return item
        return group_default

    @property
    def behavior_enabled(self):
        return self.enabled

    def check_origin(self, origin, stream, target):
        if target.get('chat_type') == 'space' and origin.get('plugin') not in target.get('autonomous_plugins', []):
            raise PermissionError('BEHAVIOR_SPACE_CALLER_DENIED')
        if origin.get('kind') == 'background' and origin.get('plugin') not in target.get('autonomous_plugins', []):
            raise PermissionError('BEHAVIOR_BACKGROUND_TARGET_DENIED')
        if (origin.get('kind') in ('tool', 'command') and origin.get('stream_id') != stream
                and origin.get('plugin') not in target.get('cross_target_plugins', [])):
            raise PermissionError('BEHAVIOR_CROSS_TARGET_DENIED')

    def delegates(self, message):
        return self.behavior_enabled and isinstance(message, dict) and self.target(route_from_message(message)) is not None

    def control_for(self, method, args):
        request = provider_request.get()
        hook = args.get('hook_name') if method == 'plugin.invoke_hook' else None
        message = args.get('message')
        control = {'version': 1, 'enabled': self.behavior_enabled, 'request': request,
                   'defer_send_guard': hook == 'send_service.before_send' and self.delegates(message)}
        if hook == 'send_service.after_send' and args.get('sent') is True and isinstance(message, dict):
            stream = message.get('session_id')
            source = current.get()
            if (isinstance(stream, str) and stream and message.get('message_id')
                    and (source is None or is_chat_source(source.origin, stream))):
                control['reply_stream'] = stream
        return control

    async def _provider(self, name, request):
        if name == 'life':
            return await self.life.evaluate(self.manager, request)
        if self.manager is None:
            raise RuntimeError('BEHAVIOR_RUNTIME_UNAVAILABLE')
        plugin = PROVIDERS[name]
        supervisor = self.manager._get_supervisor_for_plugin(plugin)
        if supervisor is None:
            raise RuntimeError('BEHAVIOR_PROVIDER_MISSING:' + name)
        envelope = await invoke_provider(supervisor, plugin, 'evaluate_behavior', {}, request)
        result = envelope.payload.get('result')
        if envelope.error or not envelope.payload.get('success') or not isinstance(result, dict):
            raise RuntimeError('BEHAVIOR_PROVIDER_FAILED:' + name)
        if result.get('version') != 1 or result.get('decision') not in ('allow', 'deny', 'abstain'):
            raise RuntimeError('BEHAVIOR_PROVIDER_PROTOCOL:' + name)
        # Abstain must be an explicit, successful exclusion, not an unavailable state.
        if result['decision'] == 'abstain' and result.get('reason') != 'not_managed':
            raise RuntimeError('BEHAVIOR_PROVIDER_ABSTAIN:' + name)
        return result

    async def _resolve(self, route):
        from src.chat.message_receive.chat_manager import chat_manager
        rows = await asyncio.to_thread(chat_manager.resolve_sessions_by_target,
            platform=route['platform'], target_id=route['target_id'], chat_type=route['chat_type'])
        rows = [r for r in rows if r.account_id == route['account_id'] and (r.scope or None) == route.get('scope')]
        if len(rows) != 1:
            raise PermissionError('BEHAVIOR_ROUTE_UNRESOLVED')
        return rows[0].session_id

    async def _adapter_route(self, args):
        from src.platform_io.manager import get_platform_io_manager
        from src.platform_io.types import RouteKey
        route = args['route']
        key = RouteKey(platform=route['platform'], account_id=route['account_id'], scope=route.get('scope'))
        manager = get_platform_io_manager()
        drivers = [d for d in manager.resolve_drivers(key) if d.descriptor.plugin_id == ADAPTER]
        if len(drivers) != 1:
            raise PermissionError('BEHAVIOR_ADAPTER_ROUTE_UNAVAILABLE')
        state = self._qq_contract()
        if (state is None or state.account_id != route['account_id'] or (state.scope or None) != route.get('scope')
                or (args.get('connection') and state.metadata.get('behavior_connection') != args['connection'])):
            raise PermissionError('BEHAVIOR_ADAPTER_CONTRACT_UNAVAILABLE')
        if route['chat_type'] == 'space':
            if route['target_id'] != state.account_id:
                raise PermissionError('BEHAVIOR_SPACE_ACCOUNT_MISMATCH')
            return
        result = await manager.evaluate_target_policy(drivers[0], key, route['chat_type'], route['target_id'])
        if not result.allowed:
            raise PermissionError('BEHAVIOR_ADAPTER_POLICY')

    def _qq_contract(self):
        if self.manager is None:
            return None
        supervisor = self.manager._get_supervisor_for_plugin(ADAPTER)
        if supervisor is None:
            return None
        state = supervisor._message_gateway_states.get(ADAPTER, {}).get('snowluma_gateway')
        return state if state and state.ready and state.metadata.get('behavior_contract') == 1 else None

    @staticmethod
    @contextmanager
    def _stage(entry, name):
        start = time.monotonic()
        try:
            yield
        except BaseException:
            entry['failed_stage'] = name
            raise
        finally:
            entry['stage_ms'][name] = round((time.monotonic() - start) * 1000, 3)

    def _record(self, entry, state, reason=''):
        entry['state'] = state
        if 'results' in entry:
            entry['results'].append({'action_id': entry['id'], 'state': state, 'reason': reason})
        event = dict(action_id=entry['id'], category=entry['category'], state=state, reason=reason,
                     route_fingerprint=fingerprint(entry['route']), at=time.time(),
                     final_ms=round((time.monotonic()-entry['checking_at'])*1000, 3) if state in ('permitted','denied') and 'checking_at' in entry else None,
                     provider_calls=entry.get('provider_calls', 0))
        if entry.get('category') == 'social':
            source = entry.get('origin', {})
            event.update(action=entry.get('action'), plugin=source.get('plugin'), source=source.get('kind'),
                         reply_context=bool(source.get('_reply_stream')))
        if 'stage_ms' in entry and state in ('permitted', 'denied', 'not_submitted'):
            event['stage_ms'] = entry['stage_ms'].copy()
            if 'failed_stage' in entry:
                event['failed_stage'] = entry['failed_stage']
        self.audit.append(event)
        if state in ('denied','unknown','failed') or (state == 'permitted' and event['final_ms'] >= 150):
            logging.getLogger('behavior_control').info('%s', json.dumps(event, ensure_ascii=False))
        return dict(allowed=state == 'permitted', state=state, reason=reason, action_id=entry['id'])

    async def prepare(self, plugin, args, *, allocate=True):
        if plugin != ADAPTER:
            raise PermissionError('BEHAVIOR_ADAPTER_ONLY')
        name = args.get('action', '')
        kind = category(name)
        if not self.behavior_enabled or kind == 'read':
            return {'allowed': True, 'reference': '', 'state': 'not_submitted'}
        if kind == 'unknown':
            return {'allowed': False, 'state': 'denied', 'reason': 'BEHAVIOR_ACTION_UNCLASSIFIED'}
        route = dict(args.get('route') or {})
        if route.get('platform') != 'qq' or not route.get('account_id') or not route.get('target_id'):
            raise PermissionError('BEHAVIOR_TARGET_INVALID')
        await self._adapter_route(args)
        target = self.target(route)
        if name == 'send_qzone_msg' and (route.get('chat_type') != 'space' or target is None):
            return {'allowed': False, 'state': 'denied', 'reason': 'BEHAVIOR_SPACE_NOT_CONFIGURED'}
        if route.get('chat_type') == 'space' and name != 'send_qzone_msg':
            raise PermissionError('BEHAVIOR_SPACE_ACTION_INVALID')
        if target is None:
            # Explicitly outside control. Existing adapter permission still applies.
            if kind == 'management':
                return {'allowed': False, 'state': 'denied', 'reason': 'BEHAVIOR_MANAGEMENT_NOT_CONFIGURED'}
        stream = await self._resolve(route) if target is not None and route['chat_type'] != 'space' else ''
        invocation = current.get()
        origin = dict(invocation.origin) if invocation else {'kind': 'background', 'plugin': plugin}
        if target is not None:
            try:
                self.check_origin(origin, stream, target)
            except PermissionError as exc:
                return {'allowed': False, 'state': 'denied', 'reason': str(exc)}
        if kind == 'management' and (origin.get('kind') != 'command' or origin.get('stream_id') != stream
                or not origin.get('actor') or not any(m.get('plugin') == origin.get('plugin')
                    and m.get('component') == origin.get('component') and name in m.get('actions', [])
                    for m in self.management)):
            return {'allowed': False, 'state': 'denied', 'reason': 'BEHAVIOR_MANAGEMENT_DENIED'}
        if not allocate:
            # Classification/route/authority validation must not reserve tickets or quotas.
            return {'allowed': True, 'reference': '', 'state': 'not_submitted'}
        now = time.monotonic()
        self.actions = {k: v for k, v in self.actions.items() if now < v['expires']}
        if len(self.actions) >= 8192:
            raise PermissionError('BEHAVIOR_ACTION_CAPACITY')
        reference = secrets.token_hex(24)
        output = outbound.get() or {}
        self.actions[reference] = dict(id=contexts.generation + ':' + secrets.token_hex(16), owner=plugin,
            route=route, stream_id=stream, category=kind, action=name, origin=origin,
            connection=args.get('connection'), digest=args.get('digest'), text_digest=args.get('text_digest', ''),
            message_id=output.get('message_id', ''), state='prepared', expires=now+120,
            providers=target['providers'] if target and route['target_id'] not in target.get('excluded_groups', ()) else [],
            results=invocation.results if invocation else [],
            authority=invocation if kind == 'management' else None)
        return {'allowed': True, 'reference': reference, 'state': 'not_submitted'}

    async def final(self, plugin, args):
        entry = self.actions.get(args.get('reference'))
        if (not entry or entry['owner'] != plugin or entry['expires'] <= time.monotonic()
                or entry['state'] != 'prepared' or entry['connection'] != args.get('connection')
                or entry['digest'] != args.get('digest')):
            return {'allowed': False, 'state': 'denied', 'reason': 'BEHAVIOR_ACTION_INVALID'}
        # Consume the reference before awaiting: concurrent/repeated calls cannot reuse a permit.
        entry['state'] = 'checking'
        entry['checking_at'] = time.monotonic()
        entry['provider_calls'] = 0
        entry['stage_ms'] = {}
        if entry['category'] == 'management' and (entry['authority'] is None
                or not live(entry['authority'], time.monotonic())):
            return self._record(entry, 'denied', 'BEHAVIOR_AUTHORITY_EXPIRED')
        request = {k: entry[k] for k in ('id', 'route', 'stream_id', 'category', 'action', 'origin',
                                        'text_digest', 'message_id')}
        try:
            async with asyncio.timeout(FINAL_TIMEOUT_SECONDS):
                # Recheck target policy after queueing. Never call the adapter here.
                with self._stage(entry, 'route'):
                    await self._adapter_route({'route': entry['route'], 'connection': entry['connection']})
                names = ['identity'] if entry['category'] == 'management' else entry['providers']
                for name in names:
                    entry['provider_calls'] += 1
                    with self._stage(entry, name):
                        result = await self._provider(name, request)
                    if result['decision'] == 'deny':
                        return self._record(entry, 'denied', name + ':' + result.get('reason', 'policy'))
        except asyncio.CancelledError:
            self._record(entry, 'not_submitted', 'cancelled')
            raise
        except Exception as exc:
            return self._record(entry, 'denied', type(exc).__name__ + ':' + str(exc)[:160])
        if entry['category'] == 'management' and not live(entry['authority'], time.monotonic()):
            return self._record(entry, 'denied', 'BEHAVIOR_AUTHORITY_EXPIRED')
        return self._record(entry, 'permitted')

    async def capability(self, plugin, capability, args):
        if plugin != ADAPTER:
            raise PermissionError('BEHAVIOR_ADAPTER_ONLY')
        phase = args.get('phase')
        if phase == 'preflight':
            return await self.prepare(plugin, args, allocate=False)
        if phase == 'prepare':
            return await self.prepare(plugin, args)
        if phase == 'final':
            return await self.final(plugin, args)
        if phase == 'result':
            entry = self.actions.get(args.get('reference'))
            state = args.get('state')
            if (entry and entry['owner'] == plugin and entry['state'] in ('permitted', 'submitted')
                    and state in ('not_submitted', 'submitted', 'confirmed', 'unknown', 'failed')):
                return self._record(entry, state)
            return {'allowed': False, 'reason': 'BEHAVIOR_RESULT_INVALID'}
        raise ValueError('BEHAVIOR_PHASE_INVALID')

    @contextmanager
    def output(self, message_id):
        token = outbound.set({'message_id': message_id})
        try:
            yield
        finally:
            outbound.reset(token)

    async def platform_check(self, message, route_key, driver):
        """Non-QQ final gate; patched QQ performs the check on its concrete leaf actions."""
        if not self.behavior_enabled:
            return
        from src.plugin_runtime.host.message_utils import PluginMessageUtils
        data = PluginMessageUtils._session_message_to_dict(message, include_binary_data=False)
        route = route_from_message(data)
        route.update(platform=route_key.platform, account_id=route_key.account_id, scope=route_key.scope)
        target = self.target(route)
        if target is None:
            return
        if route['platform'] == 'qq':
            if driver.descriptor.plugin_id != ADAPTER or self._qq_contract() is None:
                raise PermissionError('BEHAVIOR_ADAPTER_CONTRACT_UNAVAILABLE')
            return
        invocation = current.get()
        origin = dict(invocation.origin) if invocation else {'kind': 'host'}
        stream = await self._resolve(route)
        self.check_origin(origin, stream, target)
        request = dict(id=contexts.generation + ':' + secrets.token_hex(16), route=route,
            stream_id=stream, category='social', action='platform.message', origin=origin,
            message_id=message.message_id, text_digest='')
        async with asyncio.timeout(FINAL_TIMEOUT_SECONDS):
            for name in target['providers']:
                result = await self._provider(name, request)
                if result['decision'] == 'deny':
                    raise PermissionError('BEHAVIOR_DENIED:' + name + ':' + result.get('reason', 'policy'))
        return dict(request, results=invocation.results if invocation else [])

    def platform_result(self, entry, state):
        if entry is not None:
            self._record(entry, state)


_policy = None


def get_policy():
    global _policy
    if _policy is None:
        _policy = BehaviorPolicy()
    return _policy


def send_outcome(sent):
    invocation = current.get()
    states = {r['action_id']: r['state'] for r in invocation.results}.values() if invocation else []
    states = set(states)
    if 'confirmed' in states and states-{'confirmed'}:
        return 'partial'
    if states & {'unknown', 'submitted', 'permitted'}:
        return 'unknown'
    if 'confirmed' in states or sent:
        return 'confirmed'
    if 'failed' in states:
        return 'failed'
    return 'not_submitted'
