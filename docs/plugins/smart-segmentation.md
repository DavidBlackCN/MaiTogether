# 智能分段

用模型将较长回复拆成几条连续消息。[上游安装说明](https://github.com/HaoxiangXia/smart_segmentation_plugin)

## 推荐配置

必须先禁用 `config/bot_config.toml` 中宿主自带的 `response_splitter`，否则会和本插件重复切分。

```toml
[response_splitter]
enable = false
```

建议先选 `natural` 风格和响应较快的小模型，再按实际观感调整段数。

## 与其他插件搭配

- 与 [Cateye 后处理](cateye-post-processing.md)同时使用，由本插件负责分段，关闭 Cateye 自带分段。
- 示例配置已允许后台发送后续分段。从 MaiTogether 0.7.9 起，同一轮补发的正文也按普通聊天回复检查。上课或工作时，麦麦仍可把话说完。每一段发送前都会重新检查睡眠和群静音，中途停发时请勿整段重发。
