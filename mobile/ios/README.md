# ContextDock iPhone 伴侣 · 0.7.0

原生 SwiftUI 客户端，支持 iOS 17 及以上。通过 URLSession 连接自己电脑的个人助理，使用蜂窝网络时也要保持两端 Tailscale 在线。电脑负责存储数据和运行模型。当前提供源码和模拟器构建流程，未签名，未上架 App Store。

## 使用

1. 在电脑安装 ContextDock，连接 Tailscale 并启用私网 HTTPS。先运行 `contextdock --lang zh personal --remote`，就能管理待办和记忆。需要对话时，先安装并登录对应的执行器，再按需启动，例如 `contextdock --lang zh personal --remote --worker codex --worker claude`。保持电脑唤醒并让命令持续运行。
2. iPhone 加入同一私网。核对并输入自己电脑屏幕上的网址和一组 10 位一次性配对码。仅接受 `https://机器名.私网名.ts.net` 及其显式端口，如 `https://mac.team.ts.net:8443`。保留电脑显示的端口。客户端拒绝跳转，使用系统证书验证。不要从他人消息中复制配对地址。
3. “今天”中可添加带日期或不带日期的待办，轻点条目切换完成状态。“记忆”中添加或删除偏好。删除记忆不会删除历史对话中的副本。
4. “对话”中选择新会话或已有会话，每轮均可更换执行器。按需勾选记忆，点击“预览发送内容”核对模型、上下文和正文。只有点击“确认并发送”才会派发任务。历史答复可经系统分享。模型调用可能计费，向外部模型发送前请核对隐私信息。
5. 前台每 5 秒检查变化，也可以下拉刷新或点右上角刷新。配对凭证为内存中的 Secure Cookie，App 进程终止后需要使用新码。点“断开”会请求撤销本次会话。离线时如需立即撤销，请在电脑上停止服务。

## 锁屏通知

原生 App 未接入 APNs。要接收任务完成和到期提醒，在 iPhone 上使用 Safari 打开同一网址，点分享并添加到主屏幕。从主屏幕启动网页，用**另一组配对码**登录，开启通知并允许系统权限。该网页和原生 App 各占一个设备名额。远程默认提供三组码。电脑和网络需保持在线，会话到期后要重新配对。

## 在 Mac 构建

安装 Xcode 16 或更新版本并下载 iOS 模拟器。从仓库根目录执行以下命令。

```sh
brew install xcodegen
cd mobile/ios
xcodegen generate
open ContextDock.xcodeproj
```

在 Xcode 中选择 ContextDock 和 iPhone 模拟器，点击 Run。要安装到自己的 iPhone，请在 Signing & Capabilities 中设置自己的开发团队和唯一的 Bundle Identifier，并按 Xcode 提示完成开发签名。不要向仓库提交证书和账号配置。工作流 `iPhone companion` 在 macOS 上构建未签名的 `ContextDock-iOS-Simulator`，仅供模拟器使用。

## 本地协议测试

使用 Swift 6.1 工具链及 Python 3.11+。在仓库根目录激活虚拟环境后执行以下命令。

```sh
python -m pip install .
PYTHON="$(command -v python)" sh mobile/ios/check.sh
```

此检查会解析 SwiftUI 源码、类型检查网络层，并让 Swift 客户端通过测试专用管道访问临时的 Python 回环 HTTP 服务。两个模拟执行器验证选中记忆、预览前无派发、重试去重和跨执行器续聊。测试还覆盖地址与 Cookie 校验、配对、条件刷新、待办、记忆及退出。测试无需真实账号、模型或私网。Linux 上无法验证 SwiftUI 编译、实机 TLS、蜂窝漫游或系统通知，这些需要另行验证。
