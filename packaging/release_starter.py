"""Build the offline Chinese guides and Starter ZIP from local release inputs."""

import argparse
import base64
import hashlib
import re
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
PREFIX = f"ContextDock-{VERSION}"
DOCS = ROOT / "docs"
CSS = """
:root {
  --ink:#0D141B; --yellow:#FFAD70; --muted:#60636B; --line:#E3E4E8; --mist:#F6F6F7;
  --gutter:max(14px, (100% - 900px) / 2);
}
*{box-sizing:border-box}
body {
  margin:0; color:var(--ink); background:var(--mist); overflow-wrap:anywhere;
  font:16px/1.8 system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
}
::selection{background:var(--yellow);color:var(--ink)}
header {
  display:flex; align-items:center; gap:12px; padding:16px var(--gutter);
  background:var(--ink); color:#fff;
}
header img{width:36px;height:36px;border-radius:10px}
header .wordmark{width:9em;height:auto;border-radius:0}
header span {
  margin-left:auto; padding:4px 10px; border-radius:8px; background:var(--yellow);
  color:var(--ink); font:700 13px/1.4 ui-monospace,Consolas,monospace;
}
main{padding:clamp(16px,3vw,32px) var(--gutter) 0}
section {
  padding:clamp(18px,4vw,36px); margin-bottom:20px; background:white;
  border:1px solid var(--line); border-radius:18px;
}
section>:first-child{margin-top:0}
section>:last-child{margin-bottom:0}
h1,h2,h3{line-height:1.35;letter-spacing:-.025em;text-wrap:balance}
h1{font-size:clamp(26px,4.6vw,40px);margin:0 0 16px}
h1::before {
  content:""; display:block; width:44px; height:5px; background:var(--yellow);
  border-radius:5px; margin-bottom:16px;
}
h2{display:flex;align-items:center;gap:12px;font-size:clamp(20px,3vw,25px);margin:0 0 18px}
h2::before{content:"";flex:none;width:5px;height:1em;background:var(--yellow);border-radius:4px}
h3{font-size:18px;margin:26px 0 10px}
p{margin:12px 0}
ul,ol{padding-left:1.5em;margin:14px 0}
li{margin:10px 0;padding-left:.2em}
li::marker{font-weight:700}
a{color:inherit;text-decoration:underline 2px var(--yellow);text-underline-offset:4px}
a:hover,a:focus-visible{background:var(--yellow);color:var(--ink)}
code{font: .93em/1.6 ui-monospace,Consolas,monospace;overflow-wrap:anywhere}
:not(pre)>code{background:var(--mist);border-radius:5px;padding:2px 4px}
pre {
  margin:16px 0; padding:14px 18px; border-radius:10px; background:var(--ink);
  color:white; white-space:pre-wrap; line-height:1.6;
}
pre code{user-select:all}
table {
  width:100%; table-layout:fixed; margin:18px 0; font-size:15px;
  border:1px solid var(--line); border-spacing:0; border-radius:12px; overflow:hidden;
}
th,td{padding:12px 14px;text-align:left;vertical-align:top}
th{background:var(--mist)}
td{border-top:1px solid var(--line)}
td:first-child,th:first-child{width:29%}
main img {
  display:block; max-width:100%; height:auto; margin:auto;
  border:1px solid var(--line); border-radius:12px;
}
.shots{display:flex;align-items:flex-start;gap:14px;margin:24px 0 10px}
.shots img{margin:0;width:calc((100% - 28px) / 3);min-width:0}
.shots+p,footer{font-size:14px;color:var(--muted)}
footer{padding:0 var(--gutter) 40px;text-align:center}
@media(max-width:600px){
  header{gap:10px;padding-block:12px}
  header img{width:32px;height:32px}
  section{margin-bottom:14px;border-radius:14px}
  h2{gap:9px}
  .shots{gap:10px;overflow-x:auto;scroll-snap-type:x mandatory}
  .shots img{flex:none;width:75%;scroll-snap-align:start}
  th,td{padding:9px 7px;font-size:14px}
  pre{padding:12px}
}
"""
NOTES = f"""ContextDock {VERSION}  |  私人助理  |  仅非商业用途免费，含内部业务在内的商用须事先书面授权，详见 LICENSE

1　先把整个压缩包解压。在浏览器打开 Personal-Guide.zh-CN.html 查看图解。
　　想了解个人助理的设计、参考资料和项目接入，可读 Personal-Agent.zh-CN.html。
　　升级前先停止旧服务并备份个人空间。普通空间可选加密备份。加密空间请另存 .cdvault 文件，单独保管口令。

2　电脑安装 Python 3.11 或以上版本，含 pip 和 venv。无需管理员权限。
　　打开 Computer 文件夹，Windows 双击 Start-Windows.cmd，macOS 双击 Start-macOS.command，
　　Linux 或 Ubuntu 在此目录执行 ./Start-Linux.sh。脚本未签名，核对下载来源再运行。
　　首次选择 1，联网下载依赖。安装完成后选 3 桌面窗口（需 Tk），或选 1 本机浏览器。
　　主菜单选 8 可在临时空间体验持续关注。演示使用虚构记录和预设回复，按 Ctrl+C 退出。
　　若出现模型菜单，选 0。桌面窗口中可不勾选模型。先建一个“出行准备”目标。勾选步骤由你确认，进度保存在电脑。
　　需要 AI 时在本机网页点“连接 Agent”，或在桌面控制窗口点“选择模型”。
　　可以使用 Codex、Claude Code、DeepSeek Harness、本机 Ollama，也可直连 DeepSeek 或自定义 API。
　　需要手机访问时请先在电脑端配置模型和密钥。请勿在菜单或对话中输入密钥。
　　云端处理会发送预览中的信息，并可能产生费用。包内不含密钥、模型或订阅。

3　手机外出管理
　　让手机和电脑接入同一个 Tailscale 私网。启用 MagicDNS 和 HTTPS，允许电脑使用 Serve。
　　推荐选 3 桌面窗口，选择手机只读或手机可操作，点连接自检后启动。电脑保持唤醒，服务及私网保持运行。
　　iPhone 用 iOS 16.4 或以上版本，Safari 打开电脑给出的地址，先添加到主屏幕，
　　从主屏幕图标打开后再配对。安卓推荐用 Chrome。每台手机用单独的一次性码配对。
　　仅配对自己的设备。手机只读可看近期对话。手机可操作能读写整个空间。在网页设置中开启通知并发送测试。
　　出门前关闭手机 Wi-Fi，刷新页面，测试蜂窝数据和锁屏通知。默认会话 24 小时，
　　到期或停止服务后重新启动并配对。手机系统设置和网络可能影响提醒送达。
　　Android 目录含可选测试 APK，签名为临时密钥。与旧版签名不同时需要先卸载旧测试版，
　　本机会话将丢失。需要锁屏提醒时，推荐用网页版 Web Push。iPhone 通过主屏幕使用。
　　原生 iPhone 客户端见版本下载页。真机 IPA 需自行签名，模拟器 ZIP 仅供 Mac 上的模拟器使用。

4　独立程序
　　也可从版本下载页另取独立程序，无需安装 Python 或运行 Computer 目录中的启动脚本。
　　请按系统选择 Windows x64、macOS Apple 芯片、macOS Intel 或 Linux x64。
　　解压后核对校验值，直接启动程序打开桌面窗口。Linux 需图形桌面和 Tk 运行库。

5　其他文件
　　Source 内是源码，安装启动包无需解压源码。SHA256SUMS 用于检查文件完整性。
　　公开项目 https://github.com/Yang-Jiashu/ContextDock
　　版本下载 https://github.com/Yang-Jiashu/ContextDock/releases/tag/v{VERSION}

English
Extract the full folder. See Computer/README.md for Windows, macOS and Linux launchers.
Python 3.11+, pip, venv and an internet connection are required for first setup. Choose mode 1
for a local browser or 3 for the desktop window. Leave models off for local tasks.
Choose 8 for a watch demo with sample records and scripted replies. Press Ctrl+C to exit.
Choose Connect an agent in the local browser or Choose models on the desktop to add assistants.
Configure API keys on the computer before enabling phone access. Never enter keys in menus or chats.
Choose View on phone for progress and alerts. Full access lets paired devices read and edit the entire space.
Keep the computer awake and the service running for remote access. Use Tailscale and HTTPS.
On iPhone add the site to your Home Screen before pairing. On Android we recommend Chrome.
Pair only your devices, enable notifications and send a test over cellular before leaving home.
The optional APK has a temporary test signature. The full English manual is in the source ZIP.
"""

