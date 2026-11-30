# Cateye 表情回应

让麦麦给 QQ 消息贴表情，也能接收表情回应通知。MaiBot 1.4.9 可使用[上游原版 0.4.1](https://github.com/cateyemizuki/cateye_set_msg_emoji_like_api_modify/tree/7857c0bace48c86155bb053a478ad7acff8dd6e9)。加载时可能提示插件声明的 Host 上限为 1.4.7，宿主会继续加载。

麦麦可以用“赞同”等词查找表情。查不到时默认会列出精选候选，只有选好数字 ID 才会贴到消息上。已经知道 ID 时可以直接贴。

在插件配置页设置精选表情、自动回应和冷却时间。睡眠、忙碌或群静音时仍可查表情，向受管群实际贴表情时会检查生活和静音状态。
