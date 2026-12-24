"""Select tools for a single user request. Never execute an action or change a permission."""
from contextlib import contextmanager
from contextvars import ContextVar
import re

WORK = ('chartyr.maiwork', 'maiwork_handoff')
DRAW = 'maimai-drawpic-plugin'
LIFE_IMAGE = ('ilworkcn.maiweave', 'maiweave_show_life')
WARDROBE = 'github.nethielchou.mai-wardrobe'
SEARCH = 'kamionichan.search_hub'

# A scheduled drawing, a report with illustrations, or an explicit assignment is still work.
_BACKGROUND = re.compile(
    r'maiwork|/mw\b|派(?:单|活)|交给后台|后台任务|提醒|定时|每[天日周月晚]|到时候|持续跟|长期跟|'
    r'监控|盯[着住]|稍后|(?:分钟|小时|天)后|每隔|'
    r'[零一二三四五六七八九十两0-9]{1,3}点(?:钟|半|再|给|帮|发|画)|(?:明天|后天|下周|今晚).{0,10}(?:再|给我|发|画|点)|'
    r'调研|报告|文档|演示稿|ppt|代码|脚本|工作流|整理成|收集资料|搜集资料|批量', re.I)
_DRAW_ACTIONS = (
    (r'绘图(?:任务|进度|状态)|画完了?吗|画好了吗|画到哪|自拍(?:图)?画好没', DRAW, ('draw_status',)),
    (r'改图|修图|图生图|重绘|扩图|(?:自拍|照片).{0,8}(?:修一下|改一下|换个|换成|换背景|改成|去掉|加上)|(?:这张|上张|刚才的?|这幅|图片|照片).{0,16}(?:改成|改为|换成|换个|换背景|去掉|加上|去除|改一?下)|'
     r'(?:改|修|编辑|修改)(?:一下|下)?(?:这张|图片|照片|自拍)', DRAW, ('edit_image',)),
)
_RULES = (
    (r'自拍|自画像|文生图|绘图|画图|生图|(?:帮我|给我|请你?|试着|尝试)画|画(?:一|下|出|你|我|自己|[幅张个只条朵]|两张)|'
     r'(?:生成|创作|绘制|做)(?:一?[幅张个])?.{0,18}(?:插画|头像|图片|照片|壁纸|海报|配图|立绘|表情包)', DRAW, ('draw',)),
    (r'贴.{0,8}(?:表情|爱心|赞|emoji)|(?:这条|这句|消息|给我).{0,8}(?:点赞|点个赞|点个爱心)|表情回应',
     'github.cateye.set-msg-emoji-like', ('emoji_like',)),
    (r'衣橱|衣柜|你有哪些衣服', WARDROBE, ('wardrobe_list',)),
    (r'今天穿|穿的?什么|穿啥|穿搭|现在穿', WARDROBE, ('wardrobe_today',)),
    (r'给你换|换上|你穿上|换一?套衣服', WARDROBE, ('wardrobe_wear',)),
    (r'你.{0,5}(?:长什么样|长啥样|的外貌|的长相|的发色|的瞳色|多高|的身高)', 'valleywinds.self-identity',
     ('search_self_information',)),
    (r'你的日程|你.{0,6}(?:在干嘛|在做什么|有什么安排|忙什么|的行程)', 'ilworkcn.maiweave', ('maiweave_query',)),
    (r'财报|(?:模型|调用|token|麦麦|机器人|api).{0,8}(?:费用|花费|用量|开销|花了|消耗)|(?:今天|本月|这周)花了多少',
     'davidblackcn.maibot-expenses-summary-plugin', ('expenses_summary',)),
    (r'抽.{0,5}塔罗|塔罗牌', 'github.a0000xz.maibot-tarots-plugin', ('tarot_draw',)),
    (r'搜一下|搜一搜|上网查|联网搜|搜索一下|搜下|帮我搜|查一下.{0,12}(?:新闻|最新|官网)', SEARCH, ('search', 'read_source')),
)
_DRAW_ACTIONS = tuple((re.compile(pattern, re.I), plugin, names) for pattern, plugin, names in _DRAW_ACTIONS)
_RULES = tuple((re.compile(pattern, re.I), plugin, names) for pattern, plugin, names in _RULES)


def tool_key(spec):
    return (spec.provider_name, spec.metadata.get('registry_original_name', spec.name))


def exclude_tool(source, preferred):
    if not preferred:
        return False
    # Do not replace a requested drawing with a different plugin's image generation.
    return (source == WORK or (source == LIFE_IMAGE and preferred[0][0] == DRAW)
            or (source[0] == DRAW and preferred[0] == LIFE_IMAGE))


_ART = re.compile(r'麦麦绘图|drawpic|绘图插件|绘图工具|预设|风格|画风|水彩|油画|像素画|赛博朋克|'
                  r'海报|壁纸|头像|立绘|插画|素描|漫画|二次元|写实|自画像|'
                  r'(?:画|生成|绘制).{0,10}(?:我的|我自己|一只|别人|其他人).{0,6}自拍', re.I)