INSTALL = """
**快速启动包**。安装好 Python 3.11 或以上版本，确保可以使用 pip 和 venv。完整解压 Quickstart，或打开 Starter 的 Computer 目录。首次选 1 确认安装，会联网下载依赖到独立环境。无需管理员权限。启动脚本未签名，请先核对来源。

| 系统 | 启动文件 |
| --- | --- |
| Windows | 双击 `Start-Windows.cmd` |
| macOS | 双击 `Start-macOS.command` |
| Linux | 执行 `./Start-Linux.sh` |

首次试用，**模式选 1 本机，模型选 0 无模型**。在浏览器中输入“明天下午3点提醒我取快递”，检查时间并保存。若 macOS 或 Linux 丢失启动权限，可在解压目录运行 `python3 -I -X utf8 launch.py`。

主菜单选 **8 持续关注体验**，在「今天」查看原答复为什么过时，到「目标」勾选实拍步骤，再回「今天」看提醒是否消失。演示使用临时空间、虚构记录和预设回复。按 Ctrl+C 退出并清理临时空间。

如要出门用手机，先看下方的手机配对说明。推荐选 **3 桌面窗口 → 手机只读** 接收进度和完成通知，或选 **手机可操作** 派发任务。命令行启动包选 **2 手机** 会授予完整读写权限，请保持电脑唤醒和服务运行。

### 模型菜单

电脑选 **1 本机** 或 **2 手机可操作** 后会出现模型菜单。要从本机网页手动配置，先选 **1 本机**，再选 **0 无模型**，点 **连接 Agent**。不要在菜单或对话中输入密钥。

| 选项 | 准备工作 |
| --- | --- |
| 1 Codex、2 Claude Code、3 两者 | 在电脑上安装并登录对应 CLI。 |
| 4 Ollama | 预先下载本地聊天模型，启动本机 Ollama。 |
| 5 DeepSeek Harness、6 DeepSeek API | 设置 `DEEPSEEK_API_KEY`。选 5 另需安装 `dsh`。 |
| 7 自定义 API | 设置 `CONTEXTDOCK_API_BASE_URL`、`CONTEXTDOCK_API_MODEL` 和 `CONTEXTDOCK_API_KEY`。`CONTEXTDOCK_API_PROTOCOL` 默认 `chat`，也支持 `responses` 和 `messages`。 |

### 独立程序

也可以从[版本下载页](https://github.com/Yang-Jiashu/ContextDock/releases/tag/v{version})另取对应的独立程序，无需安装 Python。独立程序未包含在 Starter 中。解压并核对校验值后启动程序即可打开桌面窗口。Linux 上需具备图形桌面和 Tk 运行库。

| 系统与处理器 | 程序 |
| --- | --- |
| Windows x64 | `contextdock-windows-x86_64.exe` |
| macOS Apple 芯片 | `contextdock-macos-arm64` |
| macOS Intel | `contextdock-macos-x86_64` |
| Linux x64 | `contextdock-linux-x86_64` |

### 其他安装方式

如果已使用快速启动包或独立程序，无需重复安装。
"""


