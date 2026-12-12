"""Desktop controls for the same personal service as the command line."""

import os
import sys
import time
import webbrowser
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from importlib.resources import files
from io import BytesIO
from queue import Empty, SimpleQueue
from threading import Event, Thread

import segno

from . import __version__, assistant, remote
from .language import language

PAPER = "#f7f8f3"
PINE = "#153a35"
GREEN = "#17644e"
MUTED = "#536861"
GOLD = "#ffda8b"
ALERT = "#9c3d28"
ENGINES = {"codex": "Codex", "claude": "Claude", "ollama": "Ollama"}


@dataclass(frozen=True, repr=False)
class _Access:
    origin: str
    local: bool
    codes: tuple[str, ...]
    remaining: int
    sessions: int
    expires: str

    def link(self):
        if self.local:
            return f"{self.origin}/#pair={self.codes[0]}" if self.codes else None
        return self.origin + "/"


def _access(server):
    """Do not block Tk while a request holds the lock for a database write."""
    if not server.lock.acquire(blocking=False):
        return None
    try:
        now = time.monotonic()
        remaining = max(0, int(min(server.deadline, server.pair_until) - now))
        return _Access(
            server.origin,
            server.local,
            tuple(server.codes) if remaining else (),
            remaining,
            len(server.sessions),
            datetime.fromisoformat(server.expiry).astimezone().strftime("%m-%d %H:%M"),
        )
    finally:
        server.lock.release()


