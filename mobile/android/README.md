# ContextDock for Android · 原生伴侣测试版

> 使用[持续关注 1.0](../../docs/attention.zh-CN.md)时，请将电脑和原生客户端都升级到 v3.3.0，选择「手机可操作」并重新配对。原生应用在前台同步关注，锁屏推送请在手机网页版开启。

**3.0 的[洞察](../../docs/stream-mind.zh-CN.md)使用手机网页版。** 在电脑本机的普通个人空间里，打开「洞察 → 设备与提醒」，核实所有可编辑配对设备都可信后再授权手机访问。手机端请使用 Chrome。当前原生伴侣没有洞察面板。

Android 8.0 及以上。界面为简体中文，使用 Android 平台控件和 HTTPS API。电脑保管工作空间、模型凭证和任务记录。手机可以使用移动数据，无需和电脑连接同一 Wi-Fi。

## 安装 v3.3.0

在 [GitHub Release](https://github.com/Yang-Jiashu/ContextDock/releases/tag/v3.3.0) 下载 `ContextDock-3.3.0-android-test.apk`，用同一发布页的 `SHA256SUMS` 核对文件。每次构建使用独立的临时测试签名。**若已安装其他测试包，请先在旧应用断开配对，卸载后再安装新版。** 电脑上的对话、待办和记忆会保留。安装后用新的配对码连接。

## 从手机连接

1. 在电脑和手机上登录同一个 Tailscale 私网。电脑需保持开机、联网、允许 Tailscale Serve，并已安装与手机端匹配的 ContextDock。要调用云端模型，先在电脑上登录对应的 CLI 或配置 API。
2. 在电脑上执行下面的命令。只保留已配置的执行器参数，也可不带执行器，仅管理待办和记忆。

   ```sh
   contextdock --lang zh personal --remote --worker codex --worker claude
   ```

3. 在手机上手动输入电脑显示的完整 HTTPS 地址和一组未使用的 **10 位配对码**。请保留前导零。只允许 `https://<电脑名>.<私网名>.ts.net[:端口]`，使用系统证书校验，拒绝明文、额外路径和重定向。域名格式无法证明设备归属，配对前逐字核对终端内容。
4. 在「今天」中添加安排、设定本地时间或勾选完成。在「记忆」保存或删除偏好。在「对话」选择在线执行器，可在下一轮切换执行器，也可选取本轮要附带的记忆。没有在线执行器时仍可查阅已有对话。
5. 点「预览」检查模型、上下文和实际发送内容。点「确认发送」后电脑才会派单。外部模型可能产生费用。已传入模型或写入记录的副本不会随记忆删除而撤回。请勿填写密钥。

若仅需查看近期对话和接收完成提醒，可使用 `contextdock personal --remote --read-only`。只读连接隐藏待办、预约、记忆、目标和所有写入入口。切换至可编辑会话后，删除记忆会移除全部版本。如其他设备刚更正内容，请刷新后重新确认。

可见页面约每 15 秒刷新一次，也可以手动刷新。设置里可查看当前地址、会话到期时间和断开设备。会话 Cookie 仅保留在内存中，进程被回收后需新码重新配对。断开时若电脑离线，服务器上的旧会话会持续到过期或重启服务。配对码用尽时重启电脑上的服务获取新码，原有连接会失效。

## 从今天继续上次的工作

“今天”优先展示最近一段需要检查的对话，否则展示最近更新的一段。点卡片查看最新一轮，展开“更早的对话”可查看此前的问答。点“新对话”可单独起草另一个任务。

“对话”按最后的处理情况分组。

- **需要检查**　没有收到答复。先核对电脑上的记录，避免重复执行已完成的操作。“用原问题重新起草”只填入正文，发送前还需核对助手、记忆和发送时间。
- **等待答复**　助手正在处理，或尚未接手。等待期间可另开新对话。
- **可以继续**　已有答复，可追问或切换助手接着做。

对话中的任务编号可以用来核对系统完成通知。应用会跟随 Android 的浅色或深色模式。

## 持续关注

在网页版「持续关注」里设定你在等什么、何时核对，按需关联目标步骤或记忆。到点后，「今天」只显示最早需要核对的一件事。点「查看依据」可核对预期和关联记录，再选「已处理」或「一小时后再核对」。已处理只结束这条关注，关联待办仍由你勾选。两种操作都不会调用模型。

创建、编辑和查看全部依据请使用网页版。只读配对、旧版电脑服务或没有待核对事项时，卡片自动隐藏。此卡片只在应用内显示，不添加 Android 锁屏通知。

## 在手机上切换不同的 Agent

在电脑上为同一段对话准备多个助手。安装并登录 Codex、Claude Code，安装 DeepSeek Harness（`dsh`），在启动服务的环境中设置 `DEEPSEEK_API_KEY`。按需保留已准备好的 `--worker` 参数。`dsh` 通过本机程序运行，`deepseek` 直接调用 DeepSeek API。

```sh
contextdock --lang zh personal --remote --worker codex --worker claude --worker dsh --worker deepseek
```

使用自己的 API 时，在电脑上把密钥放进环境变量（示例用 `WORK_API_KEY`），将下面的示例地址和模型换成实际值。`--key-env` 只填变量名。此例接入兼容 Chat Completions 的服务，另可按服务商文档选择 `responses` 或 `messages`。

```sh
contextdock provider set work --protocol chat --base-url https://gateway.example.com/v1 --model your-model --key-env WORK_API_KEY
contextdock --lang zh personal --remote --worker codex --worker api:work=review
```

例如先让 Codex 列出发版检查项，收到答复后在原对话切换到“review · 自定义 API”，追问“哪项最容易遗漏？”。预览会显示本轮发送的近期对话、所选记忆和目标助手。使用 API 时还要核对服务主机和模型，确认后调用可能计费。若助手离线或模型已变，请刷新后重新选择。密钥和服务配置都留在电脑上，手机只能选择在线助手。只读配对无法发消息。以上新执行器需要配套版本的电脑端和手机端。

### 试用离线适配程序

在电脑上按[适配程序指南](../../docs/stdio.zh-CN.md)准备一个可信的程序。启动个人助理时可同时带上内置执行器和自己的程序。例如在 macOS 或 Linux 上，从源码目录运行下面的命令即可试用离线摘录，无需模型账号。

```sh
contextdock personal --remote --adapter "摘录=$PWD/examples/stdio_agent.py"
```

在手机的“对话”里选择“摘录 · 外部程序 · stdio”，检查预览中的问题、勾选的记忆和近期对话后再确认。换到另一个在线执行器时，继续使用同一会话即可。外部程序使用电脑用户的权限，可能把收到的内容发送给第三方服务。手机只能选取电脑上已启动的执行器。

上一轮仍在处理时，请等待答复后再提问。如果预览时断网，当前输入框会保留草稿。更换执行器、勾选记忆或修改发送时间后，需要重新预览。会话失效、主动关闭输入框或退出应用后，草稿不会保留。

## 目标与搜索

在「目标」里输入名称和 1 至 12 行不同的步骤，每行会变成一项待办。点某一步的「请助理处理」，可编辑问题、挑选在线执行器、预览并派单。收到答复后在「查看记录」核对结果，勾选完成由你决定。归档目标后待办和提醒仍保留，关联的待发送预约无法执行。

顶部「搜索」会在电脑上的当前个人空间中查找目标、待办、记忆、问题和答复，最多显示最近 30 条匹配结果。搜索不会调用模型。

## 定时发送

在「预约」新建，或在一段对话中勾选「定时发送」。选择手机当地时间，点「预览」核对时区、内容、目标执行器和模型，再点「确认预约」。时间必须在未来 7 天内，且早于当前服务会话到期时间。预览有效期为 5 分钟，可点「返回修改」修订并重新预览。

- 在「预约」中查看状态，可取消尚未发送的预约。已派单的请求无法撤回。到点时若上下文或执行器已变化，或电脑迟到超过 1 分钟，预约将暂停，需要你重新起草并预览。
- 由电脑负责到时派单，请保持电脑、服务和执行器在线。**关闭手机应用不会取消预约**。预约只属于原配对会话。手机进程被回收后重新配对，将无法在新会话中管理旧预约。如需撤销，请在原会话中取消，在线断开设备，或停止电脑上的服务。停止服务会使所有配对和预约失效。

## 系统分享与日历

- 在其他应用分享纯文本给 ContextDock，可编辑为待办或新对话草稿。最多接收 2000 个字符，待办限 240 个字符。应用不会自动打开链接、上传附件或调用模型。
- 在待办或对话答复点「分享」，先编辑、移除隐私信息，再选择接收应用。对于设有提醒的待办，点「加到日历」可把标题和时间交给日历应用，默认时长为 30 分钟。请在日历里检查并保存，之后两处独立维护。
- 在「今天」点「导入 .ics」，通过系统文件选择器打开一个 UTF-8 日历文件。手机只读取所选文件，核对标题和时间后点「保存」才会在电脑创建待办。支持最多 64 KiB、仅有一项定时活动的简单文件，含 UTC、手机当地时间或系统可识别的 TZID。全天、重复、已取消、内嵌自定义时区和夏令时歧义日期不支持。不会请求全盘或日历读写权限。

## 锁屏和完成提醒

在「设置」选择「开启系统提醒」。Android 13 及以上需允许通知。状态栏会出现一条持续通知，点「停止提醒」可关闭。开启后每 30 秒通过私网检查一次，数据无变化时复用内存中的结果。通知仅展示完成编号、待办到期或预约暂停提示，正文留在应用内。

- 首次同步建立基线。随后提醒新完成的个人对话、暂停的预约和刚到期的未完成待办，超过 5 分钟的待办不补发。点通知打开应用，再到相应标签查看。
- 前台同步服务会消耗流量和电量。断网、省电限制、移除最近任务、强制停止、会话到期等可能延迟或丢失通知。Android 15 及以上对后台运行的数据同步前台服务有时间限制，通常每 24 小时累计 6 小时。
- 需要扫码、项目看板或浏览器 Web Push 时，使用[网页版](../../README.zh-CN.md)，并给浏览器分配独立配对码。

## 用固定密钥签发 Android 安装包

测试版的应用 ID 为 `io.github.yangjiashu.contextdock`，每次使用新证书。正式版使用 `io.github.yangjiashu.contextdock.release`，与已发布的测试版可以并存。首次切换需重新配对，请在旧版关闭提醒并断开配对，以免收到两份提醒。后续直接分发的正式 APK 只有沿用相同应用 ID、相同签名密钥并递增 `versionCode` 才能正常覆盖升级。若通过 Google Play 分发，请另行核对 Play 应用签名证书和上传证书。

在自己控制的安全电脑上操作。**已有正式签名密钥请直接沿用，跳过生成步骤。** 首次建立签名身份时，从下面的 Linux 命令启动交互式 `keytool`。按提示输入密码和发布者资料。请把密钥库和密码分开做受保护的离线备份，勿将私钥、密码或其 Base64 编码写进仓库、聊天或日志。

```sh
(
  set -eu
  umask 077
  store="$HOME/.local/share/contextdock-signing/android-release.p12"
  mkdir -p "$(dirname "$store")"
  test ! -e "$store"
  keytool -genkeypair -storetype PKCS12 -keystore "$store" \
    -alias contextdock-release -keyalg RSA -keysize 3072 -validity 10000
)
```

以下命令从项目根目录在 Bash 中运行。已有密钥库请替换路径和别名。首次用 `keytool -list` 核对发布者并保存签名证书的 SHA-256 指纹。之后请使用已保存的指纹，避免误换证书。该指纹与下载文件的 SHA-256 不同。

```bash
(
  set +x
  set -eu
  export CD_ANDROID_KEYSTORE_PATH="$HOME/.local/share/contextdock-signing/android-release.p12"
  export CD_ANDROID_KEY_ALIAS=contextdock-release
  keytool -list -v -keystore "$CD_ANDROID_KEYSTORE_PATH" -alias "$CD_ANDROID_KEY_ALIAS"
  read -rp '预期的签名证书 SHA-256 指纹（可含冒号） ' CD_ANDROID_CERT_SHA256
  read -rsp '密钥库密码 ' CD_ANDROID_STORE_PASSWORD
  printf '\n'
  read -rsp '私钥密码（相同时直接回车） ' CD_ANDROID_KEY_PASSWORD
  printf '\n'
  export CD_ANDROID_CERT_SHA256 CD_ANDROID_STORE_PASSWORD CD_ANDROID_KEY_PASSWORD
  bash mobile/android/build.sh --release
)
```

生成 `mobile/android/build/ContextDock-3.3.0-android-release.apk`。交付前可用 Android SDK 的 `apksigner verify --verbose --print-certs` 检查 APK 的唯一签名者，并再次比对证书指纹。只使用当前构建成功后的文件。

受信任的自动构建可以使用密钥库的单行 Base64 值 `CD_ANDROID_KEYSTORE_B64` 替代本地绝对路径 `CD_ANDROID_KEYSTORE_PATH`，两者只提供一项。其余变量相同。`--release` 不会生成密钥。缺少发布者配置、密码或指纹不匹配、签名验证失败时，构建会中止。只有在未传入发布凭据时才能构建默认测试版。

## Build and verify

The app uses Java and Android platform APIs. There is no WebView, analytics library, or bundled model SDK. The [Android workflow](../../.github/workflows/android.yml) produces a preview artifact only. For a local Linux build, use JDK 17 or 21, Bash, OpenSSL, zip, coreutils and an installed Android SDK with platform 35 and Build Tools 35.0.0. Set `ANDROID_HOME` to the SDK root. Individual paths can be set with `ANDROID_JAR` and `ANDROID_BUILD_TOOLS`.

```sh
cd mobile/android
bash build.sh
sha256sum build/ContextDock-3.3.0-android-test.apk
```

In preview mode the script generates a temporary test key, signs the APK, verifies the signature and ZIP alignment, and checks the signed package ID, version code and version name. It deletes the key on exit. Every build has a different signature and hash. **Uninstall the previous preview before installing another build.** This is a sideloaded test package. Run `bash build.sh --release` with a persistent, privately backed-up publisher key to build the separate `io.github.yangjiashu.contextdock.release` app. Use the same signing identity and a higher version code for updates. Provide an absolute `CD_ANDROID_KEYSTORE_PATH` or a single line of `CD_ANDROID_KEYSTORE_B64`, plus `CD_ANDROID_KEY_ALIAS`, `CD_ANDROID_STORE_PASSWORD` and the independently recorded SHA-256 certificate fingerprint `CD_ANDROID_CERT_SHA256`. Set `CD_ANDROID_KEY_PASSWORD` only when different from the store password.

From the repo root, `python mobile/android/tests/signing.py` exercises both keystore inputs with a disposable test key in a temporary project. It checks signer continuity, rejection of bad credentials and the separation of preview and release package identities. It does not install, upload or retain an APK.

## Run the local protocol tests

From the repository root, use an isolated Python 3.11+ environment, JDK 17+ and OpenSSL. The test-only JSON library substitutes for Android's built-in JSON API on the JVM.

```sh
python -m pip install .
export JSON_JAR="$(mktemp -d)/json.jar"
curl -fsSL https://repo.maven.apache.org/maven2/org/json/json/20250517/json-20250517.jar -o "$JSON_JAR"
echo "3ea61b2a06e31edf1c91134fe9106b0ebb16628be169f3db75bc7a2b06b45796  $JSON_JAR" | sha256sum --check
python mobile/android/tests/check.py
```

The fixture runs the desktop server on loopback with a temporary workspace, certificate and JVM-only hosts file. It checks address and cookie validation, redirect refusal, pairing, conditional reads, to-dos, memories, same-thread handoffs between simulated workers (Codex, stdio, DeepSeek Harness, DeepSeek API, a custom API and Codex and Claude Code gateways), changed or missing model bindings, stale preview rejection, preview confirmation, scheduled dispatch, cancellation, goal-linked tasks, search, reminder deduplication, calendar parsing, daylight saving transitions and session revocation. Watch checks cover the oldest due item, linked evidence, read-only visibility, snoozing, resolution and stale revisions. No account or real model is used. Device rendering, system share and calendar pickers, cellular routing and notification delivery require separate on-device testing.
