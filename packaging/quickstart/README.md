# ContextDock 3.2.0 · 快速启动

电脑需要 **Python 3.11 或以上版本**，含 venv 和 pip。完整解压可信来源的启动包，保留启动文件、`launch.py`、`attention_demo.py` 和 `contextdock-3.2.0-py3-none-any.whl` 在同一个文件夹。

| 系统 | 启动方法 |
| --- | --- |
| Windows | 双击 `Start-Windows.cmd`。终端需要能运行 `py -3` 或 `python`。 |
| macOS | 双击 `Start-macOS.command`。若丢失可执行权限，在解压目录运行 `chmod +x Start-macOS.command`。 |
| Linux | 在解压目录执行 `chmod +x Start-Linux.sh`，然后运行 `./Start-Linux.sh`。 |

Windows 或 macOS 可能提示脚本未签名。请先核实来源。也可在解压目录执行 `python3 -I -X utf8 launch.py`，Windows 用 `py -3 -I -X utf8 launch.py`。请勿使用管理员权限。

1. 首次选 **1** 允许联网下载依赖。程序只从随包 wheel 安装 ContextDock，环境位于 `~/.contextdock/tools/3.2.0`，不会修改全局 Python。安装失败先检查网络、Python 版本和 venv。若提示目录冲突，先备份并移开上述版本目录，保留个人数据。
2. 选 **3 桌面窗口** 使用图形控制台（需 Python 带 Tk，Linux 可安装 python3-tk）。也可以选 **1 本机** 打开浏览器，若未自动打开，使用终端的一次性链接。选 **2 手机** 前，先在电脑和手机连接同一 Tailscale 私网，开启 MagicDNS 和 HTTPS 证书。扫码后输入一次性码，配对设备都可读写数据，请勿分享终端截图。
3. 初次体验选 **0 无模型**，试试“明天下午3点提醒我取快递”。选 **4 Ollama** 时输入已下载的本地模型名，需支持 :local 的 Ollama。Codex 和 Claude 选项要求电脑已安装并登录相应 CLI，确认发送后可能产生费用。保持终端开启，按 Ctrl+C 停止。需要提醒时在网页设置中开启通知并发送测试。

主菜单选 **4 离线交接演示** 查看两个脚本客户端如何交接、验证和回传结果。选 **5 手机只读** 时，先在另一个窗口启动 **1 本机**，保留该窗口。两台设备需加入同一 Tailscale 私网。手机可以看到近期提问和回复，接收任务完成通知，无法编辑或派发任务。需要一起启动两个服务时，选 **3 桌面窗口 → 手机只读**。

### 先体验一次持续关注

主菜单选 **8 持续关注体验**。假设你正准备拍一段手机通知演示，助理说浏览器录屏就够了，后来拍摄要求改成了 iPhone 真机实拍。打开「今天」的提醒，展开「判断依据」看原答复为什么过时。到「目标」勾选实拍步骤，再回「今天」，提醒就会消失。

演示使用虚构记录和预设回复，无需模型、账号或手机，也不会发送推送。请勿输入个人资料或连接真实账号。按 Ctrl+C 退出并清理临时空间。

### 连接模型

- 在 **1 本机** 的模型菜单选 **0**，打开网页点 **连接 Agent**。也可以在 **3 桌面窗口 → 选择模型 → 配置 API** 里设置多个助手后启动手机访问。地址、协议、模型 ID 和密钥均在电脑端填写。测试连接只查询模型列表。切勿把密钥粘贴到菜单或对话中。
- 已经配置环境变量时，模型菜单 **5 DeepSeek Harness** 使用电脑上的 `dsh`，**6 DeepSeek API** 直接调用接口。两者都使用 `DEEPSEEK_API_KEY`。
- **7 自定义 API** 使用 `CONTEXTDOCK_API_BASE_URL`、`CONTEXTDOCK_API_MODEL` 和 `CONTEXTDOCK_API_KEY`。`CONTEXTDOCK_API_PROTOCOL` 默认 `chat`，也支持 `responses` 和 `messages`。详见[配置指南](https://github.com/Yang-Jiashu/ContextDock/blob/main/docs/providers.zh-CN.md)。

## English

Install Python 3.11+ with venv and pip. Extract the complete trusted package. Keep the scripts and bundled wheel together. Open the Windows or macOS launcher above, or use the Linux commands in the table. Windows and macOS may warn about unsigned scripts. Verify the source before launching. You can also run `python3 -I -X utf8 launch.py` or `py -3 -I -X utf8 launch.py` on Windows.

Choose **4 Handoff demo** in the main menu to verify the handoff with two scripted clients. For **5 View on phone**, keep a separate **1 Local** session running and join the same Tailscale network. The phone can read recent requests and replies and receive completion alerts. Only the computer can edit or send tasks. **3 Desktop → View on phone** can start both services for you.

1. Choose **1** to install the local ContextDock wheel and download its dependencies into `~/.contextdock/tools/3.2.0`. No administrator rights needed. If setup fails, check Python, venv and connectivity. Back up and move the version directory if it conflicts.
2. Choose **3** for a desktop window (requires Tk, often python3-tk on Linux), or **1** for the local browser. Choose **2** for phones after connecting both devices to the same Tailscale network and enabling MagicDNS and HTTPS certificates. Only pair your own devices. They can read and edit the space.
3. Choose **0** for no AI, or select an installed, signed-in CLI. Calls may incur fees. Choose **4** to use an installed model on a running local Ollama with :local support. Keep the terminal open. Ctrl+C stops the service. Enable alerts and send a test in the web settings if you want reminders.

### Try a watch

Choose **8 Interactive watch demo** in the main menu. A scripted assistant approved a browser recording for a product demo. A later decision now requires footage from an actual iPhone. On the local Chinese-language page, open the alert under **今天** (Today) and expand **判断依据** (Evidence) to see why the earlier reply is out of date. Check off the filming step in **目标** (Goals) and return to Today. The alert disappears.

The bundled `attention_demo.py` uses fictional records and a scripted reply. You need no phone, model or account. The demo sends no push notifications. Keep personal details and real accounts out of the demo. Press Ctrl+C to stop and remove the temporary workspace.

### Connect a model

- In **1 Local** choose **0** and use **Connect an agent** on the computer. For phone access, open **3 Desktop → Choose models → Set API** to connect several assistants before starting. Enter the URL, protocol, model ID and key on the computer. Connection tests only query the provider’s model list. Keep keys out of menus and chats.
- With `DEEPSEEK_API_KEY` set, model option **5 DeepSeek Harness** uses an installed `dsh` CLI and **6 DeepSeek API** contacts the API directly.
- **7 Custom API** reads `CONTEXTDOCK_API_BASE_URL`, `CONTEXTDOCK_API_MODEL` and `CONTEXTDOCK_API_KEY`. Set `CONTEXTDOCK_API_PROTOCOL` to `chat` (default), `responses` or `messages`. See the [connection guide](https://github.com/Yang-Jiashu/ContextDock/blob/main/docs/providers.md).
