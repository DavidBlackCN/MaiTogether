# 更多配置

[首次安装](../README.md#快速开始)时只需填写机器人 QQ，默认检查该账号的所有群。

所有字段都在 Bot 实例的 `config/behavior_control.json` 中，修改后重启对应 Bot。

## 管理哪些会话

`targets` 按机器人账号设置群聊、私聊和 QQ 空间的发送规则。

| 字段 | 填法 |
| --- | --- |
| `platform` | QQ 使用 `"qq"` |
| `account_id` | 机器人 QQ 号，字符串 |
| `scope` | 未设置连接器 scope 时用 `null`；设置过则与连接器一致 |
| `chat_type` | 群聊 `"group"`，私聊 `"private"`，自己的空间 `"space"` |
| `target_id` | QQ 群填 `"*"` 表示所有群，也可填写单个群号。私聊填对方 QQ 号，空间填机器人自己的 QQ 号 |
| `excluded_groups` | 仅用于 `"*"` 群规则。例如 `["987654321"]` 让该群跳过统一的生活和静音检查，`[]` 表示所有群都检查 |
| `providers` | 群聊用 `["life", "hush"]`；私聊、空间用 `["life"]` |

`life` 检查 MaiWeave 生活状态，`hush` 检查群静音。排除群仍受后台发送、跨群操作和管理员权限限制。MaiWeave 和 MaiHush 自身的作息、静音设置独立生效。

已有配置按原范围生效。要从逐群配置改为默认全部群，将该账号的一条 `group` 规则的 `target_id` 改为 `"*"`，再填写排除群号。同一账号和 scope 下，单独写了群号的规则优先；如要让该群遵循排除名单，移除其单独规则。

首次安装会为机器人自己的 QQ 空间生成一个目标。手工设置时，空间的账号和目标都填机器人 QQ。缺少空间目标时会拒绝发布。空间只检查生活状态。

同群有多个机器人时，每个账号分别设置；不要把一个 Bot 的配置文件复制给所有实例。Hush 中的 `bot_account_id`、`route_scope` 也应对应。

## 哪些插件可以自动行动

`autonomous_plugins` 是允许在这个会话后台发送的插件 ID。ID 在插件的 `_manifest.json` 中，与目录名无关。

- 示例已包含[插件清单](plugins.md)中需要后台发送的插件。按清单安装时无需逐个添加。
- 只改提示词、查询资料或处理现有消息的插件，不需要后台发送权限。
- 安装清单外的插件时，只有其后台发送功能需要添加实际发送者的插件 ID。

加入名单不会打开插件自己的主动功能，也不会免除睡眠和静音检查。

`cross_target_plugins` 允许插件从一个会话向另一个受管理目标发起动作。群聊示例为 `[]`；空间示例只允许 MaiWeave 从聊天入口触发自己的空间发布。只在确实需要跨群功能时扩大名单。

手动查询财报或余额无需增加群后台权限。启用[每日群推送](plugins/finance.md)时，在目标群按需添加 `davidblackcn.maibot-expenses-summary-plugin` 或 `davidblackcn.maibot-api-balance-plugin`。

## 管理权限

`management_commands` 默认 `[]`，不允许通过这套控制执行 QQ 踢人、禁言等管理动作。MaiIdentity 的管理员名单用于已接入的插件管理命令，不会自动获得任意 QQ 管理能力。

开发者接入群管理命令时，还需明确插件 ID、命令组件和允许的动作，并核对消息发送者与目标会话。不要把普通自动任务当成管理员调用。

## 生活状态和配置位置

生活后端默认是 MaiWeave，无需填写 API 名称或协议版本。`life_provider.max_age_seconds` 限制查询结果的最长有效时间，默认 180 秒，每次发送检查仍会重新查询。详细规则见 [MaiWeave](plugins/maiweave.md)，接口开发见 [Life Provider](life-provider.md)。

`enabled` 控制这套发送检查是否启用。也可用 `MAIBOT_BEHAVIOR_CONFIG` 环境变量指定配置文件；多实例一般使用各自的默认路径，以免共享同一份配置。
