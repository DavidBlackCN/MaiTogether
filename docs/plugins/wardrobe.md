# 麦麦衣橱

麦麦会按自己的人设挑选衣服、发型和配饰。当天再次查看，会看到同一套穿搭。把上游插件装入当前 Bot 的 `plugins/` 目录，在 WebUI 启用后即可使用。[上游项目](https://github.com/NethielChou/maibot-wardrobe)

| 想做什么 | 在聊天中发送 |
| --- | --- |
| 看今天穿了什么 | `/衣橱` |
| 翻看穿过的衣物 | `/衣橱 衣柜` |
| 让麦麦换一身 | `/衣橱 换 正式一点`（管理员） |

要用换装命令，在衣橱的 `notify.private_user_ids` 填入管理员 QQ 号。若只想让管理员在群里通过聊天建议换装，可将 `generation.ai_autonomy` 设为 `admin_only`。私聊中的换装建议仍可能被麦麦采纳。

想让穿搭参考 [MaiWeave](maiweave.md) 的活动，可开启 `linkage.follow_mai_weave`。衣橱只在启动时读取一次活动。如果这时麦织还没加载完，就读不到活动。即使读取成功，之后外出或入睡也不会自动更新。睡眠或群静音期间，MaiTogether 会拦下衣橱发往受管群的消息。

衣橱生成的是穿搭卡片。[麦麦绘图](maimai-drawpic.md) 目前需要你在绘图要求里写明当天的穿搭。若群里偶尔收到两份相同内容，可关闭 `display.use_forward`，让衣橱直接发普通消息。
