"""Keep the reviewed MaiWork reader separate from live work intake."""
from importlib import import_module
import logging

from .tool_routing import dedicated_tools

logger = logging.getLogger(__name__)


class HistoryOnly:
    """Applied to the plugin's own Profiles class inside its Runner namespace."""

    def _record_asks(self, conn, gid, batch_msgs, asks):
        # Never let a transcript create, modify or close live pending rows.
        # MaiWork independently revisits undecided @ messages in recover_pending_asks.
        return []

    def _excluded(self, row):
        decision = row.get('decision') or {}
        return (row.get('reason') == self._ASK_VIA or decision.get('via') == self._ASK_VIA
                or bool(dedicated_tools(row.get('text'))))

    async def _classify_pending(self, gid, rows, now):
        eligible = []
        for row in rows:
            if self._excluded(row):
                self.pending_asks.decide(gid, row['message_id'], {
                    'kind': 'none', 'why': '历史提炼或专用插件请求，不交给 MaiWork',
                })
            else:
                eligible.append(row)
        return await super()._classify_pending(gid, eligible, now) if eligible else 0

    def apply_pending_ask(self, gid, mid):
        # A pre-update decision may be retrying after a failed write. Never
        # replay it as a task, goal or reminder. Do not touch existing requests.
        row = self.pending_asks.get(gid, mid)
        if row and row['state'] == 'decided' and self._excluded(row):
            self.pending_asks.complete(gid, mid, result_kind='screened')
            return False
        return super().apply_pending_ask(gid, mid)


def bind_maiwork(meta):
    # MaiWork imports Profiles when it constructs each app, including on first
    # enable via config reload. Bind before start(), not after the first tick.
    if meta.version != '0.17.1':
        logger.warning('MaiWork %s 未验证，未启用群画像接单隔离', meta.version)
        return
    module = import_module(f'{meta.module_name}.maiwork.profile')
    original = module.Profiles
    if issubclass(original, HistoryOnly):
        return

    class Profiles(HistoryOnly, original):
        _PROMPT_SYSTEM = original._PROMPT_SYSTEM + (
            '\n本次只更新群画像和成员注记。忽略上述请求提取规则和待判标记，不输出请求行。'
            '待判消息由单独的流程处理。'
        )

    module.Profiles = Profiles
    logger.info('MaiWork 群画像接单隔离已启用')
