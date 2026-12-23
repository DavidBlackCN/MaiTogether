# 财务总结与 API 余额查询

**财务总结**读本机的调用记录，回答用了多少、按模型单价估算花了多少。**API 余额查询**向各平台查询还剩多少。其他应用可能与麦麦共用账户，套餐也可能按次数结算，两份报告的数字不一定能对上。

## 安装和首次检查

按需安装一个或两个 2.0.0 插件。使用带财务插件的 MaiTogether 包时，复制其中对应的插件目录即可。单独安装时将插件包解压到当前实例的 `plugins/`，同一插件只保留一份。源码仓库为[财务总结](https://github.com/DavidBlackCN/maibot-expenses-summary-plugin)（选 `v2` 分支）和 [API 余额查询](https://github.com/DavidBlackCN/maibot-api-balance-plugin)（选 `main`）。安装前核对 `_manifest.json` 中的版本。

1. 两个插件默认使用 [MaiIdentity](maiidentity.md)。先将自己的 QQ 号加入 `management.admin_accounts`，同时允许该账号私聊。管理员查询失败时插件不会发送报告。
2. 私聊发送 `/今日财报`。核对模型单价和统计范围，所有单价的币种一致时才改 `report.unit`。`/昨日财报`、`/七日财报`、`/本周财报` 分别统计昨天、今天以前的七个完整自然日和本周至今。显示“明细小计”时，查询范围已达到宿主的 50 个模型上限。
3. 在余额插件的“账户 → 查询渠道”添加一个渠道。核对平台和地区，填对应平台的查询凭据后启用，私聊发 `/余额 1` 验证，再逐项添加。`/余额` 查全部，`/余额 简称` 按简称筛选。列表编辑器可能直接显示凭据，避免分享配置页。插件不复用宿主密钥，也不通过试跑模型来判断可用性。

## 让麦麦回答用量问题

管理员私聊发 `/财报会话`，把拿到的会话 ID 加入 `report.tool_sessions`，重载插件。问“今天比昨天同期多花了多少”，聊天模型可调用 `expenses_summary` 获取完整小时的对比。问答会把结果交给当前聊天模型。`report.tool_models` 会向所有允许问答的会话开放模型名及费用，建议保持关闭。

如需管理员私聊财报带一句简评，可另开 `report.commentary`。费用和用量由程序计算，模型只负责措辞，默认使用 `utils` 任务，可能产生额外费用。问答、简评、定时发送均可独立选择。

## 群聊和每日推送

- 默认不开群。`report.groups` 中任何群成员都能查到**整台实例**的用量和估算费用，群命令省略模型名。开启 `report.group_tool` 后这些群也能使用问答。更改问答范围后重载插件。
- `schedule.enabled` 开启后，按本地时间 `schedule.time` 发送昨日财报或当前余额。`schedule.private_ids` 填管理员 QQ 号，需要已有且唯一的私聊会话。
- 只有财报支持群推送。群号需同时列入 `report.groups` 和 `schedule.group_ids`，还要在[行为配置](../configuration.md)的目标群 `autonomous_plugins` 中允许 `davidblackcn.maibot-expenses-summary-plugin`。群静音和睡眠期间仍会拦截。错过或未确认送达的日报不会自动补发。
- 余额只发管理员私聊，不能通过群聊、财报问答或模型简评读取。

两款插件使用同一套卡片样式。`display.theme` 可选 `light` 或 `dark`。浏览器无法渲染时自动使用文字，长期不需要图片可将 `display.mode` 设为 `text`。
