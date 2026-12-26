"""Keep provider refusals and diagnostic payloads out of visible chat replies."""
import json
import re
import unicodedata

from .exceptions import LLMRequestError
from .payload_content.context_item import ContextRefusalPart


class ReplyBlocked(LLMRequestError):
    """Terminal result. Only a fixed category may reach logs or the Planner."""

    def __init__(self, category):
        self.category = category
        super().__init__("上游未返回可发送的回复，本轮停止发送，请勿重试。")


_BLOCKED = frozenset({
    'content_filter', 'content_filtered', 'content_policy_violation', 'content_management_policy',
    'responsibleaipolicyviolation', 'safety', 'refusal', 'prohibited_content', 'blocklist',
    'image_safety', 'image_prohibited_content', 'spii', 'recitation',
})
_SAFETY_NOTICE = re.compile(
    r'a response attempt was blocked by content safety filters\b'
    r'|the prompt contains sensitive words that violate google[’\x27]s\b'
    r'|the prompt could not be submitted\.?(?:$|\s+(?:the prompt contains|try rephrasing))'
    r'|your request was blocked by (?:our |the )?content (?:safety |management )?filters?\b'
)
_GATEWAY = re.compile(
    r'(?:(?:http(?:/[\d.]+)?|error(?: code)?)[: ]+)?'
    r'(?:502 bad gateway|503 service (?:temporarily )?unavailable|504 gateway time[- ]?out|'
    r'500 internal server error|401 unauthorized|429 too many requests)(?:$|[\s:;.<-])'
)
_CREDENTIAL = re.compile(
    r'(?:incorrect api key provided|invalid api key|authentication failed|insufficient (?:quota|balance)|'
    r'you exceeded your current quota|账户余额不足|账号余额不足|api ?key 无效)'
    r'(?:$|[:：]|[.,]\s*(?:please|you can)|\s*[(（])'
)


def _field(obj, name):
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def _code(value):
    return str(getattr(value, 'name', value) or '').strip().casefold().rsplit('.', 1)[-1]


def _first(value):
    return value[0] if isinstance(value, (tuple, list)) and value else None


def _error_code(error):
    return any(_code(_field(error, key)) in _BLOCKED for key in ('code', 'type', 'reason'))


def check_reply_status(request_type, raw):
    """Check only response metadata, never prompts, tool arguments or reasoning."""
    if request_type not in ('maisaka.replyer', 'replyer') or raw is None:
        return
    choice = _first(_field(raw, 'choices'))
    candidate = _first(_field(raw, 'candidates'))
    feedback = _field(raw, 'prompt_feedback') or _field(raw, 'promptFeedback')
    reasons = (_field(choice, 'finish_reason'), _field(raw, 'finish_reason'), _field(raw, 'stop_reason'),
               _field(candidate, 'finish_reason'), _field(candidate, 'finishReason'),
               _field(feedback, 'block_reason'), _field(feedback, 'blockReason'))
    error = _field(raw, 'error')
    if (any(_code(value) in _BLOCKED for value in reasons)
            or _field(_field(choice, 'message'), 'refusal') or _field(raw, 'refusal')
            or _error_code(_field(raw, 'incomplete_details')) or _error_code(error)
            or _error_code(_field(error, 'innererror'))):
        raise ReplyBlocked('provider_refusal')


def check_reply_error(request_type, exc):
    """A filtered empty/error response must not be retried on another model."""
    if request_type not in ('maisaka.replyer', 'replyer'):
        return
    check_reply_status(request_type, getattr(exc, 'ext_info', None))
    message = getattr(exc, 'message', None)
    if isinstance(message, str) and (
        _SAFETY_NOTICE.search(message.casefold())
        or re.search(r'\b(?:content_filter(?:ed)?|content_policy_violation|ResponsibleAIPolicyViolation)\b',
                     message, re.I)
    ):
        raise ReplyBlocked('provider_refusal') from None


def _text_problem(text):
    text = text.strip()
    if not text:
        return None
    if text.startswith(('{', '~~~', '\x60\x60\x60')):
        payload = text
        if text.startswith(('\x60\x60\x60', '~~~')) and text.endswith(text[:3]):
            payload = re.sub(r'^json\s*', '', text[3:-3].strip(), flags=re.I)
        try:
            obj = json.loads(payload)
        except (ValueError, RecursionError):
            obj = None
        if isinstance(obj, dict):
            check_reply_status('replyer', obj)
            error = obj.get('error')
            if (isinstance(error, dict) and error.get('message')
                    or isinstance(error, str) and error and set(obj) <= {'error', 'code', 'message', 'status', 'type'}
                    or obj.get('message') and str(obj.get('status_code', obj.get('code', ''))) in
                    {'400', '401', '402', '403', '429', '500', '502', '503', '504'}):
                return 'error_json'
    visible = unicodedata.normalize('NFKC', text).casefold()
    visible = re.sub(r'[\u200b-\u200d\ufeff]', '', visible)
    visible = ' '.join(visible.split())
    head = visible.lstrip('⚠️ *#>[\x60')
    head = re.sub(r'^(?:error|warning|api error|错误|警告)\s*[:：]\s*', '', head)
    if (_SAFETY_NOTICE.match(head)
            or ('a response attempt was blocked by content safety filters' in visible
                and 'the prompt could not be submitted' in visible)
            or ('policies.google.com/terms/generative-ai/use-policy' in visible
                and 'try rephrasing the prompt' in visible)):
        return 'safety_notice'
    if _GATEWAY.match(head) or (head.startswith(('<!doctype html', '<html'))
                                and re.search(r'<(?:title|h1)>\s*(?:[45]\d\d\b|bad gateway|access denied|just a moment)', head)):
        return 'gateway_error'
    if _CREDENTIAL.match(head):
        return 'account_error'
    return None


def check_generated_reply(result):
    """Run before any reply hook, translation, or continuation can consume this output."""
    if any(isinstance(part, ContextRefusalPart)
           for item in result.output_items for part in getattr(item, 'parts', ())):
        raise ReplyBlocked('provider_refusal')
    problem = _text_problem(result.response or '')
    if problem:
        raise ReplyBlocked(problem)
