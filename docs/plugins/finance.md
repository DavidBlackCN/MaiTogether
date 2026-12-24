# 财务总结与 API 余额查询

**财务总结**读本机的调用记录，回答用了多少、按模型单价估算花了多少。**API 余额查询**向各平台查询还剩多少。其他应用可能与麦麦共用账户，套餐也可能按次数结算，两份报告的数字不一定能对上。

## 安装和首次检查

可按需安装财务总结 2.1.0 和 API 余额查询 2.2.0。使用带财务插件的 MaiTogether 包时，复制其中对应的插件目录即可。单独安装时将插件包解压到当前实例的 `plugins/`，同一插件只保留一份。源码仓库为[财务总结](https://github.com/DavidBlackCN/maibot-expenses-summary-plugin)（选 `v2` 分支）和 [API 余额查询](https://github.com/DavidBlackCN/maibot-api-balance-plugin)（选 `main`）。安装前核对 `_manifest.json` 中的版本。

1. 在各插件的 **私聊**（`private`）里把自己的 QQ 号加入 `ids`。默认还会用 [MaiIdentity](maiidentity.md) 核对管理员身份。独立安装可关闭 `admin_only`，仅使用名单。
2. 发 `/今日财报`，核对各模型的调用次数、Token、费用和占比。`/昨日财报`、`/七日财报`、`/本周财报` 分别统计昨天、今天以前的七个完整自然日和本周至今。`unit` 只改显示，不换汇。达到宿主滚动排名的 50 个模型上限时，费用只报小计。
3. 在余额插件的“账户 → 查询渠道”添加账户。查 DeepSeek 官方余额时，选 `deepseek`，填 API Key 并启用即可，站点和其他平台专用字段保持默认。私聊要查全部账户时，在“私聊 → 渠道查询范围”选 `all`，再发 `/余额 deepseek` 验证。同一平台的多个账户可分别填写唯一简称，如 `主号` 和 `备用号`。简称会显示在图片和文字报告中，也用于筛选和群聊授权。列表编辑器可能显示凭据，避免分享配置页。

## 分别设置私聊和群聊

两个插件各有自己的 `private` 和 `group`。私聊名单填 QQ 号，群聊名单填群号，均为数字字符串。`list_mode` 选 `whitelist` 只允许名单内的 ID，留空无人可查。选 `blacklist` 排除名单内的 ID，留空允许全部通过名单检查。群聊默认关闭，开启后获准群的所有成员都能查询。

- **财报**包含整台实例的统计。`details` 默认 `named`，显示真实模型名。`anonymous` 仅隐藏名称，按当期排名编号。`summary` 只显示合计。`limit` 控制显示数量，默认 8，最多 12。
- **余额**共用一份账户凭据。`channel_mode` 决定哪些渠道可查询，`channel_aliases` 逐项填渠道简称。私聊和群聊都默认用 `whitelist`，只查名单内的唯一简称，留空不查。`all` 忽略名单，查全部已启用渠道。`blacklist` 排除指定简称，留空查全部。手动查询和每日发送使用同一范围。群里只开放特定账户时建议用渠道白名单，避免新增渠道的余额自动公开。
- **显示方式**由 `mode`（`image` 或 `text`）与 `theme`（`light` 或 `dark`）控制。浏览器无法渲染时改发文字。

## 财报问答与每日发送

财报的 `tool` 默认关闭。开启后，群白名单直接用于问答，黑名单模式另在 `group.tool_groups` 指定允许的群。私聊发 `/财报会话`，把返回的完整会话 ID 加入 `private.tool_sessions`。变更问答范围后重载插件。`tool_models` 默认让问答沿用财报明细，关闭后只向聊天模型提供汇总。`commentary` 可额外调用一次模型生成财报简评，默认关闭。

在对应分组中打开 `daily`，设置宿主本地时间 `time` 和接收列表 `recipients`。只向通过名单检查且能唯一匹配的已有会话发送昨日财报或当前余额。留空不发。被拦截或未确认送达时不自动补发。

群推送还要在[行为配置](../configuration.md)的目标群 `autonomous_plugins` 中单独允许对应插件。财报用 `davidblackcn.maibot-expenses-summary-plugin`，余额用 `davidblackcn.maibot-api-balance-plugin`。仅手动查询无需增加后台权限。
