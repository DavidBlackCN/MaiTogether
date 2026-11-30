# 搜索中枢

提供文字搜索、网页资料和以图搜图，耗时的搜索可转到后台。[上游安装说明](https://github.com/kamionichan/maibot-search-hub)

可以先用无需密钥的来源，再按需填写其他服务。以图搜图会将图片交给所选搜索服务。后台搜索结果发回群时会检查睡眠和静音，搜索请求本身可以继续执行。

## 0.6.1 启动时报 `httpx` 版本冲突

如果 WebUI 显示已安装 `httpx 0.29.0`，打开当前 Bot 的 `plugins/kamionichan_search_hub/_manifest.json`，把 `httpx` 的 `version_spec` 从 `">=0.28.1,<0.29"` 改为 `">=0.28.1,<=0.29.0"`。保留共享环境里的 `httpx`。重启这个 Bot 后，在聊天中发送 `/search status` 查看已启用的搜索来源。

更新插件可能覆盖这处修改。上游版本已包含 0.29.0 时可直接安装。
