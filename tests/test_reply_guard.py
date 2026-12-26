"""Replyer guard on the assembled Host, with synthetic provider results."""
from enum import Enum
import os
import sys
from types import SimpleNamespace

import pytest

if not os.environ.get('MAITOGETHER_TEST_HOST'):
    pytest.skip('requires the assembled Host', allow_module_level=True)
sys.path.insert(0, os.environ['MAITOGETHER_TEST_HOST'])
from src.llm_models.exceptions import EmptyResponseException, RespNotOkException
from src.llm_models.payload_content.context_item import ContextRefusalPart
from src.llm_models.reply_guard import (
    ReplyBlocked, check_generated_reply, check_reply_error, check_reply_status,
)

NOTICE = (
    'A response attempt was blocked by content safety filters: The prompt could not be submitted.',
    "The prompt contains sensitive words that violate Google's",
    '[Generative AI Prohibited Use policy]',
    '(https://policies.google.com/terms/generative-ai/use-policy).Try rephrasing the prompt.'
    'If you think this was an error,[send feedback]',
)


@pytest.mark.parametrize('text,category', [
    (' '.join(NOTICE), 'safety_notice'),
    ('\n'.join(NOTICE).upper(), 'safety_notice'),
    ('正常开头' + ''.join(NOTICE), 'safety_notice'),
    ('⚠️ Warning: ' + NOTICE[1].replace("'", '’'), 'safety_notice'),
    (NOTICE[2] + NOTICE[3], 'safety_notice'),
    ('{"error":{"message":"private diagnostic","type":"quota"}}', 'error_json'),
    ('~~~json\n{"error":"private diagnostic"}\n~~~', 'error_json'),
    ('<html><title>502 Bad Gateway</title></html>', 'gateway_error'),
    ('HTTP/1.1 503 Service Unavailable', 'gateway_error'),
    ('Error: Incorrect API key provided: private diagnostic', 'account_error'),
    ('账户余额不足：请充值', 'account_error'),
])
def test_anomalous_body(text, category):
    with pytest.raises(ReplyBlocked) as exc:
        check_generated_reply(SimpleNamespace(response=text, output_items=()))
    assert exc.value.category == category
    assert 'private diagnostic' not in str(exc.value) and text not in str(exc.value)


@pytest.mark.parametrize('text', [
    '', '  ', '今天不想拍照啦，下次吧w', 'I cannot help with that request.',
    'Good morning!', '你可以搜一下 502 Bad Gateway 的含义', '你说的 RP 是什么呀',
    'The phrase “A response attempt was blocked by content safety filters” is an error message.',
    'Generative AI Prohibited Use policy', 'https://policies.google.com/terms/generative-ai/use-policy',
    '{"message":"hello", "status":"ok"}', '我有点生气，先不理你了',
])
def test_ordinary_text_and_empty_fallback_pass(text):
    check_generated_reply(SimpleNamespace(response=text, output_items=(), reasoning=NOTICE[0]))


class Reason(Enum):
    SAFETY = 3


@pytest.mark.parametrize('raw', [
    {'choices': [{'finish_reason': 'content_filter'}]},
    SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(refusal='private diagnostic'))]),
    {'candidates': [{'finishReason': 'PROHIBITED_CONTENT'}]},
    SimpleNamespace(prompt_feedback=SimpleNamespace(block_reason=Reason.SAFETY)),
    {'promptFeedback': {'blockReason': 'BLOCKLIST'}},
    {'incomplete_details': {'reason': 'content_filter'}},
    {'stop_reason': 'refusal'},
    {'error': {'innererror': {'code': 'ResponsibleAIPolicyViolation'}}},
])
def test_filtered_and_empty(raw):
    with pytest.raises(ReplyBlocked):
        check_reply_status('maisaka.replyer', raw)
    with pytest.raises(ReplyBlocked):
        check_reply_error('replyer', EmptyResponseException(raw))
    check_reply_status('planner', raw)
    check_reply_error('planner', EmptyResponseException(raw))


def test_typed_refusal_alongside_text():
    item = SimpleNamespace(parts=(ContextRefusalPart(refusal='private diagnostic'),))
    with pytest.raises(ReplyBlocked):
        check_generated_reply(SimpleNamespace(response='partial', output_items=(item,)))


def test_explicit_filter_http_error_only():
    with pytest.raises(ReplyBlocked):
        check_reply_error('maisaka.replyer', RespNotOkException(400, '{"code":"content_filter"}'))
    check_reply_error('maisaka.replyer', RespNotOkException(503, 'temporarily unavailable'))
    check_reply_error('maisaka.replyer', EmptyResponseException(None))
    check_reply_status('replyer', {'choices': [{'finish_reason': 'stop', 'message': {'refusal': None}}]})
