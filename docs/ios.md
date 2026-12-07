# 有词 iPhone 真机测试

iOS 工程使用 Capacitor 8 和 Swift Package Manager，复用 `apps/web` 的 React 界面。应用显示名称为「有词」，Bundle ID 为 `com.ownwords.youci`。客户端默认连接现有的 HTTPS 服务。账号、学习记录、录音、AI 配置和转写都由服务端管理。

## 构建和安装

1. 在 Mac 安装支持目标 iOS 的 Xcode，最低为 Xcode 26。macOS 15.7.4 可以运行 Xcode 26.3。首次打开 Xcode 时完成组件安装。
2. 从项目根目录运行 `npm ci` 和 `npm run ios:sync`。如要联调另一台已配置 HTTPS 的服务器，使用 `VITE_OWNWORDS_API_URL=https://your-server.example npm run ios:sync`。
3. 运行 `npm run ios:open`。在 Xcode 的 App target → Signing & Capabilities 中启用自动签名，选择自己的 Team。免费 Apple 账号可以选择 Personal Team，设备测试签名通常 7 天到期。
4. 连接并解锁 iPhone，按提示信任这台 Mac。手机在「设置 → 隐私与安全性 → 开发者模式」开启开发者模式，重启后在手机上确认。
5. 在 Xcode 选择 iPhone 并点击 Run。安装后，手机通过 Wi‑Fi 或蜂窝网络连接服务器。

Xcode 下载和版本匹配以 [Apple 兼容列表](https://developer.apple.com/xcode/system-requirements) 和 [Apple 下载页](https://developer.apple.com/download/all/) 为准。免费签名及有效期见 [Apple 个人设备测试说明](https://developer.apple.com/help/account/basics/about-your-developer-account)。

## 服务端联调

在已启用账号登录的 HTTPS 服务上配置 `IOS_APP_ENABLED=true`。iOS App 沿用现有账号和邀请码，使用单独签发的 App 会话。会话保存在系统钥匙串，按服务器隔离，退出登录和密码变更会撤销会话。网页继续使用自己的 Cookie 登录。

真机首次使用时，依次验证登录、读取已有材料、单句录音、实时字幕、正式转写、反馈及回放。退出后重新登录一次，再检查 App 退到后台返回时能读取已上传的录音。录音许可按手机系统提示授权，AI 和转写凭据由服务器配置。

App 页面随安装包更新。前端代码变化后重新运行 `npm run ios:sync`，再由 Xcode 安装；服务端继续走现有发布流程。
