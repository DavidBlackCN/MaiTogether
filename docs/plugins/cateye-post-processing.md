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

## 表情包抽样和含义生成

从 MaiTogether 0.7.10 起，Host 会把随机抽取的表情包限制在每批约 24 MiB 内。图片较大时实际返回的候选数会减少。这个限制只影响表情包图片，与[给 QQ 消息贴表情](cateye-emoji.md)分开处理。

若日志连续出现 `max_tokens=256`、视觉模型返回空描述，可将插件 `[emoji_meaning]` 下的 `max_tokens` 调至 `1024`。这会提高单次生成的输出上限。先在表情包含义维护页对一条已放弃记录手动重新生成，确认有效后再处理其他记录。
