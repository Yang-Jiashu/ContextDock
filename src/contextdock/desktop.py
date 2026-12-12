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
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Thread

import segno

from . import __version__, assistant, extract, ollama, remote, tailnet, worker
from .language import language

PAPER = "#f7f8f3"
PINE = "#153a35"
GREEN = "#17644e"
MUTED = "#536861"
GOLD = "#ffda8b"
ALERT = "#9c3d28"
ENGINES = {"codex": "Codex", "claude": "Claude", "ollama": "Ollama"}


GUIDES = {
    "codex": "https://developers.openai.com/codex/cli/",
    "claude": "https://code.claude.com/docs/en/setup",
    "ollama": "https://ollama.com/download",
    "tailscale": "https://tailscale.com/download",
    "ocr": "https://tesseract-ocr.github.io/tessdoc/Installation.html",
}


def _limits(local, devices, hours):
    if local:
        return 1, 24
    for value, maximum in ((devices, 5), (hours, 168)):
        if not (
            value.isascii() and value.isdecimal() and len(value) <= 3 and 1 <= int(value) <= maximum
        ):
            raise ValueError("Invalid device count or duration")
    return int(devices), int(hours)


def _diagnose(home, results):
    """Report only availability. Do not execute commands, create a workspace or contact providers."""
    found = set()
    for engine in ("codex", "claude"):
        with suppress(ValueError, OSError, RuntimeError):
            folder = Path(home or os.getenv("CONTEXTDOCK_HOME") or Path.home() / ".contextdock")
            worker._command(engine, (folder.expanduser() / "personal").resolve())
            found.add(engine)
    with suppress(ValueError, OSError):
        tailnet._executable(False)
        found.add("tailscale")
    with suppress(ValueError, OSError):
        extract._tesseract()
        found.add("ocr")
    models = None
    with suppress(ValueError, OSError):
        models = ollama.available_models()
    results.put((found, models))


