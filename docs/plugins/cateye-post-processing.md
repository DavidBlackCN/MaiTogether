# Cateye 消息后处理

提供引用、消息处理和表情包功能。MaiBot 1.4.11 使用上游主分支，本次配套使用 [2.6.3](https://github.com/cateyemizuki/cateye_better_post-processing/tree/f2373797a05cd60b621d95f33ed77aa3a4e989fe)。

## 推荐配置

与[智能分段](smart-segmentation.md)同时使用，消息拆分交给智能分段，Cateye 保留引用、文字处理和表情包等所需功能。Cateye 配置：

```toml
[response_splitter]
enable = "关闭"
yield_to_other_plugins = true
final_newline_action = "保持原样"

[empty_reply_fallback]
enabled = false

[cross_chat_recall]
enabled = false
```

智能分段认领本轮正文后，Cateye 不再接管该正文的分段和错字处理；引用、文字规则和表情包等独立功能仍可使用。宿主开关按该分支 README 设置。

## 主动发消息与隐私

- 示例配置已允许回复后表情包和跟风消息；这些发送仍受睡眠和静音限制。
- “跨聊私聊回忆”会把私聊信息用于群聊，建议保持关闭。空回复补发也建议关闭，避免把其他插件主动放弃的回复又发出来。
