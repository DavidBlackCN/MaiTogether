# Cateye 表情回应

让麦麦给 QQ 消息贴表情，也能接收表情回应通知。[上游原版 0.4.1](https://github.com/cateyemizuki/cateye_set_msg_emoji_like_api_modify/tree/7857c0bace48c86155bb053a478ad7acff8dd6e9)

麦麦可以用“赞同”等词查找表情。查不到时默认会列出精选候选，只有选好数字 ID 才会贴到消息上。已经知道 ID 时可以直接贴。

在插件配置页设置精选表情、自动回应和冷却时间。睡眠、忙碌或群静音时仍可查表情，向受管群实际贴表情时会检查生活和静音状态。

从 MaiTogether 0.7.10 起，已启用的 `emoji_like` 直接出现在模型的工具列表。用 Cateye 时可保持 SnowLuma 的同类工具关闭。在当前会话调用工具贴表情按普通对话检查，自动回应仍按主动交流检查。

测试时可发“请给我这条消息贴一个赞”。日志里应看到 `emoji_like`，点赞用数字 `76`，省略目标时选最近一条非机器人消息。只看到 `tool_search` 或 `maiwork_handoff` 时还没有执行贴表情。最终以 QQ 原消息下出现的回应为准。