def _qr(access):
    """Only the public part of the private-network URL belongs in an offline QR."""
    if access.local or not access.origin.startswith("https://"):
        raise ValueError("A private HTTPS URL is required")
    qr = segno.make_qr(access.origin + "/", error="m")
    stream = BytesIO()
    qr.save(stream, kind="png", scale=max(2, 170 // qr.symbol_size()[0]))
    return stream.getvalue()


def _error(exc, zh):
    """Avoid echoing paths, endpoints, credentials or command output into the window."""
    message = str(exc)
    if "already running" in message:
        return (
            "同名执行器正在运行，请先停止它。"
            if zh
            else "Stop the other worker with this name first."
        )
    for engine, title in ENGINES.items():
        if message.lower().startswith("install " + engine + " "):
            return (
                f"未找到 {title}，请先安装并登录，或取消勾选后重试。"
                if zh
                else f"Install and sign in to {title}, or deselect it and retry."
            )
    if "ollama" in message.lower():
        return (
            "请检查 Ollama 服务和 CONTEXTDOCK_OLLAMA_MODEL。"
            if zh
            else "Check Ollama and CONTEXTDOCK_OLLAMA_MODEL."
        )
    if any(key in message for key in ("Tailscale", "MagicDNS", "HTTPS")):
        return (
            "请检查 Tailscale 登录状态、MagicDNS、HTTPS 证书及 8443 端口。"
            if zh
            else "Check Tailscale sign-in, MagicDNS, HTTPS certificates and port 8443."
        )
    return (
        "启动失败或服务中断。请检查安装、数据目录和执行器后重试。"
        if zh
        else "Service unavailable. Check your installation, data folder and workers."
    )


class _Session:
    """The service thread owns the server, worker group and private proxy lifetime."""

    def __init__(self, *, local, engines, lang, home=None):
        self.stop = Event()
        self.events = SimpleQueue()
        self.thread = Thread(
            target=self._serve, args=(local, engines, lang, home), name="contextdock-desktop"
        )

    def _serve(self, local, engines, lang, home):
        error = None
        try:
            remote.serve_remote(
                assistant.workspace(None, home),
                personal=True,
                edit=True,
                local=local,
                devices=1 if local else 3,
                workers=list(engines),
                lang=lang,
                stop_event=self.stop,
                on_ready=lambda server: self.events.put(("ready", server)),
            )
        except Exception as exc:  # noqa: BLE001 - catch and redact at the service thread boundary
            if not self.stop.is_set():
                error = _error(exc, lang == "zh")
        finally:
            self.events.put(("ended", error))

    def open(self, access):
        url = access.link()
        if url and not self.stop.is_set():
            Thread(target=self._open, args=(url,), daemon=True).start()

    def _open(self, url):
        if self.stop.is_set():
            return
        with suppress(webbrowser.Error, OSError, ValueError):
            if webbrowser.open(url):
                return
        self.events.put(("browser", None))


class _Window:
    def __init__(self, root, lang, home=None):
        import tkinter as tk
        from tkinter import font, ttk

        self.root = root
        self.home = home
        self.service_lang = lang
        self.session = self.server = self.image = None
        self.closing = self.revealed = False
        self.previous = None
        families = {face.lower() for face in font.families(root)}
        if (
            sys.platform.startswith("linux")
            and lang == "zh"
            and not any(
                x in face
                for face in families
                for x in ("cjk", "hei", "song", "wenquanyi", "simsun")
            )
        ):
            # Some standalone Python builds have bitmap-only X11 fonts.
            lang = "en"
        self.lang = lang
        t = self._t
        root.title("ContextDock · " + t("个人助理", "Personal assistant"))
        root.configure(background=PAPER)
        root.protocol("WM_DELETE_WINDOW", self._close)
        family = font.nametofont("TkDefaultFont").actual("family")
        if lang == "zh" and "noto sans cjk sc" in families:
            family = "Noto Sans CJK SC"
        self.logo = tk.PhotoImage(data=files("contextdock").joinpath("icon-192.png").read_bytes())
        root.iconphoto(True, self.logo)
        self.mark = self.logo.subsample(4)

        # A small vertically scrollable surface also fits lower resolution displays.
        canvas = tk.Canvas(root, bg=PAPER, highlightthickness=0, borderwidth=0)
        scrollbar = ttk.Scrollbar(root, command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        surface = tk.Frame(canvas, bg=PAPER)
        content = canvas.create_window(0, 0, window=surface, anchor="nw")
        preferred = max(660, round(445 * root.winfo_fpixels("1p")))
        width = max(540, min(preferred, root.winfo_screenwidth() - 70))
        inner = width - 60

        def resize(event=None):
            height = surface.winfo_reqheight()
            visible = min(height, max(320, root.winfo_screenheight() - 130))
            canvas.configure(width=width, height=visible, scrollregion=(0, 0, width, height))
            canvas.itemconfigure(content, width=width)
            if visible < height:
                scrollbar.pack(side="right", fill="y")
            else:
                scrollbar.pack_forget()

        surface.bind("<Configure>", resize)
        root.resizable(False, False)
        root.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        for key, amount in [("<Button-4>", -1), ("<Button-5>", 1)]:
            root.bind(key, lambda e, delta=amount: canvas.yview_scroll(delta, "units"))

        def label(parent, text="", *, size=10, bold=False, fg=PINE, wrap=inner):
            return tk.Label(
                parent,
                text=text,
                font=(family, size, "bold" if bold else "normal"),
                bg=parent.cget("bg"),
                fg=fg,
                anchor="w",
                justify="left",
                wraplength=wrap,
                padx=0,
                pady=0,
            )

        style = ttk.Style(root)
        style.theme_use("clam")
        for key, bg, fg, hover in [
            ("Run", GREEN, "white", "#145140"),
            ("Soft", "#e1eee6", PINE, "#d1e5d9"),
            ("End", "#f5e6df", ALERT, "#f0d7cd"),
        ]:
            style.configure(
                key + ".TButton",
                background=bg,
                foreground=fg,
                padding=(15, 10),
                borderwidth=0,
                font=(family, 10, "bold"),
                focuscolor=fg,
            )
            style.map(
                key + ".TButton",
                background=[("active", hover), ("disabled", "#e3e9e3")],
                foreground=[("disabled", MUTED)],
            )
        for kind in ("TRadiobutton", "TCheckbutton"):
            style.configure(
                kind, background=PAPER, foreground=PINE, font=(family, 11), padding=(1, 3)
            )
            style.map(kind, background=[("active", PAPER)], foreground=[("disabled", MUTED)])
        banner = tk.Frame(surface, bg=PINE, padx=25, pady=18)
        banner.pack(fill="x")
        tk.Label(banner, image=self.mark, bg=PINE).pack(side="left", padx=(0, 10))
        label(banner, "ContextDock", size=17, bold=True, fg="white").pack(side="left")
        label(banner, t("个人助理", "Personal assistant") + "   /   " + __version__, fg=GOLD).pack(
            side="right"
        )
        body = tk.Frame(surface, bg=PAPER, padx=28, pady=20)
        body.pack(fill="x")

        label(body, t("使用设备", "Where to connect"), bold=True, size=12).pack(fill="x")
        choices = tk.Frame(body, bg=PAPER)
        choices.pack(fill="x", pady=(6, 4))
        self.mode = tk.StringVar(root, value="local")
        self.options = []
        for value, text in [
            ("local", t("只在本机", "This computer")),
            ("phone", t("电脑与手机", "Computer and phones")),
        ]:
            radio = ttk.Radiobutton(
                choices, text=text, variable=self.mode, value=value, command=self._mode
            )
            radio.pack(side="left", padx=(0, 25))
            self.options.append(radio)
        self.note = label(body, fg=MUTED)
        self.note.pack(fill="x")

        label(body, t("AI 助手（可多选）", "AI assistants (optional)"), size=12, bold=True).pack(
            fill="x", pady=(18, 6)
        )
        models = tk.Frame(body, bg=PAPER)
        models.pack(fill="x")
        self.models = {}
        for engine, name in ENGINES.items():
            value = tk.BooleanVar(master=root, value=False)
            check = ttk.Checkbutton(models, text=name, variable=value)
            check.pack(side="left", padx=(0, 28))
            self.options.append(check)
            self.models[engine] = value
        label(
            body,
            t(
                "不选模型也可以使用待办和记忆。确认发给模型后，可能产生费用。",
                "To-dos and memory work without AI. Confirmed model calls may incur fees.",
            ),
            fg=MUTED,
        ).pack(fill="x", pady=(4, 16))

        actions = tk.Frame(body, bg=PAPER)
        actions.pack(fill="x", pady=(0, 10))
        self.start = ttk.Button(actions, style="Run.TButton", command=self._start)
        self.start.pack(side="left")
        self.stop = ttk.Button(
            actions,
            text=t("停止服务", "Stop"),
            style="End.TButton",
            command=self._stop,
            state="disabled",
        )
        self.stop.pack(side="right")
        self.status = label(body, fg=GREEN, bold=True)
        self.status.pack(fill="x")
        self.panel = tk.Frame(body, bg="white", padx=14, pady=14)
        self.qr = tk.Label(self.panel, bg="white")
        details = tk.Frame(self.panel, bg="white")
        details.pack(fill="both", expand=True, side="right")
        self.url = label(details, size=10, wrap=inner - 227, fg=GREEN)
        self.url.pack(fill="x")
        self.url.bind("<Button-1>", lambda event: self._open())
        self.codes = label(details, bold=True, size=11, wrap=inner - 227)
        self.codes.pack(fill="x", pady=(4, 8))
        buttons = tk.Frame(details, bg="white")
        buttons.pack(fill="x")
        self.open = ttk.Button(
            buttons, text=t("打开网页", "Open page"), style="Run.TButton", command=self._open
        )
        self.open.pack(side="left", padx=(0, 6))
        self.reveal = ttk.Button(buttons, style="Soft.TButton", command=self._reveal)
        self.reveal.pack(side="left")
        self.hint = label(body, fg=MUTED, size=10)
        self.hint.pack(fill="x")
        self._mode()
        root.after(200, self._tick)

    def _t(self, cn, en):
        return cn if self.lang == "zh" else en

    def _mode(self):
        t = self._t
        if self.mode.get() == "local":
            self.start.configure(text=t("启动并打开助理", "Start and open assistant"))
            self.note.configure(
                text=t(
                    "仅监听这台电脑，浏览器打开一次性链接。请保留当前窗口和网页。",
                    "Opens a one-use link on this computer. Keep this window and its tab open.",
                )
            )
        else:
            self.start.configure(text=t("启动手机访问", "Start phone access"))
            self.note.configure(
                text=t(
                    "须连接同一 Tailscale 私网。启用 MagicDNS 和 HTTPS 证书，电脑域名会进入公开证书日志。只给受信设备配对，所有设备都可读写。",
                    "Join the same Tailscale network and enable MagicDNS and HTTPS. The hostname enters public certificate logs. All paired devices can read and edit.",
                )
            )
        self.status.configure(text="")
        self.hint.configure(text="")

    def _start(self):
        if self.session:
            return
        engines = [name for name, value in self.models.items() if value.get()]
        if "ollama" in engines and not os.getenv("CONTEXTDOCK_OLLAMA_MODEL", "").strip():
            self.status.configure(
                fg=ALERT,
                text=self._t(
                    "请先设置 CONTEXTDOCK_OLLAMA_MODEL。", "Set CONTEXTDOCK_OLLAMA_MODEL first."
                ),
            )
            return
        for widget in [*self.options, self.start]:
            widget.state(["disabled"])
        self.stop.state(["!disabled"])
        self.status.configure(fg=GREEN, text=self._t("正在启动…", "Starting…"))
        self.hint.configure(text="")
        self.session = _Session(
            local=self.mode.get() == "local",
            engines=engines,
            lang=self.service_lang,
            home=self.home,
        )
        self.session.thread.start()

    def _open(self):
        if self.server and self.session:
            access = _access(self.server)
            if access:
                self.session.open(access)

    def _reveal(self):
        self.revealed = not self.revealed
        self.previous = None
        self._display()

    def _display(self):
        a = _access(self.server)
        if not a or a == self.previous:
            return
        if not self.panel.winfo_manager():
            self._ready(a)
        self.previous = a
        t = self._t
        self.status.configure(
            text=t(
                f"已运行    {a.sessions} 台设备已配对    截至 {a.expires}",
                f"Running    •    {a.sessions} paired    •    Until {a.expires}",
            )
        )
        self.url.configure(text=a.origin + "/", cursor="hand2" if a.link() else "")
        self.open.state(["!disabled"] if a.link() else ["disabled"])
        if not a.codes:
            self.revealed = False
        self.reveal.state(["!disabled"] if a.codes else ["disabled"])
        self.reveal.configure(
            text=t("隐藏配对码", "Hide codes") if self.revealed else t("显示配对码", "Show codes")
        )
        if a.codes and self.revealed:
            text = "\n".join(f"{c[:5]}  {c[5:]}" for c in a.codes)
        elif a.codes:
            text = t(
                f"配对剩余 {a.remaining // 60}:{a.remaining % 60:02} · 请勿分享截图。",
                f"Pair within {a.remaining // 60}:{a.remaining % 60:02}. Keep codes private.",
            )
        else:
            text = t("需要新配对码时，请停止并重新启动。", "Restart for new pairing codes.")
        self.codes.configure(text=text)

    def _ready(self, access):
        self.panel.pack(fill="x", before=self.hint, pady=10)
        if access.local:
            self.session.open(access)
            tip = self._t(
                "请保持网页开启。关闭控制窗口或停止服务会终止当前连接和正在处理的任务。",
                "Keep the tab open. Stopping or closing ends connections and interrupts running tasks.",
            )
        else:
            self.image = type(self.mark)(data=_qr(access))
            self.qr.configure(image=self.image)
            self.qr.pack(side="left", padx=(0, 10))
            tip = self._t(
                "iPhone 先用 Safari 添加到主屏幕，再从图标启动。安卓可用 Chrome。每台设备使用不同的码，配对后在设置里开启通知并发送测试。请保持电脑唤醒和本窗口开启。",
                "On iPhone add to the Home Screen in Safari, then open the icon. Use Chrome on Android. Enter a different code per device. Enable and test alerts in settings. Keep the computer awake and this window open.",
            )
        self.hint.configure(text=tip)

    def _clear(self):
        self.server = self.previous = None
        self.revealed = False
        self.panel.pack_forget()
        self.url.configure(text="")
        self.codes.configure(text="")
        self.qr.pack_forget()
        self.qr.configure(image="")
        self.image = None
        self.hint.configure(text="")

    def _stop(self):
        if self.session:
            self.session.stop.set()
            self.stop.state(["disabled"])
            self.status.configure(text=self._t("正在停止…", "Stopping…"))
            self._clear()

    def _close(self):
        if self.session:
            self.closing = True
            self._stop()
        else:
            self.root.destroy()

    def _tick(self):
        if self.session:
            try:
                while self.session:
                    event, data = self.session.events.get_nowait()
                    if event == "ended":
                        self._clear()
                        self.session = None
                        if self.closing:
                            self.root.destroy()
                            return
                        for widget in [*self.options, self.start]:
                            widget.state(["!disabled"])
                        self.stop.state(["disabled"])
                        self.status.configure(
                            fg=ALERT if data else MUTED,
                            text=data or self._t("服务已停止。", "Service stopped."),
                        )
                    elif not self.session.stop.is_set():
                        if event == "ready":
                            self.server = data
                        elif event == "browser":
                            self.hint.configure(
                                text=self._t(
                                    "浏览器未自动打开，请手动输入上方地址和配对码。",
                                    "Open the address in a browser and enter the pairing code.",
                                )
                            )
            except Empty:
                pass
            if self.server:
                self._display()
        self.root.after(200, self._tick)


def run_desktop(lang=None, *, home=None):
    """Keep Tk on the main thread. Shutdown joins the service before exiting."""
    lang = language(lang)
    try:
        import tkinter as tk
    except ImportError:
        raise ValueError("Install Tk support for Python or run contextdock personal.") from None
    try:
        root = tk.Tk()
    except tk.TclError:
        raise ValueError("Open a graphical desktop with Tk or run contextdock personal.") from None
    window = _Window(root, lang, home)
    try:
        root.mainloop()
    finally:
        if window.session:
            window.session.stop.set()
            window.session.thread.join()
