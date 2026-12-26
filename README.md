# MaiTogether

MaiTogether 是一套 MaiBot 插件搭配与配置方案，包含配套的主程序和 QQ 连接器补丁。插件负责日常生活、身份和静音。主程序和连接器在发送前检查状态，让麦麦在休息时也能暂停戳人、贴表情等互动。

## 能做什么

- **日常生活**：MaiWeave 提供日程、活动、睡眠和主动交流，让生活经历接上日常聊天。
- **身份与权限**：MaiIdentity 配置固定身份和管理员。亲昵称呼不等于管理权限。
- **保持安静**：MaiHush 管理群静音，配合发送检查约束消息、戳一戳和表情回应。
- **工作任务**：[MaiWork](docs/plugins/maiwork.md) 在后台处理任务，支持多 Agent、Skill 和文件交付，每个服务群可以指定自己的审批人。
- [财务总结与余额查询](docs/plugins/finance.md) 支持用量问答、每日财报和余额查询，可分别设置私聊和群聊名单。
- **扩展能力**：按需搭配社区插件。通过标准发送或配套 QQ 连接器执行的动作，可以共用睡眠和静音检查。

生活和主动交流的设置见 [MaiWeave 配置](docs/plugins/maiweave.md)，搜索、回复优化等插件见[插件清单](docs/plugins.md)。

## 快速开始

适用于已有的 **MaiBot 1.4.11 官方 Git 源码**。全新安装请先启动一次 MaiBot，完成 Bot 初始化。安装 MaiTogether 前，停止使用这份源码的实例，备份源码、插件、配置和数据。安装工具需要 Git 和 Python 3.11 或更高版本。

在 MaiBot 的上一级目录获取本项目：

```bash
git clone https://github.com/DavidBlackCN/MaiTogether.git
cd MaiTogether
```

**Windows PowerShell**

```powershell
python tools/prepare.py --host "../MaiBot" --apply
```

**Linux**

```bash
python3 tools/prepare.py --host ../MaiBot --apply
```

将 `../MaiBot` 换成源码路径。安装器从宿主登记表查找 Bot：只有一个时自动选中，有多个时按提示选择。新建 Bot 的插件通常装在 `bots/<bot_id>/plugins/`，旧 Bot 使用原来登记的目录。

如果启动命令 `maibot run --directory` 指向另一个工作区，在安装命令末尾加上 `--workspace "那个工作区的路径"`。已经知道具体 Bot 的目录，也可以直接用 `--instance "Bot 的目录"`。

首次安装时填写机器人 QQ。默认给这个账号所在的所有 QQ 群启用睡眠和静音检查，新加入的群也会生效。询问排除哪些群时，直接回车即可；有例外时才填群号。安装后按[实例设置](docs/setup.md)启用核心插件，再启动麦麦。

## 使用前了解

- 回复模型返回明确的过滤标记或已知的上游报错时，麦麦会在智能分段前停止这次回复。遇到漏回时，可按[异常回复日志](docs/troubleshooting.md#回复模型把安全警告发到了群里)核对原因。
- 日常生活、聊天与唤醒由 MaiWeave 和 MaiBot 处理；MaiTogether 在发送前检查生活状态、群静音和权限。
- 睡眠时仍可能接收消息、调用模型和形成记忆，不保证模型消耗为零。
- 生活和静音检查作用于配置中指定的会话。必要插件不可用或状态不明确时，会停止相关发送。
- 保护范围是标准消息发送和配套 QQ 连接器，包括 MaiWeave 经该连接器进行的空间发布。插件自行联网和其他外部工具需按各自说明管理。
- 超时可能只是没有收到回执，重发前先确认实际结果。

## 文档

- [安装与设置](docs/setup.md)：从现有 MaiBot 开始使用。
- [插件清单](docs/plugins.md)：选择插件，查看各自的配置说明。
- [更多配置](docs/configuration.md)：私聊、多账号和自动行动权限。
- [常见问题](docs/troubleshooting.md)：不回应、版本不符和部分发送的排查。
- [源码维护](docs/maintenance.md)：供维护者构建、升级和测试。
- [来源与许可证](SOURCES.md)。

本项目并非 MaiBot 官方发行版。主程序和连接器的配套版本记录在 [baseline.json](baseline.json)。

## 鸣谢

- [Mai-with-u/MaiBot](https://github.com/Mai-with-u/MaiBot)
- [ilworkcn/MaiWeave](https://github.com/ilworkcn/MaiWeave)