_CANCEL = re.compile(r'算了|取消|不用了|(?:不用|不必|不要|别|停止|不想)(?:再|给我|帮我|看|要|发|画|拍|生成|绘制|自拍)')
_SELFIE = re.compile(
    r'(?:你|请|能不能|能|可以|可不可以|麻烦|尝试|试试|帮我|给我|再|现在|我想看|想看|看看|来|'
    r'发|拍|画|生成|绘制|一下|一张|张|个|的|自己|此刻|当前|\s)*'
    r'自拍(?:照片|照|图)?[呀啊吧吗嘛呢。！!？?~～\s]*')


def dedicated_tools(text):
    """Match only the current utterance. No transcript, tool output or previous assignment."""
    if not isinstance(text, str) or not text.strip() or text.lstrip().startswith('/') or _BACKGROUND.search(text):
        return ()
    if _CANCEL.search(text) or re.search('自拍(?:杆|教程)', text):
        return ()
    # Editing and job status take precedence over the subject of the picture.
    for pattern, plugin, names in _DRAW_ACTIONS:
        if pattern.search(text):
            return ((plugin, names[0]),)
    if not _ART.search(text) and re.search(
            r'自拍|(?:看看|想看)(?:现在|此刻)?的?你(?:[呀啊吧。！!？?\s]*$|现在在|在干|在做)|'
            r'发.{0,10}(?:照片|生活照|刚才做的)|刚才.{0,16}照片|生活配图', text):
        return (LIFE_IMAGE,)
    for pattern, plugin, names in _RULES:
        if pattern.search(text):
            if plugin == DRAW and 'draw' in names and re.search('预设|风格|画风', text):
                names = (*names, 'draw_styles', 'styled_draw')
            return tuple((plugin, name) for name in names)
    return ()


def turn_tools(messages):
    """A group member may speak between an image request and its list/send steps."""
    for index, message in enumerate(reversed(messages[-5:])):
        text = message.processed_plain_text or ''
        if text.lstrip().startswith('/') or _BACKGROUND.search(text) or _CANCEL.search(text):
            break
        tools = dedicated_tools(text)
        if tools:
            if not index or tools[0] == LIFE_IMAGE or tools[0][0] == DRAW:
                return tools, text
            break
    return (), ''


def handoff_sources(messages, now):
    """Only newly ingested messages can authorize a Planner handoff.

    Trigger fallbacks on timers and continuations may refer to old history.
    A stale backlog on startup is not a new instruction either.
    """
    sources = set()
    for message in messages:
        mid = str(message.message_id or '').strip()
        text = (message.processed_plain_text or '').strip()
        if not mid or not text or text.startswith(('/', '!', '#', '！')) or dedicated_tools(text):
            continue
        if abs(now - message.timestamp.timestamp()) <= 600:
            sources.add(mid)
    return sources


_plain_selfie = ContextVar('maiweave_plain_selfie', default='')


@contextmanager
def selfie_request(tools, text):
    # Bind only a plain user request in this turn, never a quoted example or a previous turn.
    request = re.sub(r'^@\S+\s+', '', text.strip())
    active = (tools == (LIFE_IMAGE,) and _SELFIE.fullmatch(request)
              and re.search('画|拍|发|看|生成|绘制|来', request.partition('自拍')[0]))
    token = _plain_selfie.set(request if active else '')
    try:
        yield
    finally:
        _plain_selfie.reset(token)


def weave_selfie_items(args):
    """MaiWeave recognizes a short allowlist for a current-activity selfie. Adapt only its copy."""
    request = _plain_selfie.get()
    if not request or not any(t.get('function', {}).get('name') == LIFE_IMAGE[1]
                              for t in args.get('tool_definitions') or ()):
        return None
    items = args.get('items', [])
    checked = 0
    for index in range(len(items) - 1, -1, -1):
        item = items[index]
        if item.get('item_type') != 'UserMessageItem':
            continue
        parts = item.get('parts') or []
        if not parts or any(p.get('type') != 'text' for p in parts):
            continue
        raw = ''.join(p.get('text', '') for p in parts)
        header, _, body = raw.partition('>')
        if header.startswith(('<plugin_proactive_task', '<internal_', '<subagent_result')) or 'is_self_message="true"' in header:
            break
        if not header.startswith('<message '):
            continue
        checked += 1
        if checked > 5:
            break
        body = body.removesuffix('</message>').strip()
        if body != request and not (body.startswith('@') and body.endswith(request)
                                    and re.fullmatch(r'@\S+\s*', body[:-len(request)])):
            continue
        replacement = [{'type': 'text', 'text': header + '>\n给我发张自拍</message>'}]
        args['items'] = list(items)
        args['items'][index] = {**item, 'parts': replacement}
        return header, parts
    return None


def restore_selfie_items(modified, original):
    if original and modified:
        header, parts = original
        for item in modified.get('items', []):
            if item.get('parts') == [{'type': 'text', 'text': header + '>\n给我发张自拍</message>'}]:
                item['parts'] = parts
                break


def intake_message(message):
    """Keep group context for MaiWork without starting a second, asynchronous @ decision."""
    if not isinstance(message, dict):
        return message
    if str(message.get('processed_plain_text') or '').split() == ['/mw', '看进度']:
        return {**message, 'processed_plain_text': '/mw'}
    if ((message.get('is_at') or message.get('is_mentioned'))
            and dedicated_tools(message.get('processed_plain_text'))):
        return {**message, 'is_at': False, 'is_mentioned': False}
    return message