def image(path: Path) -> str:
    mime = "webp" if path.suffix == ".webp" else "png"
    return f"data:image/{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def article(guide: bool) -> str:
    import markdown  # Markdown==3.10.2, only needed when rendering the offline manuals

    source = "personal" if guide else "personal-agent"
    raw = (DOCS / f"{source}.zh-CN.md").read_text(encoding="utf-8")
    if guide:
        raw = re.sub(r"^\[English\].*$", "", raw, flags=re.MULTILINE)
        raw, count = re.subn(
            r"^\*\*快速启动包\*\*.*$",
            lambda _: INSTALL.format(version=VERSION),
            raw,
            flags=re.MULTILINE,
        )
        if count != 1:
            raise ValueError("Check the Quickstart section of the personal guide")
        raw = raw.replace(
            "## 安装和升级",
            '<img alt="电脑上的助理首页示例" src="personal-desktop-zh.png">\n\n## 安装和升级',
        ).replace(
            "## 桌面控制和网页操作",
            '## 桌面控制和网页操作\n\n<img src="desktop-window-zh.png" alt="桌面图形控制窗口">',
        )
        raw = raw.replace("在电脑终端运行", "若使用命令行，在电脑终端运行", 1)
        raw = re.sub(
            r"\[私有 HTTPS 代理与排障\]\([^)]+\)",
            "若未收到通知，请检查浏览器与系统的通知权限、专注模式和网络能否连上对应的推送服务。",
            raw,
        )
    else:
        raw = re.sub(r"^\[开始使用\].*$", "", raw, flags=re.MULTILINE)
        # Include the full memory walkthrough and a real screenshot offline.
        memory = (DOCS / "memory.zh-CN.md").read_text(encoding="utf-8")
        raw += '\n\n## 长期记忆与项目协作\n\n<img alt="记忆库示例" src="brand/memory-v2.zh-CN.webp">\n\n'
        raw += memory[memory.index("## 试一次跨会话召回") :]
    # Standalone readers have no adjacent source tree. Keep the relevant
    # instructions and screenshots offline and link to the matching release.
    base = f"https://github.com/Yang-Jiashu/ContextDock/blob/v{VERSION}/"
    raw = re.sub(
        r"\]\(([a-z-]+\.zh-CN\.md)\)",
        lambda m: f"]({base}docs/{m[1]})",
        raw,
    ).replace("](../mobile/ios/README.md)", f"]({base}mobile/ios/README.md)")
    raw = re.sub(r"\[([^\]]+)\]\((?!https://)[^)]+\)", r"\1", raw)
    # Python-Markdown handles fenced blocks only at the document root.
    raw = re.sub(r"(?m)^   ```sh\n   (.+)\n   ```$", r"        \1", raw)
    body = markdown.markdown(raw, extensions=["tables", "fenced_code"])
    body = body.replace("<p>\n  <img", '<p class="shots">\n  <img')
    body = re.sub(
        r'src="([\w-]+\.png|showcase/providers-zh\.png|brand/memory-v2\.zh-CN\.webp)"',
        lambda match: f'src="{image(DOCS / match[1])}"',
        body,
    )
    if re.search(r'\b(?:src="(?!data:image/(?:png|webp);base64,)|href="(?!https://))', body):
        raise ValueError(f"Unresolved link or image in {source}")
    return body


