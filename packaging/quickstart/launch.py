"""Start the exact wheel distributed alongside this file. No project discovery."""

import hashlib
import os
import subprocess
import sys
import venv
from pathlib import Path

VERSION = "3.0.0"
ROOT = Path(__file__).resolve().parent
WHEEL = ROOT / f"contextdock-{VERSION}-py3-none-any.whl"
ENV = Path.home() / ".contextdock" / "tools" / VERSION
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
WORKERS = {
    "0": (),
    "1": ("codex",),
    "2": ("claude",),
    "3": ("codex", "claude"),
    "4": ("ollama",),
    "5": ("dsh",),
    "6": ("deepseek",),
    "7": ("api",),
}


def choose(question, options):
    while True:
        reply = input(question + " > ").strip()
        if reply in options:
            return reply
        print("请输入菜单中的数字。Press Ctrl+C to cancel.")


def run(*args):
    subprocess.run([str(PYTHON), "-I", "-X", "utf8", "-m", *args], cwd=ENV, check=True)


def install():
    if not WHEEL.is_file() or WHEEL.is_symlink():
        raise ValueError(f"请完整解压启动包。缺少文件 / Missing bundled wheel: {WHEEL.name}")
    digest = hashlib.sha256(WHEEL.read_bytes()).hexdigest()
    marker = ENV / ".contextdock-wheel"
    ready = ENV / ".installed"
    if any(p.is_symlink() for p in (ENV.parent.parent, ENV.parent, ENV, marker, ready)):
        raise ValueError("安装目录包含符号链接。请使用普通目录。")
    if ENV.exists():
        if not marker.is_file() or marker.read_text(encoding="ascii") != digest:
            raise ValueError(f"已有目录内容未知或安装包不同，未覆盖。请检查并手动移开 {ENV}")
        if not PYTHON.is_file() or not (ENV / "pyvenv.cfg").is_file():
            raise ValueError(f"虚拟环境不完整。请手动移开 {ENV} 后重试。")
        if ready.is_file():
            return
    print(f"首次安装 / First installation: {ENV}")
    print("将从本地安装包安装 ContextDock，联网下载依赖到独立环境。无需管理员权限。")
    print("Install the bundled wheel and download dependencies into a private environment.")
    if choose("1 安装 / Install    0 退出 / Exit", {"0", "1"}) == "0":
        raise SystemExit(0)
    if not ENV.exists():
        ENV.mkdir(mode=0o700, parents=True, exist_ok=False)
        marker.write_text(digest, encoding="ascii")
        venv.create(ENV, with_pip=True)
    run(
        "pip",
        "--isolated",
        "--disable-pip-version-check",
        "install",
        "--no-input",
        "--only-binary=:all:",
        str(WHEEL),
    )
    run("contextdock", "--version")
    with ready.open("x", encoding="ascii") as handle:
        handle.write(VERSION)


def main():
    if sys.version_info < (3, 11):  # noqa: UP036 - before package installation
        raise ValueError("需要 Python 3.11 或以上版本。Python 3.11+ required.")
    # Keep Python isolated and never search the unpacked project or current folder.
    blocked = {ROOT, Path.cwd().resolve(), Path.home().resolve()}
    os.environ["PATH"] = os.pathsep.join(
        p for p in os.get_exec_path() if os.path.isabs(p) and Path(p).resolve() not in blocked
    )
    os.environ["PIP_CONFIG_FILE"] = os.devnull
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
    print(f"ContextDock {VERSION} · 个人助理 / Personal assistant")
    install()
    mode = choose(
        "1 本机 / Local    2 手机可操作 / Full access    3 桌面窗口 / Desktop\n"
        "4 离线交接演示 / Handoff demo    5 手机只读 / View on phone\n"
        "8 持续关注体验 / Interactive watch demo",
        {"1", "2", "3", "4", "5", "8"},
    )
    if mode == "8":
        demo = ROOT / "attention_demo.py"
        if not demo.is_file() or demo.is_symlink():
            raise ValueError("请完整解压启动包。Missing bundled demo: attention_demo.py")
        print("临时演示空间，按 Ctrl+C 停止。Temporary demo workspace. Ctrl+C to stop.", flush=True)
        subprocess.run([str(PYTHON), "-I", "-X", "utf8", str(demo), "--serve"], cwd=ENV, check=True)
        return
    if mode == "4":
        run("contextdock", "--lang", "zh", "demo", "--regression")
        if sys.stdin.isatty():
            input("按回车退出 / Press Enter to exit")
        return
    if mode == "5":
        print("请保留电脑上的本机服务，手机只读最近对话。Keep your local session running.")
        run("contextdock", "--lang", "zh", "personal", "--remote", "--read-only")
        return
    if mode == "3":
        run("contextdock", "--lang", "zh", "desktop")
        return
    if mode == "2":
        print("手机和电脑须连接同一个 Tailscale 私网。所有配对设备都可读写个人数据。")
        print("Connect both devices to the same tailnet. All paired devices can read and edit.")
    print("模型调用可能计费。5、6、7 需预先配置环境变量，详见 README.md。请勿在此输入密钥。")
    print("Model use may incur fees. Set up 5–7 as described in README.md. Never enter keys here.")
    if mode == "1":
        print("选 0 后可在网页连接 Agent。Choose 0 to connect an agent from the local browser.")
    model = choose(
        "0 无模型 / No AI    1 Codex    2 Claude Code    3 两者 / Both    4 Ollama\n"
        "5 DeepSeek Harness (dsh)    6 DeepSeek API    7 自定义 API / Custom API",
        WORKERS,
    )
    if model == "4":
        name = (
            os.environ.get("CONTEXTDOCK_OLLAMA_MODEL")
            or input("本机已安装的模型名 / Installed Ollama model > ").strip()
        )
        if not name:
            raise ValueError("请输入模型名 / Model name required")
        os.environ["CONTEXTDOCK_OLLAMA_MODEL"] = name
    args = ["--lang", "zh", "personal", "--open" if mode == "1" else "--remote"]
    for engine in WORKERS[model]:
        args.extend(["--worker", engine])
    print("保留此窗口，按 Ctrl+C 停止。Keep this window open. Ctrl+C to stop.", flush=True)
    run("contextdock", *args)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\n已停止 / Stopped")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"启动失败 / Startup failed: {error}", file=sys.stderr)
        print("请查看上方提示及 README.md，检查 Python、网络或所选服务。", file=sys.stderr)
        raise SystemExit(1) from None
