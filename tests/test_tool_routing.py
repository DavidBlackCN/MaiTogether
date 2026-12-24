from types import SimpleNamespace

import pytest
from test_policy import ROUTE  # imports the selected Host modules
from src.plugin_runtime.behavior_policy.tool_routing import (
    dedicated_tools, intake_message, restore_selfie_items, selfie_request, tool_key, turn_tools, weave_selfie_items,
)


@pytest.mark.parametrize('text,tool', [
    ('你能不能尝试画一张自拍图', 'maiweave_show_life'),
    ('@00000000-0000-4000-8000-000000000001 你能不能尝试画一张自拍图', 'maiweave_show_life'),
    ('给我发张自拍', 'maiweave_show_life'),
    ('你可以帮我画一张你的自拍吗', 'maiweave_show_life'),
    ('你能生成一张现在的自拍吗', 'maiweave_show_life'),
    ('请用麦麦绘图画一张自拍', 'draw'),
    ('画一张水彩风格的自拍', 'styled_draw'),
    ('把自拍换成水彩风格', 'edit_image'),
    ('自拍画好了吗', 'draw_status'),
    ('我想看看你现在在干什么', 'maiweave_show_life'),
    ('我想看看你今天的穿搭', 'wardrobe_today'),
    ('把这张自拍换个背景', 'edit_image'),
    ('帮我画一只猫', 'draw'),
    ('请画一幅水彩风格的风景画', 'styled_draw'),
    ('帮我把这张自拍换成蓝色背景', 'edit_image'),
    ('查一下绘图进度', 'draw_status'),
    ('给我这条消息贴一个赞', 'emoji_like'),
    ('给这条消息贴一个表情', 'emoji_like'),
    ('你今天穿什么', 'wardrobe_today'),
    ('你长什么样', 'search_self_information'),
    ('你今天有什么安排', 'maiweave_query'),
    ('你能不能查一下今天的模型费用', 'expenses_summary'),
    ('帮我搜一下最新消息', 'search'),
    ('抽一张塔罗牌', 'tarot_draw'),
])
def test_direct_request(text, tool):
    assert tool in [name for _, name in dedicated_tools(text)]
    original = dict(is_at=True, is_mentioned=True, processed_plain_text=text)
    forwarded = intake_message(original)
    assert not forwarded['is_at'] and not forwarded['is_mentioned']
    assert original['is_at'] and original['is_mentioned']
    assert forwarded['processed_plain_text'] == text


@pytest.mark.parametrize('text', [
    '帮我写一份图像生成调研报告', '每天提醒我拍自拍', '明天八点给我画张图', '定时推送模型费用',
    '交给MaiWork画个海报', '帮我批量生成十张海报', '帮我整理成文档，附上一张自拍',
    '/mw do 画一个海报', '/mw 取消 T-1', '你能不能帮忙', '今天吃了吗', None,
])
def test_normal_work_and_chat_preserve_signals(text):
    assert not dedicated_tools(text)
    message = dict(is_at=True, processed_plain_text=text)
    assert intake_message(message) is message


def test_progress_alias_and_registry_name():
    assert intake_message({'processed_plain_text':'/mw 看进度'})['processed_plain_text']=='/mw'
    other = {'processed_plain_text':'/mw 看进度 T-2'}
    assert intake_message(other) is other
    spec = SimpleNamespace(provider_name='maimai-drawpic-plugin', name='plugin_draw',
                           metadata={'registry_original_name':'draw'})
    assert tool_key(spec) in dedicated_tools('用麦麦绘图画一张自拍图')


@pytest.mark.parametrize('later, expected', [
    (['本小姐在呢'], 'maiweave_show_life'),
    (['天气真好', '帮我画一只猫'], 'draw'),
    (['换个话题', '帮我搜一下新闻'], 'search'),
    (['不要画了'], None),
    (['/mw 看进度'], None),
    (['明天帮我画一张'], None),
    (['闲聊'] * 5, None),
])
def test_group_turn(later, expected):
    messages = [SimpleNamespace(processed_plain_text=t) for t in ['画一张自拍图', *later]]
    tools, _ = turn_tools(messages)
    assert (tools[0][1] if tools else None) == expected


@pytest.mark.parametrize('text, match', [
    ('@nickname 你能不能尝试画一张自拍图', True),
    ('帮我画一张你的自拍', True),
    ('画一张水彩风格的自拍', False),
    ('不要发自拍了', False),
    ('自拍', False),
    ('把上次的自拍再发一遍', False),
    ('给我发一张自拍，不要配文字', False),
    ('每天给我发张自拍', False),
])
def test_weave_copy_only(text, match):
    original = [{'type':'text','text':'<message msg_id="1">' + text + '</message>'}]
    items = [{'item_type':'UserMessageItem','parts':original}]
    payload = {'items':items,'tool_definitions':[{'function':{'name':'maiweave_show_life'}}]}
    assert weave_selfie_items(payload) is None
    with selfie_request(dedicated_tools(text), text):
        assert weave_selfie_items({'items':items}) is None
        changed = weave_selfie_items(payload)
        assert bool(changed) is match
        if match:
            assert '给我发张自拍' in payload['items'][0]['parts'][0]['text']
            assert items[0]['parts'] == original and text in original[0]['text']
            restore_selfie_items(payload, changed)
            assert payload['items'] == items
    assert weave_selfie_items(payload) is None