def page(guide: bool) -> bytes:
    title = "个人助理使用指南" if guide else "个人助理设计与参考资料"
    logo = image(ROOT / "src/contextdock/icon-192.png")
    wordmark = image(ROOT / "src/contextdock/wordmark.png")
    # Keep each Markdown chapter and its screenshots on the same card.
    body = article(guide).replace("<h2>", "</section>\n<section><h2>")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<link rel="icon" type="image/png" href="{logo}">
<title>ContextDock · {title}</title><style>{CSS}</style></head>
<body><header><img alt="" src="{logo}"><img class="wordmark" alt="ContextDock" src="{wordmark}"><span>v{VERSION}</span></header>
<main><section>{body}</section></main>
<footer>ContextDock · 仅非商业用途免费，含内部业务在内的商用须事先书面授权，详见 LICENSE　此页可离线阅读。打开外部链接、首次安装快速启动包与远程连接需要网络。</footer>
</body></html>""".encode()


def build(folder: Path) -> Path:
    files = {"先读我.txt": NOTES.encode("utf-8-sig")}
    kit = PREFIX + "-Quickstart"
    expected = {
        f"contextdock-{VERSION}-py3-none-any.whl",
        "README.md",
        "LICENSE",
        "NOTICE",
        "Start-Linux.sh",
        "Start-Windows.cmd",
        "Start-macOS.command",
        "launch.py",
        "attention_demo.py",
    }
    with zipfile.ZipFile(folder / f"{kit}.zip") as archive:
        if sorted(archive.namelist()) != sorted(f"{kit}/{name}" for name in expected):
            raise ValueError("Unexpected Quickstart filenames or version")
        for name in archive.namelist():
            files["Computer/" + name.split("/", 1)[1]] = archive.read(name)
    for title in ("Guide", "Agent"):
        name = f"Personal-{title}.zh-CN.html"
        files[name] = page(title == "Guide")
    apk = PREFIX + "-android-test.apk"
    files["Android/" + apk] = (folder / apk).read_bytes()
    files["Android/README.md"] = (ROOT / "mobile/android/README.md").read_bytes()
    files[f"Source/{PREFIX}.zip"] = (folder / f"{PREFIX}.zip").read_bytes()
    files["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items()
    ).encode()

    target = folder / f"{PREFIX}-Starter.zip"
    with zipfile.ZipFile(target, "w") as archive:
        for name, data in files.items():
            entry = zipfile.ZipInfo(f"{PREFIX}/{name}")
            entry.create_system = 3
            entry.external_attr = (
                0o100755 if name.endswith((".command", ".sh")) else 0o100644
            ) << 16
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)
            if name.endswith(".html"):
                (folder / name).write_bytes(data)
    with zipfile.ZipFile(target) as archive:
        if archive.testzip() is not None:
            raise ValueError("Starter archive failed verification")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("asset_dir", type=Path)
    print(build(parser.parse_args().asset_dir))
