# 神经闭环反馈

当回复模型发现规划与聊天事实不符时，暂停发送并交回规划模型重新判断。[上游项目](https://github.com/yufei-pan/maibot-corpus-callosum)

同时使用 Cateye 消息后处理时，关闭“空回复补发”，以免麦麦等待重新判断时又发出一条消息。[Cateye 消息后处理设置](cateye-post-processing.md)
