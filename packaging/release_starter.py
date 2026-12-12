"""Build the offline Chinese guides and Starter ZIP from local release inputs."""

import argparse
import base64
import hashlib
import re
import tomllib
import zipfile
from pathlib import Path

import markdown  # Markdown==3.10.2

ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
PREFIX = f"ContextDock-{VERSION}"
DOCS = ROOT / "docs"
CSS = """
*{box-sizing:border-box}body{margin:0 auto;background:#f7f8f4;color:#192f2a;font:16px/1.76 system-ui,"PingFang SC","Microsoft Yahei",sans-serif}main,header,footer{max-width:920px;margin:auto;padding:21px clamp(16px,5vw,47px)}
header{display:flex;align-items:center;gap:12px;border-bottom:1px solid #cdd8d3}header img{width:37px;border-radius:10px}header b{font-size:20px;letter-spacing:-.04em}header span{margin-left:auto;color:#45655c;font:14px ui-monospace,monospace}
h1{font-size:clamp(28px,5vw,43px);line-height:1.26;letter-spacing:-.045em;margin:19px 0 15px}
h2{display:flex;gap:12px;align-items:center;font-size:clamp(19px,3vw,24px);line-height:1.4;margin:0 0 14px}h2 b{font-size:15px;display:inline-grid;place-items:center;flex:none;width:33px;height:33px;background:#dcedde;color:#175b46;border-radius:50%}
p{margin:10px 0}section{border-top:1px solid #cdd8d3;margin-top:27px;padding-top:26px}
a{color:#006850;text-underline-offset:4px}nav{display:flex;gap:16px;flex-wrap:wrap;font-size:15px;margin-top:19px}small,figcaption,footer{display:block;color:#506a61;font-size:14px}
pre{margin:12px 0;background:#192f2a;color:#ecfff8;padding:15px 18px;border-radius:12px;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.65}code{font:15px/1.65 ui-monospace,Consolas,monospace;overflow-wrap:anywhere}pre code{user-select:all}
aside{background:#fff2c7;color:#473a19;padding:14px 18px;border-radius:12px;margin:17px 0}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:15px;max-width:610px;margin:22px auto 13px}figure{padding:0;margin:0}figure img{display:block;width:100%;height:auto;border-radius:16px;border:1px solid #ccd7d2}figcaption{text-align:center;margin-top:8px}li{margin:9px 0}ol{padding-left:1.5em}
footer{border-top:1px solid #cdd8d3;padding-bottom:50px}
@media(max-width:480px){.pair{gap:9px}figure img{border-radius:8px}nav{gap:13px}h2{gap:8px}figcaption{font-size:12px}}

h2{display:block;margin:27px 0 15px;padding:22px 0 0;border-top:1px solid #cdd8d3}
table{width:100%;border-collapse:collapse;table-layout:fixed;margin:14px auto 19px;font-size:15px}
th,td{padding:9px 10px;text-align:left;border-bottom:1px solid #d8e2db;vertical-align:top}
th{background:#e2eee6}
td:first-child, th:first-child{width:29%}
body{overflow-wrap:anywhere}ul{padding-left:1.35em}li{margin:11px 0}
img{max-width:100%}main img{border-radius:11px;border:1px solid #c8d3ca}
main p.shots{display:flex;align-items:start;gap:12px;margin:22px 0 0}
.shots img{width:calc(33.33% - 8px)}
@media(max-width:600px){main p.shots{overflow:auto;scroll-snap-type:x mandatory}.shots img{flex:none;width:75%;scroll-snap-align:start}th,td{padding:8px 6px;font-size:14px}}
"""
NOTES = f"""ContextDock {VERSION}  |  私人助理  |  Apache-2.0

1　先把整个压缩包解压。在浏览器打开 Personal-Guide.zh-CN.html 查看图解。
　　想了解个人助理的设计、参考资料和项目接入，可读 Personal-Agent.zh-CN.html。
　　升级前先停止旧服务并备份个人空间。备份未加密，妥善保管。

2　电脑安装 Python 3.11 或以上版本，含 pip 和 venv。无需管理员权限。
　　打开 Computer 文件夹，Windows 双击 Start-Windows.cmd，macOS 双击 Start-macOS.command，
　　Linux 或 Ubuntu 在此目录执行 ./Start-Linux.sh。脚本未签名，核对下载来源再运行。
　　首次选择 1，联网下载依赖。安装完成后选 3 桌面窗口（需 Tk），或选 1 本机浏览器。
　　若出现模型菜单，选 0。桌面窗口中可不勾选模型。先建一个“出行准备”目标。勾选步骤由你确认，进度保存在电脑。
　　如需 AI，先在电脑安装并登录 Codex 或 Claude CLI，或在本机 Ollama 中准备模型。
　　云端处理会发送预览中的信息，并可能产生费用。包内不含密钥、模型或订阅。

3　手机外出管理
　　让手机和电脑接入同一个 Tailscale 私网。启用 MagicDNS 和 HTTPS，允许电脑使用 Serve。
　　选择 2 手机模式，或在桌面窗口选择手机访问。电脑保持唤醒，服务及私网保持运行。
　　iPhone 用 iOS 16.4 或以上版本，Safari 打开电脑给出的地址，先添加到主屏幕，
　　从主屏幕图标打开后再配对。安卓推荐用 Chrome。每台手机用单独的一次性码配对。
　　仅配对自己的设备，配对后能读写数据。在网页设置中开启通知并发送测试。
　　出门前关闭手机 Wi-Fi，刷新页面，测试蜂窝数据和锁屏通知。默认会话 24 小时，
　　到期或停止服务后重新启动并配对。手机系统设置和网络可能影响提醒送达。
　　Android 目录含可选测试 APK，签名为临时密钥。与旧版签名不同时需要先卸载旧测试版，
　　本机会话将丢失。长期离开网页时，推荐用网页版 Web Push。iPhone 通过主屏幕使用。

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

如要出门用手机，先看下方的手机配对说明。重启后**模式选 2 手机**，模型选 0 无模型、1 Codex、2 Claude、3 两者或 4 本机 Ollama。先安装并登录所需的 CLI。请保持电脑唤醒和服务运行。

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
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def article(guide: bool) -> str:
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
    # Standalone copies cannot rely on the Markdown source tree. Leave the text
    # of local links readable, and keep explicit HTTPS references for later use.
    raw = re.sub(r"\[([^\]]+)\]\((?!https://)[^)]+\)", r"\1", raw)
    # Python-Markdown handles fenced blocks only at the document root.
    raw = re.sub(r"(?m)^   ```sh\n   (.+)\n   ```$", r"        \1", raw)
    body = markdown.markdown(raw, extensions=["tables", "fenced_code"])
    body = body.replace("<p>\n  <img", '<p class="shots">\n  <img')
    body = re.sub(
        r'src="([\w-]+\.png)"',
        lambda match: f'src="{image(DOCS / match[1])}"',
        body,
    )
    if re.search(r'\b(?:src="(?!data:image/png;base64,)|href="(?!https://))', body):
        raise ValueError(f"Unresolved link or image in {source}")
    return body


def page(guide: bool) -> bytes:
    title = "个人助理使用指南" if guide else "个人助理设计与参考资料"
    logo = image(ROOT / "src/contextdock/icon-192.png")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<title>ContextDock · {title}</title><style>{CSS}</style></head>
<body><header><img alt="" src="{logo}"><b>ContextDock</b><span>v{VERSION}</span></header>
<main>{article(guide)}</main>
<footer>ContextDock · Apache-2.0　此页可离线阅读。打开外部链接、首次安装快速启动包与远程连接需要网络。</footer>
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