def _default_model():
    with suppress(ValueError):
        return ollama._model_name(os.getenv("CONTEXTDOCK_OLLAMA_MODEL", ""))
    return ""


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
            "请启动或更新 Ollama，刷新列表并选择已下载的本地聊天模型。"
            if zh
            else "Start or update Ollama, refresh and select an installed local chat model."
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

    def __init__(self, *, local, engines, lang, home=None, devices=3, hours=24, ollama_model=None):
        self.stop = Event()
        self.events = SimpleQueue()
        self.thread = Thread(
            target=self._serve,
            args=(local, engines, lang, home, devices, hours, ollama_model),
            name="contextdock-desktop",
        )

    def _serve(self, local, engines, lang, home, devices, hours, ollama_model):
        error = None
        try:
            remote.serve_remote(
                assistant.workspace(None, home),
                personal=True,
                edit=True,
                local=local,
                devices=1 if local else devices,
                hours=24 if local else hours,
                ollama_model=ollama_model,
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
        self.checking = False
        self.results = SimpleQueue()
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
        preferred = max(680, round(445 * root.winfo_fpixels("1p")))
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
        style.configure(
            "Guide.TButton",
            foreground=GREEN,
            background="white",
            borderwidth=0,
            padding=(4, 3),
            font=(family, 10, "underline"),
        )
        style.map("Guide.TButton", background=[("active", "#e1eee6")])
        for kind in ("TCombobox", "TSpinbox"):
            style.configure(kind, padding=6, foreground=PINE)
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

        self.form = tk.Frame(body, bg=PAPER)
        self.form.pack(fill="x")
        intro = tk.Frame(self.form, bg="white", padx=16, pady=12)
        intro.pack(fill="x", pady=(0, 18))
        label(intro, t("第一次使用？", "First time here?"), size=11, bold=True).pack(fill="x")
        label(
            intro,
            t(
                "直接启动就能用。试着输入“明天下午三点提醒我取快递”，再确认保存。",
                "Start with the defaults. Try “Remind me tomorrow at 3 pm to call Sam” and confirm.",
            ),
            fg=MUTED,
            wrap=inner - 34,
        ).pack(fill="x", pady=(3, 0))

        label(self.form, t("使用设备", "Where to connect"), bold=True, size=12).pack(fill="x")
        choices = tk.Frame(self.form, bg=PAPER)
        choices.pack(fill="x", pady=(6, 4))
        self.mode = tk.StringVar(root, value="local")
        for value, text in [
            ("local", t("只在本机", "This computer")),
            ("phone", t("电脑与手机", "Computer and phones")),
        ]:
            radio = ttk.Radiobutton(
                choices, text=text, variable=self.mode, value=value, command=self._mode
            )
            radio.pack(side="left", padx=(0, 25))
        self.phone = tk.Frame(self.form, bg=PAPER)
        self.devices = tk.StringVar(root, value="3")
        self.hours = tk.StringVar(root, value="24")
        label(self.phone, t("配对名额", "Devices")).pack(side="left", padx=(0, 8))
        ttk.Combobox(
            self.phone,
            textvariable=self.devices,
            values=(1, 2, 3, 4, 5),
            width=3,
            state="readonly",
            font=(family, 10),
        ).pack(side="left", padx=(0, 22))
        label(self.phone, t("有效时长（小时）", "Hours")).pack(side="left", padx=(0, 8))
        ttk.Spinbox(
            self.phone, from_=1, to=168, textvariable=self.hours, width=5, font=(family, 10)
        ).pack(side="left")
        self.note = label(self.form, fg=MUTED)
        self.note.pack(fill="x")

        label(
            self.form, t("AI 助手（可多选）", "AI assistants (optional)"), size=12, bold=True
        ).pack(fill="x", pady=(18, 6))
        models = tk.Frame(self.form, bg=PAPER)
        models.pack(fill="x")
        self.models = {}
        for engine, name in ENGINES.items():
            value = tk.BooleanVar(master=root, value=False)
            check = ttk.Checkbutton(
                models,
                text=name,
                variable=value,
                command=self._model_choice if engine == "ollama" else None,
            )
            check.pack(side="left", padx=(0, 28))
            self.models[engine] = value
        self.local_ai = tk.Frame(self.form, bg=PAPER)
        field = tk.Frame(self.local_ai, bg=PAPER)
        field.pack(fill="x")
        label(field, t("本地模型", "Local model")).pack(side="left")
        self.model = tk.StringVar(root, value=_default_model())
        self.model_entry = ttk.Combobox(field, textvariable=self.model, font=(family, 10))
        self.model_entry.pack(side="left", padx=10, expand=True, fill="x")
        self.refresh = ttk.Button(
            field, text=t("刷新", "Refresh"), style="Soft.TButton", command=self._scan
        )
        self.refresh.pack(side="right")
        self.model_tip = label(self.local_ai, fg=MUTED)
        self.model_tip.pack(fill="x", pady=(4, 0))
        self.fees = label(
            self.form,
            t(
                "待办和记忆无需模型。使用云端模型可能产生费用，请先核对发送内容。",
                "To-dos and memory work without AI. Review what you send. Cloud models may charge fees.",
            ),
            fg=MUTED,
        )
        self.fees.pack(fill="x", pady=(4, 18))

        self.setup = tk.Frame(self.form, bg="white", padx=14, pady=12)
        self.rows = {}
        for key, title in {**ENGINES, "tailscale": "Tailscale", "ocr": "Tesseract OCR"}.items():
            row = tk.Frame(self.setup, bg="white")
            row.pack(fill="x")
            name = label(row, title, bold=True)
            name.configure(width=14)
            name.pack(side="left")
            ttk.Button(
                row,
                text=t("安装指南", "Setup guide"),
                style="Guide.TButton",
                command=lambda k=key: self._guide(k),
            ).pack(side="right")
            self.rows[key] = label(row, fg=MUTED, wrap=inner - 295)
            self.rows[key].pack(side="left")
        label(
            self.setup,
            t(
                "以上组件均为可选。仅检查本机程序和 Ollama 服务。Codex、Claude 和 Tailscale 需自行登录。Tesseract 用于图片识别。",
                "All optional. Checks local commands and Ollama only. Sign in to Codex, Claude or Tailscale separately. Tesseract reads images.",
            ),
            fg=MUTED,
            wrap=inner - 30,
        ).pack(fill="x", pady=(7, 0))

        self.actions = tk.Frame(body, bg=PAPER)
        self.actions.pack(fill="x", pady=(0, 10))
        self.start = ttk.Button(self.actions, style="Run.TButton", command=self._start)
        self.start.pack(side="left")
        self.inspect = ttk.Button(
            self.actions,
            style="Soft.TButton",
            command=self._toggle_setup,
            text=t("检查环境", "Check setup"),
        )
        self.inspect.pack(side="left", padx=(10, 0))
        self.running = label(self.actions, bold=True, size=12, wrap=inner - 160)
        self.stop = ttk.Button(
            self.actions,
            text=t("停止服务", "Stop"),
            style="End.TButton",
            command=self._stop,
            state="disabled",
        )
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
        self._mode()
        root.after(200, self._tick)

    def _t(self, cn, en):
        return cn if self.lang == "zh" else en

    def _guide(self, key):
        # Only the user's click opens one of the fixed vendor documentation URLs.
        with suppress(webbrowser.Error, OSError, ValueError):
            if webbrowser.open(GUIDES[key]):
                return
        self.status.configure(fg=ALERT, text=GUIDES[key])

    def _toggle_setup(self):
        if self.setup.winfo_manager():
            self.setup.pack_forget()
            self.inspect.configure(text=self._t("检查环境", "Check setup"))
        else:
            self.setup.pack(fill="x", pady=(0, 14))
            self.inspect.configure(text=self._t("收起检查", "Hide setup"))
            self._scan()

    def _model_choice(self):
        if self.models["ollama"].get():
            self.local_ai.pack(fill="x", before=self.fees, pady=(8, 4))
            self.model_entry.focus_set()
            self._scan()
        else:
            self.local_ai.pack_forget()
        self.status.configure(text="")

    def _scan(self):
        if self.checking:
            return
        self.checking = True
        self.refresh.state(["disabled"])
        self.model_tip.configure(text=self._t("正在读取本机模型…", "Looking for local models…"))
        for row in self.rows.values():
            row.configure(text=self._t("检查中…", "Checking…"), fg=MUTED)
        Thread(target=_diagnose, args=(self.home, self.results), daemon=True).start()

    def _show_results(self):
        try:
            found, models = self.results.get_nowait()
        except Empty:
            return
        self.checking = False
        self.refresh.state(["!disabled"])
        t = self._t
        for key, row in self.rows.items():
            if key == "ollama":
                continue
            row.configure(
                text=t("已找到程序", "Command found")
                if key in found
                else t("未找到程序", "Command missing"),
                fg=GREEN if key in found else MUTED,
            )
        self.model_entry.configure(values=models or ())
        if models is None:
            result = t("未连接", "Offline")
            tip = t(
                "请启动本机 Ollama，然后刷新。也可输入已下载的模型名。",
                "Start Ollama locally and refresh, or type an installed model name.",
            )
        elif not models:
            result = t("没有本地模型", "No local models")
            tip = t(
                "请先在 Ollama 下载本地聊天模型，再点刷新。",
                "Download a local chat model in Ollama, then refresh.",
            )
        else:
            result = t(f"找到 {len(models)} 个本地模型", f"Local models found · {len(models)}")
            tip = t(
                "从列表选择，或直接输入已下载的聊天模型名。",
                "Choose from the list or type the name of an installed chat model.",
            )
        self.rows["ollama"].configure(text=result, fg=GREEN if models else MUTED)
        self.model_tip.configure(text=tip)

    def _mode(self):
        t = self._t
        if self.mode.get() == "local":
            self.phone.pack_forget()
            self.start.configure(text=t("启动并打开助理", "Start and open assistant"))
            self.note.configure(
                text=t(
                    "仅监听这台电脑，浏览器打开一次性链接。请保留当前窗口和网页。",
                    "Opens a one-use link on this computer. Keep this window and its tab open.",
                )
            )
        else:
            self.phone.pack(fill="x", before=self.note, pady=(4, 8))
            self.start.configure(text=t("启动手机访问", "Start phone access"))
            self.note.configure(
                text=t(
                    "每台设备占一个名额，包括电脑。请连接同一 Tailscale 私网，启用 MagicDNS 和 HTTPS。电脑域名会进入公开证书日志。已配对设备都可读写。",
                    "Count the computer if pairing it too. Join the same Tailscale network and enable MagicDNS and HTTPS. The hostname enters public certificate logs. Paired devices can read and edit.",
                )
            )
        self.status.configure(text="")
        self.hint.configure(text="")

    def _start(self):
        if self.session:
            return
        engines = [name for name, value in self.models.items() if value.get()]
        local = self.mode.get() == "local"
        try:
            devices, hours = _limits(local, self.devices.get(), self.hours.get())
        except ValueError:
            self.status.configure(
                fg=ALERT,
                text=self._t(
                    "请输入整数，设备 1 至 5 台，有效期 1 至 168 小时。",
                    "Choose 1–5 devices and 1–168 whole hours.",
                ),
            )
            return
        try:
            model = ollama._model_name(self.model.get().strip()) if "ollama" in engines else None
        except ValueError:
            self.status.configure(
                fg=ALERT,
                text=self._t(
                    "请选择或输入本机已下载的 Ollama 聊天模型名。",
                    "Select or type the name of an installed Ollama chat model.",
                ),
            )
            self.model_entry.focus_set()
            return
        self.form.pack_forget()
        self.start.pack_forget()
        self.inspect.pack_forget()
        mode = (
            self._t("只在本机", "This computer")
            if local
            else self._t("电脑与手机", "Computer and phones")
        )
        self.running.configure(text="  ·  ".join([mode, *(ENGINES[key] for key in engines)]))
        self.running.pack(side="left")
        self.stop.pack(side="right")
        self.stop.state(["!disabled"])
        self.status.configure(fg=GREEN, text=self._t("正在启动…", "Starting…"))
        self.hint.configure(text="")
        self.session = _Session(
            local=local,
            devices=devices,
            hours=hours,
            ollama_model=model,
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
        self.panel.pack(fill="x", pady=10)
        self.hint.pack(fill="x")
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
        self.hint.pack_forget()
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
        if self.checking:
            self._show_results()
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
                        self.stop.pack_forget()
                        self.running.pack_forget()
                        self.form.pack(fill="x", before=self.actions)
                        self.start.pack(side="left")
                        self.inspect.pack(side="left", padx=(10, 0))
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
