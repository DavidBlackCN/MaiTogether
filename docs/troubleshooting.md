# 常见问题

## 睡着后还能收到消息、调用模型吗？

可以。消息接收、聊天思考、唤醒和记忆按 MaiBot、MaiWeave 的原生方式运行。MaiTogether 在对外发送前询问 MaiWeave 是否允许本次回复或互动，并检查群静音。午睡时能否回话取决于 MaiWeave 的午睡静默设置。

想节省睡眠期间的模型调用，可分别设置普通群聊和普通私聊跳过 Planner，两个开关默认关闭。位置和对聊天历史的影响见 [MaiWeave 的睡眠设置](plugins/maiweave.md#睡眠和发言)。

## 装了插件却没回应

先看 MaiWeave 当前状态和 `/maihush status`，再搜索 Host 日志中的 `behavior_control`。从 0.7.12 起，发送被拦截时可以结合 `plugin`、`action` 和 `source` 确认来源。`source=background` 时，`reply_context=true` 表示这次发送带有已核验的原会话标记。普通直接回复无需这个标记。

图片已生成时，先在对应插件的任务页核对结果。若日志显示 `unknown`，先确认 QQ 是否已经收到，避免重复发送或重新计费。

| 原因 | 先检查什么 |
| --- | --- |
| `life:sleeping` | MaiWeave 当前是否处于睡眠静默期 |
| `life:busy` | 查看 `plugin` 和 `action`。MaiWeave 主动分享和空间发布会在工作、学习期间暂停。若其他插件向群聊或私聊投递时仍被忙碌拦截，请核对运行中的 Host 是否已更新至 0.7.14、是否使用默认生活接口，再看[发送分类](life-provider.md#发送前如何查询) |
| `life:not_ready`、`life:disabled` | MaiWeave 的生活功能是否已启用、加载完成 |
| `LIFE_PROVIDER_PROTOCOL` | MaiWeave 的行为接口版本、返回的行为类型和查询时间是否有效 |
| `life_state_stale` | 查询时间是否过期，宿主与插件的系统时间是否一致 |
| `LIFE_PROVIDER_MISSING`、超时 | MaiWeave 是否加载成功；其他必要插件是否正常 |
| `BEHAVIOR_BACKGROUND_TARGET_DENIED` | 运行配置中对应会话的名单是否与示例一致；清单外插件见[自动行动权限](configuration.md#哪些插件可以自动行动) |
| `BEHAVIOR_ADAPTER_CONTRACT_UNAVAILABLE` | 是否使用配套连接器，以及账号、scope 是否一致 |
| `BEHAVIOR_ACTION_UNCLASSIFIED` | 动作尚未支持；反馈动作名，不要直接关闭检查 |

MaiHush 和 QQ 连接器自己的群范围也会限制发送。群号、机器人账号填错，可能使预期的保护没有作用，或让正常操作被拒绝。

## 画自拍时调用了哪个插件

在日志里搜索「本轮优先工具」和「正文工具调用」。前者表示 Host 的推荐，后者记录模型实际调用。自 0.7.13 起，日常自拍优先走 `maiweave_show_life`。需要麦麦绘图时，可以说“用麦麦绘图画一张自拍”。如果只看到 `tool_search`，还要继续查看后续轮次。

出现「回复器触发了再审」意味着这条文字被驳回，请继续看规划器之后的动作。若同时出现 `trim_sleep_signoff` 缺少 `reply_tool_args`，检查 Host 是否已更新至 0.7.13 或更高版本并重启。

## 安装时提示版本不符或源码有修改

安装器只处理[当前版本清单](../baseline.json)对应的官方源码，防止覆盖你的改动。这项限制针对 Host 和配套连接器，不要求生态中的所有社区插件锁在同一批版本。

同版本安装可以重复执行。若提示未知修改，先查看报出的路径，保留自己的改动，再使用匹配的官方版本。升级或中断后的恢复见[更新与恢复](setup.md#更新与恢复)。

## 为什么只发出了一部分？

文件、转发和多条消息逐项检查，途中睡眠或静音会停止后续发送。超时也可能只是没有收到回执。先查看 QQ 实际结果，不要整批重发。

## 加新插件要重新构建吗？

通常不需要。照插件自己的说明安装即可，示例已包含插件清单所需的后台发送权限。清单外插件的后台发送见[自动行动权限](configuration.md#哪些插件可以自动行动)。通过配套连接器发布空间动态会检查生活状态。插件自行联网或调用外部工具时，按插件自己的设置管理。
