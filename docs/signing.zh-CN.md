# 验证桌面版下载文件

[English](signing.md) · [本地构建和校验](../packaging/README.md)

先解压发布包。GitHub 构建证明覆盖的是**压缩包里的可执行文件**。SHA-256 可检查文件内容是否发生变化，构建证明可核实对应的仓库、工作流和源码提交。Windows 和 macOS 的发布者签名则供操作系统确认开发者身份。

## 打开前如何验证

使用已登录的新版 [GitHub CLI](https://cli.github.com/) 和可信发布标签对应的完整提交 SHA。以下 Linux 示例在已获取标签的本地仓库中执行。请替换成实际下载的版本和解压后的可执行文件路径。

```sh
commit=$(git rev-parse 'v3.0.0^{commit}') &&
gh attestation verify ./contextdock-linux-x86_64 \
  --repo Yang-Jiashu/ContextDock \
  --signer-workflow Yang-Jiashu/ContextDock/.github/workflows/ci.yml \
  --source-digest "$commit" --deny-self-hosted-runners
```

只有验证成功才能确认构建来源。如果失败，请对照 [CI 记录](https://github.com/Yang-Jiashu/ContextDock/actions/workflows/ci.yml) 检查文件和版本。GitHub 无法签发证明时，工作流会显示警告和 **No verified provenance**。此时可考虑[从可信源码构建](../packaging/README.md)。

**Windows** 在 PowerShell 中检查状态、发布者和时间戳。

```powershell
Get-AuthenticodeSignature .\contextdock-windows-x86_64.exe |
    Format-List Status,SignerCertificate,TimeStamperCertificate
```

**macOS** 按机型选择 `arm64` 或 `x86_64`。

```sh
codesign --verify --strict --verbose=2 ./contextdock-macos-arm64
codesign --display --verbose=4 ./contextdock-macos-arm64
spctl --assess --type execute --verbose=4 ./contextdock-macos-arm64
```

Windows 需核对发布者及有效时间戳。macOS 需核对 Developer ID Application 身份及 Gatekeeper 评估结果。临时签名无法证明发布者身份。Apple 无法把公证票据直接附在单文件命令行程序上，Gatekeeper 检查时可能需要联网。请保持系统安全检查开启。

## 维护者配置

添加凭据前，先保护 `main` 分支、发布标签和工作流变更，并使用 GitHub 托管的一次性运行器。[CI 工作流](../.github/workflows/ci.yml) 只在 `Yang-Jiashu/ContextDock` 的 `main` 或数字版本标签 `vX.Y.Z` 上响应推送或手动运行并启用发布者签名。标签指向的提交必须位于 `main` 历史中。PR 和派生仓库不会通过这些步骤收到签名凭据。

按平台在 **Settings → Secrets and variables → Actions** 配置密钥。文件在本地转成单行 Base64。Base64 本身不保密，切勿把文件或值提交到 Git、工单或聊天中。

| Actions 密钥 | 内容 |
| --- | --- |
| `CD_WINDOWS_PFX_B64` | 受信任且包含私钥的代码签名 PFX 文件的 Base64，仅在证书机构允许此存储方式时使用 |
| `CD_WINDOWS_PFX_PASSWORD` | PFX 密码 |
| `CD_MAC_P12_B64` | Developer ID Application 证书及私钥导出的 PKCS#12 文件的 Base64 |
| `CD_MAC_P12_PASSWORD` | PKCS#12 密码 |
| `CD_APPLE_API_KEY_B64` | 获得公证权限的 App Store Connect 团队 API 私钥文件（.p8）的 Base64 |
| `CD_APPLE_KEY_ID` | Apple API 密钥 ID |
| `CD_APPLE_ISSUER_ID` | App Store Connect 签发者 UUID |

硬件保护的 Windows 私钥需另行接入签名服务，此时请将 Windows 密钥留空。某个平台完全未配置凭据时，CI 会警告并生成没有发布者签名的构建。凭据不全、证书无效、签名失败或公证未通过都会中止该平台构建。

Windows 使用 SignTool、SHA-256 和 RFC 3161 时间戳，并验证签名证书及时间戳。macOS 使用临时钥匙串和 PyInstaller 强化运行时签名，覆盖启动器及内嵌库。验证签名后，CI 将临时 ZIP 提交给 Apple 公证，等待通过后再检查 Gatekeeper。

签名后重新计算摘要并执行原生程序冒烟测试，独立任务再次核验四个文件的摘要，再申请 GitHub 构建证明。已签发的证明验证失败会阻止 CI 通过。发布前逐项核对各平台的签名日志和构建证明摘要，仅声明实际通过的项目。

## 要求新构建必须签名

配置好 Windows 和 macOS 两套凭据后，将 GitHub Actions 仓库变量 `CD_REQUIRE_PUBLISHER_SIGNATURE` 设为 `true`。开启后，受信任构建只要缺少对应平台的发布者凭据就会失败。此设置不会更改已经发布的下载文件。

- [安卓](../mobile/android/README.md)支持长期密钥库和证书指纹校验。使用 Base64 密钥库方案设置文档中的 `CD_ANDROID_*` Actions Secrets，在 main 手动运行 **Android companion preview** 并勾选 **publisher**，下载单独的正式签名构建产物。默认预览包仍使用一次性密钥。
- [iPhone](../mobile/ios/README.md) 支持在受信任的 Mac 上用 Apple Distribution 身份和已登记设备的描述文件生成私有 Ad Hoc 包。描述文件包含设备标识，IPA 请勿公开上传。CI 只检查未签名的构建。
- [蜂窝网络派发与锁屏推送](phone-field.zh-CN.md)需单独用真机验收。
