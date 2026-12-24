# SnowLuma QQ 连接器

负责麦麦在 QQ 上收发消息、戳一戳、贴表情和发空间动态。请用 [MaiTogether 安装命令](../../README.md#快速开始)安装带发送检查的版本。

已有连接器沿用原目录、地址、端口和账号。每个实例只保留一个 SnowLuma 连接器，并与主程序修改一起更新。从市场覆盖成原版会失去配套检查。[连接器上游](https://github.com/Mai-with-u/MaiBot-SnowLuma-Adapter)

MaiTogether 0.7.10 配套 [SnowLuma 1.3.5](https://github.com/Mai-with-u/MaiBot-SnowLuma-Adapter/releases/tag/v1.3.5)。固定客户端类型可继续沿用。`auto` 模式下连接器会查询对端支持的动作。即使查到新动作，未经分类也不能执行。群公告和表情回应列表可只读查询。

SnowLuma 群消息返回 `result=241` 时，连接器最多用 12 秒核对群历史和消息详情。只有唯一匹配且群号、账号和消息序号等一致时才确认送达。无法确认时记录为未知，请先核对群消息，避免重复发送。
