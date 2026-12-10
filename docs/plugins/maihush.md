# MaiHush

让麦麦在指定群安静一段时间，再恢复发言。[上游安装说明](https://github.com/DavidBlackCN/maibot-maihush-plugin)

管理员来源使用 `identity`，在 [MaiIdentity](maiidentity.md) 填管理员账号。Hush 默认管理所有 QQ 群。只想管理部分群时，把 `scope.mode` 设为 `allowlist`，在 `scope.group_ids` 填群号。`excluded_groups` 中的群始终排除。

管理员发送 `/maihush mute 20m` 开始静音，`/maihush unmute` 提前结束。任何人都可以用 `/maihush status` 查看状态。在 WebUI 本地聊天室的普通模式里也可以试用这些命令，静音只对本地会话生效。

自然劝静默认开启，使用 MaiBot 的工具模型（`social.task_name = "utils"`）。对麦麦说“麦麦，先安静一会”，她接受后可以按自己的口吻回一句。`reply.mute_text` 只用于管理员命令首次静音的确认，关闭 `reply.enabled` 可同时关掉这两种回应。

如果希望麦麦在群里连续说得太多时自行少说一分钟，可开启 `autonomous_enabled`。这项功能默认关闭。戳一戳、贴表情等动作的静音范围见 [MaiTogether 管理范围](../configuration.md)。
