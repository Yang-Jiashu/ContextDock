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

from . import (
    __version__,
    api_provider,
    assistant,
    desktop_controls,
    extract,
    ollama,
    providers,
    remote,
    tailnet,
    vault,
    worker,
)
from .language import language

PAPER = "#F6F6F7"
INK = "#0D141B"
AMBER = "#FFAD70"
MUTED = "#60636B"
LINE = "#E3E4E8"
ALERT = "#AD2D30"
ENGINES = {
    "codex": "Codex",
    "claude": "Claude Code",
    "dsh": "DeepSeek Harness",
    "ollama": "Ollama",
    "deepseek": "DeepSeek API",
    "api": "Custom API",
}
_CLI = ("codex", "claude", "dsh")
_PROTOCOLS = {
    "chat": "Chat Completions",
    "responses": "Responses",
    "messages": "Messages",
}
_DEEPSEEK = ("chat", providers.DEEPSEEK_BASE_URL, providers.DEEPSEEK_MODEL)
_PRESETS = {
    "codex": ("responses", "https://api.openai.com/v1", ""),
    "claude": ("messages", "https://api.anthropic.com/v1", ""),
    "dsh": _DEEPSEEK,
    "deepseek": _DEEPSEEK,
    "api": ("chat", "", ""),
}


GUIDES = {
    "codex": "https://developers.openai.com/codex/cli/",
    "claude": "https://code.claude.com/docs/en/setup",
    "dsh": "https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/bundle/headless",
    "ollama": "https://ollama.com/download",
    "tailscale": "https://tailscale.com/download",
    "dns": "https://login.tailscale.com/admin/dns",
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
    for engine in _CLI:
        with suppress(ValueError, OSError, RuntimeError):
            folder = Path(home or os.getenv("CONTEXTDOCK_HOME") or Path.home() / ".contextdock")
            worker.executable(engine, (folder.expanduser() / "personal").resolve())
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
    if message.lower().startswith("install dsh "):
        return (
            "请安装 DeepSeek Harness（dsh），或改用无需安装的 DeepSeek API。"
            if zh
            else "Install DeepSeek Harness (dsh) or use DeepSeek API directly."
        )
    if isinstance(exc, api_provider.Failure) or "API" in message:
        return (
            "请检查所选助手的 API 地址、模型和密钥。"
            if zh
            else "Check your assistant's API URL, model and key."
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
            "请运行「连接自检」，检查 Tailscale 登录、证书与端口。"
            if zh
            else "Use Check connection to review Tailscale sign-in, certificates and ports."
        )
    return (
        "启动失败或服务中断。请检查安装、数据目录和执行器后重试。"
        if zh
        else "Service unavailable. Check your installation, data folder and workers."
    )


class _Session:
    """The service thread owns the server, worker group and private proxy lifetime."""

    def __init__(
        self,
        *,
        local,
        engines,
        lang,
        home=None,
        devices=3,
        hours=24,
        ollama_model=None,
        read_only=False,
        https_port=8443,
        unlock=None,
        shared=None,
        provider_connections=None,
    ):
        if read_only and (local or engines or ollama_model or provider_connections):
            raise ValueError("The phone viewer must run separately from local workers.")
        self.https_port = https_port
        self.unlock = unlock
        self.vault_store = None
        self.shared = shared
        self.stop = Event()
        self.events = SimpleQueue()
        self.thread = Thread(
            target=self._serve,
            args=(
                local,
                engines,
                lang,
                home,
                devices,
                hours,
                ollama_model,
                read_only,
                provider_connections,
            ),
            name="contextdock-desktop",
        )

    def _serve(
        self, local, engines, lang, home, devices, hours, ollama_model, read_only, connections
    ):
        error = None
        try:
            if self.unlock is not None:
                try:
                    self.vault_store = vault.open_workspace(home, **self.unlock)
                except Exception:  # noqa: BLE001 - keep vault details private
                    error = (
                        "无法打开加密空间。请检查口令、文件和存储权限，未切换到明文空间。"
                        if lang == "zh"
                        else "Cannot open the vault. Check your passphrase, file and storage permissions."
                    )
                    return
                finally:
                    self.unlock = None
            remote.serve_remote(
                self.vault_store or self.shared or assistant.workspace(None, home),
                https_port=self.https_port,
                personal=True,
                edit=not read_only,
                local=local,
                devices=1 if local else devices,
                hours=hours,
                ollama_model=ollama_model,
                workers=list(engines),
                lang=lang,
                stop_event=self.stop,
                on_ready=lambda server: self.events.put(("ready", server)),
                **({"provider_connections": connections} if connections else {}),
            )
        except Exception as exc:  # noqa: BLE001 - catch and redact at the service thread boundary
            if not self.stop.is_set():
                error = _error(exc, lang == "zh")
        finally:
            self.events.put(("ended", error))

    def lock_vault(self):
        # Only the owner closes the key, after both listeners have exited.
        if self.vault_store is not None:
            self.vault_store.close()
            self.vault_store = None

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


def _styles(root, family, logo):
    """Keep native button behavior and draw small scalable backgrounds for ttk."""
    from tkinter import PhotoImage, ttk

    from PIL import Image, ImageDraw

    style = ttk.Style(root)
    style.theme_use("clam")
    images = []
    scale = 3

    def draw(size, fill, border, rounded, line=1):
        icon = Image.new("RGBA", (size * scale, size * scale))
        brush = ImageDraw.Draw(icon)
        brush.rounded_rectangle(
            (0, 0, icon.width - 1, icon.height - 1),
            radius=rounded * scale,
            fill=fill,
            outline=border,
            width=line * scale,
        )
        return icon, brush

    def photo(icon, divisor=scale):
        out = BytesIO()
        icon.resize((icon.width // divisor, icon.height // divisor), Image.Resampling.LANCZOS).save(
            out, "PNG"
        )
        images.append(PhotoImage(master=root, data=out.getvalue()))
        return images[-1]

    def background(fill, border, edge=1):
        return photo(draw(24, fill, border, 10, edge)[0])

    for key, base, fg, hover, border, pad in (
        ("Run.TButton", AMBER, INK, "#F0B200", AMBER, (18, 12)),
        ("Soft.TButton", "white", INK, "#F0F0F2", LINE, (15, 11)),
        ("End.TButton", "white", ALERT, "#FFF1F2", LINE, (15, 11)),
        ("Choice.TRadiobutton", "white", INK, "#F0F0F2", LINE, (10, 13)),
        ("Model.TCheckbutton", "white", INK, "#F0F0F2", LINE, (8, 10)),
    ):
        element = key + ".surface"
        style.element_create(
            element,
            "image",
            background(base, border),
            ("disabled", background("#EFEFF1", LINE)),
            ("focus", "selected", background("white", "#936500", 2)),
            ("selected", background("white", INK, 2)),
            ("focus", background(base, INK, 2)),
            ("active", background(hover, hover if base == AMBER else "#BABDC4")),
            border=11,
            padding=2,
            sticky="nsew",
        )
        kind = key.split(".T")[1]
        text = (kind + ".label", {"sticky": "nsew"})
        space = (kind + ".padding", {"sticky": "nsew", "children": [text]})
        style.layout(key, [(element, {"sticky": "nsew", "children": [space]})])
        style.configure(
            key,
            background=PAPER,
            foreground=fg,
            anchor="center",
            padding=pad,
            font=(family, 11 if key.startswith(("Run", "Choice")) else 10, "bold"),
        )
        style.map(key, foreground=[("disabled", MUTED)])
    for key in ("Pair.Run.TButton", "Pair.Soft.TButton"):
        style.configure(key, background="white")
    for key, bg in (("Guide.TButton", "white"), ("Toggle.TButton", PAPER)):
        style.configure(
            key,
            foreground=INK,
            background=bg,
            borderwidth=0,
            padding=(6, 5),
            font=(family, 10, "bold"),
            focuscolor=INK,
        )
        style.map(key, background=[("active", LINE)])
    for key in ("TCombobox", "TSpinbox", "TEntry"):
        style.configure(
            key,
            padding=6,
            foreground=INK,
            selectforeground=INK,
            arrowcolor=INK,
            fieldbackground="white",
            background="white",
            bordercolor=LINE,
            lightcolor="white",
            darkcolor="white",
        )
        style.map(
            key,
            fieldbackground=[("readonly", "white")],
            bordercolor=[("focus", INK), ("active", MUTED)],
            background=[("active", PAPER)],
            selectbackground=[("focus", AMBER), ("!focus", "white")],
        )
    # Use marks in addition to colour, including with fonts that lack check glyphs.
    markers = {}
    for kind, radius in (("radio", 9), ("check", 5)):
        empty, _ = draw(18, "white", "#858892", radius)
        checked, pen = draw(18, AMBER, AMBER, radius)
        if kind == "radio":
            pen.ellipse((15, 15, 38, 38), fill=INK)
        else:
            pen.line((12, 27, 23, 37, 42, 16), fill=INK, width=6, joint="curve")
        markers[kind] = (photo(empty), "selected", photo(checked))
    # The images must live as long as the Tcl theme elements.
    with Image.open(BytesIO(logo)) as brand:
        mark = photo(brand.convert("RGBA"), 3 if root.winfo_screenheight() < 850 else 2)
    return images, markers, mark


def _check_api(connection, results):
    """Never hand Tk objects to this thread or surface a provider's raw errors."""
    try:
        api_provider.check(connection)
    except Exception:  # noqa: BLE001 - redact credentials, endpoints and provider responses
        results.put(False)
    else:
        results.put(True)


class _ApiEditor:
    """One engine, one session. Never prefill or forward credentials from the environment."""

    def __init__(self, parent, engine, reset):
        import tkinter as tk
        from tkinter import ttk

        self.parent, self.engine = parent, engine
        t = parent._t
        current = parent.connections.get(engine)
        protocol, url, model = _PRESETS[engine]
        if current:
            protocol, url, model = current.protocol, current.base_url, current.model
        self.results = SimpleQueue()
        self.pending = None
        w = self.window = tk.Toplevel(parent.root, bg=PAPER, padx=22, pady=18)
        w.transient(parent.root)
        w.title(t("配置 API", "API settings"))
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda e: self.close())
        label = parent.label
        width = max(400, min(parent.width - 92, 570))
        heading = tk.Frame(w, bg=PAPER)
        heading.pack(fill="x")
        label(heading, parent._title(engine), bold=True, size=14).pack(side="left")
        if current:
            ttk.Button(
                heading,
                style="Toggle.TButton",
                text=t("恢复默认", "Use default") if reset else t("移除", "Remove"),
                command=lambda: self.apply(None),
            ).pack(side="right")
        label(
            w,
            t(
                "设置仅在本次运行生效，停止后清除。请核对地址，密钥只填在密钥栏。",
                "For this session only. Check the destination and enter your key only in the key field.",
            ),
            fg=MUTED,
            wrap=width,
        ).pack(fill="x", pady=(4, 12))
        form = tk.Frame(w, bg=PAPER)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        self.protocol = ttk.Combobox(
            form, values=tuple(_PROTOCOLS.values()), state="readonly", width=26
        )
        self.protocol.set(_PROTOCOLS[protocol])
        if engine != "api":
            self.protocol.state(["disabled"])
        self.url = ttk.Entry(form)
        self.url.insert(0, url)
        self.model = ttk.Entry(form)
        self.model.insert(0, model)
        self.key = ttk.Entry(form, show="*", exportselection=False)
        self.inputs = (self.protocol, self.url, self.model, self.key)
        fields = (
            t("协议", "Protocol"),
            t("基础地址", "Base URL"),
            t("模型 ID", "Model ID"),
            t("API 密钥", "API key"),
        )
        for i, (name, field) in enumerate(zip(fields, self.inputs)):
            label(form, name, bold=True).grid(row=i, column=0, padx=(0, 14), sticky="w")
            field.grid(row=i, column=1, sticky="ew", pady=4)
        if current and current.key:
            hint = t(
                "地址不变时，可留空沿用本次密钥。",
                "Leave the key blank to keep it at the same URL.",
            )
        elif engine == "claude":
            hint = t(
                "地址需以 /v1 结尾。Claude Code 必须提供密钥。",
                "End the base URL with /v1. Claude Code requires a key.",
            )
        elif engine in _CLI:
            hint = t(
                "使用 CLI 时须提供密钥，即使地址是本机。",
                "CLI tools require a key even for local URLs.",
            )
        else:
            hint = t("仅本机回环地址支持 HTTP。", "Use HTTPS, or HTTP for loopback only.")
        label(w, hint, fg=MUTED, wrap=width).pack(fill="x", pady=(3, 10))
        self.hint = t(
            "测试仅请求 GET /models，不发送对话。",
            "Test sends only GET /models, without a conversation.",
        )
        self.status = label(w, self.hint, fg=MUTED, wrap=width)
        self.status.pack(fill="x")
        for field in self.inputs:
            field.bind("<KeyRelease>", self._changed)
        self.protocol.bind("<<ComboboxSelected>>", self._changed)
        actions = tk.Frame(w, bg=PAPER)
        actions.pack(fill="x", pady=(12, 0))
        self.test = ttk.Button(
            actions, style="Soft.TButton", text=t("测试连接", "Test API"), command=self._test
        )
        self.test.pack(side="left")
        self.save = ttk.Button(
            actions, style="Run.TButton", text=t("本次使用", "Use this session"), command=self._save
        )
        self.save.pack(side="right")
        ttk.Button(
            actions, style="Toggle.TButton", text=t("取消", "Cancel"), command=self.close
        ).pack(side="right", padx=10)
        w.update_idletasks()
        w.grab_set()
        (self.url if not url else self.model if not model else self.key).focus_set()

    def _changed(self, event):
        if not self.pending:
            self.status.configure(text=self.hint, fg=MUTED)

    def _connection(self):
        protocol = tuple(_PROTOCOLS)[self.protocol.current()]
        url, model, key = self.url.get().strip(), self.model.get().strip(), self.key.get()
        previous = self.parent.connections.get(self.engine)
        if not key and previous and previous.base_url == url:
            key = previous.key
        try:
            connection = api_provider.Connection(protocol, url, model, key)
            worker.validate_connection(self.engine, connection)
            return connection
        except ValueError:
            t = self.parent._t
            message = t(
                "请核对基础地址、模型 ID 和密钥，地址中不要包含密钥。",
                "Check the base URL, model ID and key. Keep credentials out of URLs.",
            )
            if not model:
                message = t("请输入模型 ID。", "Enter a model ID.")
            elif self.engine == "claude" and not url.rstrip("/").endswith("/v1"):
                message = t("地址需以 /v1 结尾。", "End the base URL with /v1.")
            elif not key:
                message = t("请核对地址并输入 API 密钥。", "Check the URL and enter an API key.")
            self.status.configure(fg=ALERT, text=message)
            return None

    def _test(self):
        if connection := self._connection():
            for widget in (*self.inputs, self.test, self.save):
                widget.state(["disabled"])
            self.status.configure(text=self.parent._t("正在测试…", "Testing..."), fg=MUTED)
            Thread(target=_check_api, args=(connection, self.results), daemon=True).start()
            self.pending = self.window.after(100, self._poll)

    def _poll(self):
        try:
            ok = self.results.get_nowait()
        except Empty:
            self.pending = self.window.after(100, self._poll)
            return
        self.pending = None
        for widget in (*self.inputs, self.test, self.save):
            widget.state(["!disabled"])
        if self.engine != "api":
            self.protocol.state(["disabled"])
        t = self.parent._t
        self.status.configure(
            fg=INK if ok else ALERT,
            text=t("已在模型列表中找到此模型。", "Model found in GET /models.")
            if ok
            else t(
                "未能确认模型。请检查地址、密钥、模型 ID 和服务是否支持 GET /models。",
                "Could not verify the model. Check the URL, key, model ID and GET /models support.",
            ),
        )

    def _save(self):
        if connection := self._connection():
            self.apply(connection)

    def apply(self, connection):
        if connection:
            self.parent.connections[self.engine] = connection
        else:
            self.parent.connections.pop(self.engine, None)
        self.close()

    def close(self):
        if self.pending:
            self.window.after_cancel(self.pending)
        self.key.delete(0, "end")
        self.window.destroy()
        self.parent.editor = None
        self.parent._refresh_api(self.engine)


class _Window:
    def __init__(self, root, lang, home=None):
        import tkinter as tk
        from tkinter import font, ttk

        self.root = root
        self.home = home
        self.service_lang = lang
        self.session = self.server = self.image = None
        self.viewer = self.viewer_server = self.viewer_options = None
        self.closing = self.revealed = False
        self.previous = None
        self.checking = False
        self.results = SimpleQueue()
        self.device_panel = None
        self.editor = None
        self.connections = {}
        self.https_port = 8443
        self.diagnostic = None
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
        logo = files("contextdock").joinpath("icon-192.png").read_bytes()
        self.logo = tk.PhotoImage(data=logo)
        root.iconphoto(True, self.logo)

        # A small vertically scrollable surface also fits lower resolution displays.
        canvas = tk.Canvas(root, bg=PAPER, highlightthickness=0, borderwidth=0)
        scrollbar = ttk.Scrollbar(root, command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        surface = tk.Frame(canvas, bg=PAPER)
        content = canvas.create_window(0, 0, window=surface, anchor="nw")
        preferred = max(640, round(432 * root.winfo_fpixels("1p")))
        self.width = width = max(540, min(preferred, root.winfo_screenwidth() - 70))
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

        def label(parent, text="", *, size=10, bold=False, fg=INK, wrap=inner):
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

        self.label = label
        self.theme_images, markers, self.mark = _styles(root, family, logo)
        banner = tk.Frame(surface, bg=INK, padx=26, pady=10)
        banner.pack(fill="x")
        tk.Label(banner, image=self.mark, bg=INK, bd=0).pack(side="left", padx=(0, 18))
        wordmark = tk.Frame(banner, bg=INK)
        wordmark.pack(side="left", fill="x", expand=True)
        top = tk.Frame(wordmark, bg=INK)
        top.pack(fill="x")
        letters = files("contextdock").joinpath("wordmark.png").read_bytes()
        self.wordmark = tk.PhotoImage(data=letters).subsample(4)
        tk.Label(top, image=self.wordmark, bg=INK, bd=0).pack(side="left")
        label(top, "v" + __version__, size=9, fg="#C2C3CA").pack(side="right")
        identity = tk.Frame(wordmark, bg=INK)
        identity.pack(fill="x", pady=(5, 0))
        label(identity, t("小渡 Dori", "Dori"), size=11, bold=True, fg=AMBER).pack(side="left")
        label(
            identity,
            t("帮你在电脑和手机间接续任务", "Pick up tasks across devices"),
            fg="#EBEBEE",
            wrap=inner - 235,
        ).pack(side="left", padx=(12, 0))

        body = tk.Frame(surface, bg=PAPER, padx=28, pady=18)
        body.pack(fill="x")
        self.form = tk.Frame(body, bg=PAPER)
        self.form.pack(fill="x")
        label(self.form, t("在哪里使用？", "Where will you use it?"), bold=True, size=13).pack(
            fill="x"
        )
        choices = tk.Frame(self.form, bg=PAPER)
        choices.pack(fill="x", pady=(11, 9))
        self.mode = tk.StringVar(root, value="local")
        for i, (value, title) in enumerate(
            (
                ("local", t("只在本机", "Local only")),
                ("view", t("手机只读", "View on phone")),
                ("phone", t("手机可操作", "Full access")),
            )
        ):
            choices.columnconfigure(i, weight=1, uniform="mode")
            radio = ttk.Radiobutton(
                choices,
                text="  " + title,
                image=markers["radio"],
                compound="left",
                variable=self.mode,
                value=value,
                command=self._mode,
                style="Choice.TRadiobutton",
                cursor="hand2",
            )
            radio.grid(row=0, column=i, padx=(0, 6) if not i else (6, 0), sticky="ew")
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
        self.check_phone = ttk.Button(
            self.phone,
            style="Toggle.TButton",
            cursor="hand2",
            text=t("连接自检", "Check connection"),
            command=self._check_phone,
        )
        self.check_phone.pack(side="right")
        self.help_phone = ttk.Button(self.form, style="Toggle.TButton", cursor="hand2")
        self.note = label(self.form, fg=MUTED)
        self.note.pack(fill="x")

        tk.Frame(self.form, bg=LINE, height=1).pack(fill="x", pady=(12, 8))
        summary = tk.Frame(self.form, bg=PAPER)
        summary.pack(fill="x")
        label(summary, t("AI 助手", "AI assistants"), size=12, bold=True).pack(side="left")
        self.choose = ttk.Button(
            summary, style="Toggle.TButton", command=self._toggle_models, cursor="hand2"
        )
        self.choose.pack(side="right")
        self.summary = label(self.form, fg=MUTED)
        self.summary.pack(fill="x", pady=(2, 0))

        self.engines = tk.Frame(self.form, bg=PAPER)
        models = tk.Frame(self.engines, bg=PAPER)
        models.pack(fill="x")
        self.models = {}
        self.checks = {}
        for i, engine in enumerate(ENGINES):
            value = tk.BooleanVar(master=root, value=False)
            check = ttk.Checkbutton(
                models,
                text="  " + self._title(engine),
                image=markers["check"],
                compound="left",
                variable=value,
                style="Model.TCheckbutton",
                cursor="hand2",
                command=lambda key=engine: self._model_choice(key),
            )
            row, col = divmod(i, 3)
            models.columnconfigure(col, weight=1, uniform="model")
            check.grid(
                row=row,
                column=col,
                sticky="ew",
                padx=(0 if col == 0 else 4, 0 if col == 2 else 4),
                pady=(6 if row else 0, 0),
            )
            self.models[engine] = value
            self.checks[engine] = check
        self.api_rows = {}
        self.api_labels = {}
        self.configure_api = {}
        for engine in _PRESETS:
            row = self.api_rows[engine] = tk.Frame(self.engines, bg=PAPER)
            label(row, self._title(engine), bold=True).pack(side="left")
            self.configure_api[engine] = ttk.Button(
                row,
                style="Toggle.TButton",
                text=t("配置 API", "Set API"),
                cursor="hand2",
                command=lambda key=engine: self._edit_api(key),
            )
            self.configure_api[engine].pack(side="right")
            self.api_labels[engine] = label(row, fg=MUTED, wrap=inner - 275)
            self.api_labels[engine].pack(side="left", padx=10)
        self.local_ai = tk.Frame(self.engines, bg=PAPER)
        field = tk.Frame(self.local_ai, bg=PAPER)
        field.pack(fill="x")
        label(field, t("本地模型", "Local model")).pack(side="left")
        self.model = tk.StringVar(root, value=_default_model())
        self.model_entry = ttk.Combobox(field, textvariable=self.model, font=(family, 10))
        self.model_entry.pack(side="left", padx=10, expand=True, fill="x")
        self.refresh = ttk.Button(
            field,
            text=t("刷新", "Refresh"),
            style="Soft.TButton",
            command=self._scan,
            cursor="hand2",
        )
        self.refresh.pack(side="right")
        self.model_tip = label(self.local_ai, fg=MUTED)
        self.model_tip.pack(fill="x", pady=(4, 0))
        self.fees = label(
            self.engines,
            t(
                "发送前请核对内容。云端模型可能收费。",
                "Review before sending. Cloud providers may charge fees.",
            ),
            fg=MUTED,
        )
        self.fees.pack(fill="x", pady=(8, 0))
        self._summary()

        self.setup = tk.Frame(
            self.form, bg="white", padx=14, pady=12, highlightbackground=LINE, highlightthickness=1
        )
        self.rows = {}
        tools = {k: ENGINES[k] for k in (*_CLI, "ollama")}
        for key, title in {**tools, "tailscale": "Tailscale", "ocr": "Tesseract OCR"}.items():
            row = tk.Frame(self.setup, bg="white")
            row.pack(fill="x")
            name = label(row, title, bold=True)
            name.configure(width=19)
            name.pack(side="left")
            ttk.Button(
                row,
                text=t("安装指南", "Setup guide"),
                style="Guide.TButton",
                command=lambda k=key: self._guide(k),
            ).pack(side="right")
            self.rows[key] = label(row, fg=MUTED, wrap=inner - 330)
            self.rows[key].pack(side="left")
        label(
            self.setup,
            t(
                "只检查本机程序和 Ollama。dsh 需设置 DEEPSEEK_API_KEY 或在上方配置 API。Tesseract 用于图片识别。",
                "Only local commands and Ollama are checked. For dsh, set DEEPSEEK_API_KEY or use Set API above. Tesseract reads images.",
            ),
            fg=MUTED,
            wrap=inner - 30,
        ).pack(fill="x", pady=(7, 0))
        from . import maintenance

        try:
            encrypted = vault.exists(home)
        except (OSError, ValueError):
            encrypted = True
        self.use_vault = tk.BooleanVar(root, value=encrypted)
        storage = tk.Frame(self.form, bg=PAPER)
        storage.pack(fill="x", pady=(14, 0))
        self.vault_switch = ttk.Checkbutton(
            storage,
            text="  " + t("加密空间", "Encrypted space"),
            image=markers["check"],
            compound="left",
            style="Model.TCheckbutton",
            variable=self.use_vault,
            command=self._storage,
            cursor="hand2",
        )
        self.vault_switch.pack(side="left")
        self.vault_hint = label(storage, fg=MUTED, wrap=inner - 220)
        self.vault_hint.pack(side="left", padx=(12, 0))
        self.maintenance = maintenance.Controls(
            self.setup,
            home,
            t,
            notify=lambda msg: self._status(text=msg) if not self.session else None,
            idle=lambda: not self.session,
            vault_enabled=self.use_vault.get,
        )
        self._storage()

        self.actions = tk.Frame(body, bg=PAPER)
        self.actions.pack(fill="x", pady=(20, 0))
        self.start = ttk.Button(
            self.actions, style="Run.TButton", command=self._start, cursor="hand2"
        )
        self.start.pack(side="left", expand=True, fill="x")
        self.inspect = ttk.Button(
            self.actions,
            style="Soft.TButton",
            command=self._toggle_setup,
            cursor="hand2",
            text=t("检查环境", "Check setup"),
        )
        self.inspect.pack(side="left", padx=(12, 0), fill="y")
        self.running = label(self.actions, bold=True, size=12, wrap=inner - 160)
        self.stop = ttk.Button(
            self.actions,
            text=t("停止服务", "Stop"),
            style="End.TButton",
            command=self._stop,
            state="disabled",
        )
        self.viewer_button = ttk.Button(
            self.actions, style="Soft.TButton", command=self._toggle_viewer, cursor="hand2"
        )
        self.status = label(body, fg=INK, bold=True)
        self.panel = tk.Frame(
            body, bg="white", padx=14, pady=14, highlightbackground=LINE, highlightthickness=1
        )
        self.qr = tk.Label(self.panel, bg="white")
        details = tk.Frame(self.panel, bg="white")
        details.pack(fill="both", expand=True, side="right")
        self.url = label(details, size=10, wrap=inner - 227, fg=INK)
        self.url.pack(fill="x")
        self.url.bind("<Button-1>", lambda event: self._open())
        self.codes = label(details, bold=True, size=11, wrap=inner - 227)
        self.codes.pack(fill="x", pady=(4, 8))
        buttons = tk.Frame(details, bg="white")
        buttons.pack(fill="x")
        self.open = ttk.Button(
            buttons, text=t("打开网页", "Open page"), style="Pair.Run.TButton", command=self._open
        )
        self.open.pack(side="left", padx=(0, 6))
        self.reveal = ttk.Button(buttons, style="Pair.Soft.TButton", command=self._reveal)
        self.reveal.pack(side="left")
        self.manage = ttk.Button(
            details,
            style="Guide.TButton",
            text=t("设备管理", "Devices"),
            command=self._devices,
            cursor="hand2",
        )
        self.hint = label(body, fg=MUTED, size=10)
        self._mode()
        root.after(200, self._tick)

    def _t(self, cn, en):
        return cn if self.lang == "zh" else en

    def _title(self, engine):
        return self._t("自定义 API", "Custom API") if engine == "api" else ENGINES[engine]

    def _status(self, text="", fg=INK):
        self.status.configure(fg=fg, text=text)
        if text:
            self.status.pack(fill="x", after=self.actions, pady=(13, 0))
        else:
            self.status.pack_forget()

    def _summary(self):
        names = [self._title(key) for key in ENGINES if self.models[key].get()]
        expanded = bool(self.engines.winfo_manager())
        self.choose.configure(
            text=self._t("收起模型", "Hide models")
            if expanded
            else self._t("选择模型  +", "Choose models  +")
        )
        if expanded:
            text = self._t(
                "可多选。勾选后可单独配置 API，发送时再选助手。",
                "Select one or more to configure their APIs. Choose per message.",
            )
        elif names:
            text = "   ·   ".join(names)
            if names != ["Ollama"]:
                text += self._t("    云端模型可能收费。", "    Cloud models may incur fees.")
        else:
            text = self._t(
                "不选模型也能安排待办、设提醒和保存记忆。",
                "To-dos, reminders and memory work without a model.",
            )
        self.summary.configure(text=text)

    def _toggle_models(self):
        if self.engines.winfo_manager():
            self.engines.pack_forget()
        else:
            self.engines.pack(fill="x", after=self.summary, pady=(12, 0))
        self._summary()

    def _guide(self, key):
        # Only the user's click opens one of the fixed vendor documentation URLs.
        with suppress(webbrowser.Error, OSError, ValueError):
            if webbrowser.open(GUIDES[key]):
                return
        self._status(fg=ALERT, text=GUIDES[key])

    def _toggle_setup(self):
        if self.setup.winfo_manager():
            self.setup.pack_forget()
            self.inspect.configure(text=self._t("检查环境", "Check setup"))
        else:
            self.setup.pack(fill="x", pady=(14, 0))
            self.inspect.configure(text=self._t("收起检查", "Hide setup"))
            self._scan()

    def _default_api(self, engine):
        if engine in ("codex", "claude"):
            return self._t("本机 CLI", "Local CLI")
        with suppress(ValueError):
            providers.resolve(self.home, "deepseek" if engine == "dsh" else engine)
            return self._t("使用环境配置", "Environment settings")
        return None

    def _edit_api(self, engine):
        if not self.session and not self.editor:
            self.editor = _ApiEditor(self, engine, self._default_api(engine))

    def _refresh_api(self, engine):
        connection = self.connections.get(engine)
        status = connection.name if connection else self._default_api(engine)
        if not status:
            self.models[engine].set(False)
        row = self.api_rows[engine]
        if self.models[engine].get():
            self.api_labels[engine].configure(text=status)
            row.pack(fill="x", before=self.fees, pady=(4, 0))
        else:
            self.connections.pop(engine, None)
            self.api_labels[engine].configure(text="")
            row.pack_forget()
        self._summary()

    def _model_choice(self, engine):
        self._status()
        if engine != "ollama":
            if self.models[engine].get() and not self._default_api(engine):
                self._edit_api(engine)
            else:
                self._refresh_api(engine)
            return
        self._summary()
        if self.models["ollama"].get():
            self.local_ai.pack(fill="x", before=self.fees, pady=(8, 4))
            self.model_entry.focus_set()
            self._scan()
        else:
            self.local_ai.pack_forget()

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
                fg=INK if key in found else MUTED,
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
        self.rows["ollama"].configure(text=result, fg=INK if models else MUTED)
        self.model_tip.configure(text=tip)

    def _storage(self):
        self.maintenance.refresh_vault()
        if self.use_vault.get():
            text = self._t(
                "启动时输入口令，遗失无法找回。", "Unlock on start. No passphrase recovery."
            )
        else:
            text = self._t(
                "个人记录将以明文保存在本机。", "Personal records stored unencrypted here."
            )
        self.vault_hint.configure(text=text)

    def _check_phone(self):
        if self.diagnostic or self.session:
            return
        from .phone_setup import inspect

        self.diagnostic = SimpleQueue()
        self.check_phone.state(["disabled"])
        self.help_phone.pack_forget()
        self._status(
            text=self._t("正在检查本机 Tailscale…", "Checking Tailscale on this computer…")
        )

        # The worker must not hold Tk variables, even if the window closes.
        def check(results, lang):
            try:
                results.put(inspect(lang))
            except Exception:  # noqa: BLE001 - local diagnostic errors are private
                results.put(None)

        Thread(target=check, args=(self.diagnostic, self.lang), daemon=True).start()
        self.root.after(100, self._phone_result)

    def _phone_result(self):
        try:
            result = self.diagnostic.get_nowait()
        except Empty:
            self.root.after(100, self._phone_result)
            return
        self.diagnostic = None
        self.check_phone.state(["!disabled"])
        if self.session or self.mode.get() == "local":
            return
        if not result:
            self._status(
                fg=ALERT,
                text=self._t("请检查本机 Tailscale。", "Check the local Tailscale installation."),
            )
            return
        self.https_port = result["https_port"] or 8443
        self._status(fg=INK if result["ready"] else ALERT, text=result["message"])
        if guide := result["guide"]:
            title = (
                self._t("打开 DNS 设置", "Open DNS settings")
                if guide == "dns"
                else self._t("下载 Tailscale", "Download Tailscale")
            )
            self.help_phone.configure(text=title, command=lambda: self._guide(guide))
            self.help_phone.pack(after=self.note, anchor="w")

    def _devices(self):
        server = self.viewer_server or self.server
        if not server or server.local:
            return
        if self.device_panel and self.device_panel.window.winfo_exists():
            self.device_panel.window.lift()
            return

        def reveal_new():
            self.revealed = True
            self.previous = None
            self._display()

        self.device_panel = desktop_controls.Devices(self.root, server, self._t, reveal_new)

    def _mode(self):
        self.help_phone.pack_forget()
        t = self._t
        if self.mode.get() == "local":
            self.phone.pack_forget()
            self.start.configure(text=t("启动并打开助理", "Start and open assistant"))
            self.note.configure(
                text=t(
                    "仅在这台电脑的浏览器中打开。请保留本窗口和网页。",
                    "Opens in your local browser. Keep this window and the tab open.",
                )
            )
        else:
            self.phone.pack(fill="x", before=self.note, pady=(4, 8))
            viewing = self.mode.get() == "view"
            self.start.configure(
                text=t("启动并打开助理", "Start and open assistant")
                if viewing
                else t("启动手机访问", "Start phone access")
            )
            permission = (
                t(
                    "电脑可派发任务，手机仅查看近期对话和接收完成通知。",
                    "Send from this computer. Phones can only read recent chats and get completion alerts.",
                )
                if viewing
                else t(
                    "所有配对设备都能读写整个个人空间、派发任务。",
                    "Each device can read and edit the entire personal space and send tasks.",
                )
            )
            self.note.configure(
                text=permission
                + t(
                    "请连接同一 Tailscale 私网，启用 MagicDNS 和 HTTPS。电脑域名将进入公开证书日志。",
                    " Join the same Tailscale network with MagicDNS and HTTPS. The hostname enters public certificate logs.",
                )
            )
        self._status()
        self.hint.configure(text="")

    def _start(self):
        if self.session or self.editor:
            return
        engines = [name for name, value in self.models.items() if value.get()]
        local = self.mode.get() == "local"
        try:
            devices, hours = _limits(local, self.devices.get(), self.hours.get())
        except ValueError:
            self._status(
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
            self._status(
                fg=ALERT,
                text=self._t(
                    "请选择或输入本机已下载的 Ollama 聊天模型名。",
                    "Select or type the name of an installed Ollama chat model.",
                ),
            )
            if not self.engines.winfo_manager():
                self._toggle_models()
            self.model_entry.focus_set()
            return
        unlock = None
        if self.use_vault.get():
            try:
                unlock = desktop_controls.vault_options(self.root, self.home, self._t)
            except (ValueError, OSError) as exc:
                message = self._t("无法访问个人目录。", "Cannot access personal storage.")
                if str(exc) in ("short", "mismatch"):
                    message = self._t(
                        "两次口令必须一致，至少 12 个字符。",
                        "Use matching passphrases of at least 12 characters.",
                    )
                self._status(fg=ALERT, text=message)
                return
            if unlock is None:
                return
        self.form.pack_forget()
        self.actions.pack_configure(pady=0)
        self.start.pack_forget()
        self.inspect.pack_forget()
        viewing = self.mode.get() == "view"
        mode = (
            self._t("只在本机", "This computer") if local else self._t("手机可操作", "Full access")
        )
        if viewing:
            mode = self._t("手机只读", "Read only")
            self.viewer_options = (devices, hours)
        if unlock is not None:
            mode += self._t(" · 加密", " · Vault")
        self.running.configure(text="  ·  ".join([mode, *(self._title(key) for key in engines)]))
        self.running.configure(wraplength=260 if viewing else 380)
        self.stop.pack(side="right")
        self.running.pack(side="left")
        self.stop.state(["!disabled"])
        self._status(fg=INK, text=self._t("正在启动…", "Starting…"))
        self.hint.configure(text="")
        self.session = _Session(
            local=local or viewing,
            unlock=unlock,
            https_port=self.https_port,
            devices=devices,
            hours=hours,
            ollama_model=model,
            engines=engines,
            provider_connections={k: self.connections[k] for k in engines if k in self.connections},
            lang=self.service_lang,
            home=self.home,
        )
        self.session.thread.start()

    def _open(self):
        if self.server and self.session and (not self.viewer or self.viewer_server):
            access = _access(self.viewer_server or self.server)
            if access:
                (self.viewer or self.session).open(access)

    def _reveal(self):
        self.revealed = not self.revealed
        self.previous = None
        self._display()

    def _display(self):
        if self.viewer and (not self.viewer_server or self.viewer.stop.is_set()):
            return
        a = _access(self.viewer_server or self.server)
        if not a or a == self.previous:
            return
        if not self.hint.winfo_manager():
            self._ready(a)
        self.previous = a
        t = self._t
        self._status(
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
        elif not a.local:
            text = t(
                "在「设备管理」中撤销设备或生成新码。",
                "Open Devices to revoke access or issue a new code.",
            )
        else:
            text = t("需要新配对码时，请停止并重新启动。", "Restart for new pairing codes.")
        self.codes.configure(text=text)
        if a.local and a.sessions:
            self.panel.pack_forget()
            # Give the owner a separate local-only session and never expose
            # that credential or its workers through the read-only listener.
            if self.viewer_options and not self.viewer_button.winfo_manager():
                self.viewer_button.pack(side="right", padx=8, before=self.running)
                self._toggle_viewer()

    def _toggle_viewer(self):
        if self.viewer:
            self.viewer.stop.set()
            self.viewer_button.state(["disabled"])
            self._status(text=self._t("正在断开手机…", "Disconnecting phones…"))
            self._clear_panel()
            return
        devices, hours = self.viewer_options
        self._clear_panel()
        self.viewer = _Session(
            local=False,
            read_only=True,
            shared=self.session.vault_store,
            https_port=self.https_port,
            engines=[],
            lang=self.service_lang,
            home=self.home,
            devices=devices,
            hours=hours,
        )
        self.viewer_button.configure(text=self._t("断开手机", "Disconnect phones"))
        self._status(
            text=self._t(
                "电脑已连接，正在启动手机只读访问…", "Computer ready. Starting read-only access…"
            )
        )
        self.viewer.thread.start()

    def _poll_viewer(self):
        try:
            while self.viewer:
                event, data = self.viewer.events.get_nowait()
                if event == "ended":
                    self.viewer = self.viewer_server = None
                    self._clear_panel()
                    self.viewer_button.configure(text=self._t("连接手机", "Connect phones"))
                    self.viewer_button.state(["!disabled"])
                    self._status(
                        text=data
                        or self._t(
                            "手机已断开，电脑仍在运行。",
                            "Phones disconnected. Local work continues.",
                        ),
                        fg=ALERT if data else MUTED,
                    )
                    self.hint.pack(fill="x", pady=(8, 0))
                    self.hint.configure(
                        text=self._t(
                            "请保留本机网页。可重新连接手机。",
                            "Keep the local tab open. You can reconnect phones.",
                        )
                    )
                elif event == "ready" and not self.viewer.stop.is_set():
                    self.viewer_server = data
        except Empty:
            pass

    def _ready(self, access):
        self.panel.pack(fill="x", pady=10)
        self.hint.pack(fill="x", pady=(8, 0))
        if access.local:
            self.session.open(access)
            tip = self._t(
                "请保留此窗口和网页。停止服务或关闭此窗口会断开连接，中断正在处理的任务。",
                "Keep the tab open. Stopping the service or closing this window interrupts active work.",
            )
        else:
            self.manage.pack(anchor="w", pady=(5, 0))
            self.image = type(self.mark)(data=_qr(access))
            self.qr.configure(image=self.image)
            self.qr.pack(side="left", padx=(0, 10))
            tip = self._t(
                "iPhone 先用 Safari 添加到主屏幕，再从图标启动。安卓可用 Chrome。每台设备使用不同的码，配对后在设置里开启通知并发送测试。请保持电脑唤醒和本窗口开启。",
                "On iPhone add to the Home Screen in Safari, then open the icon. Use Chrome on Android. Enter a different code per device. Enable and test alerts in settings. Keep the computer awake and this window open.",
            )
        if self.viewer_server:
            tip = self._t("请保留本机网页。", "Keep the local tab open. ") + tip
        self.hint.configure(text=tip)

    def _clear_panel(self):
        self.manage.pack_forget()
        if self.device_panel:
            self.device_panel.close()
            self.device_panel = None
        self.previous = None
        self.revealed = False
        self.panel.pack_forget()
        self.hint.pack_forget()
        self.url.configure(text="")
        self.codes.configure(text="")
        self.qr.pack_forget()
        self.qr.configure(image="")
        self.image = None
        self.hint.configure(text="")

    def _clear(self):
        self._clear_panel()
        self.server = self.viewer_server = self.viewer_options = None
        self.viewer_button.pack_forget()
        self.viewer_button.state(["!disabled"])
        if self.viewer:
            self.viewer.stop.set()

    def _stop(self):
        if self.session:
            self.session.stop.set()
            self.stop.state(["disabled"])
            self._status(text=self._t("正在停止…", "Stopping…"))
            self._clear()

    def _close(self):
        if self.session:
            self.closing = True
            self._stop()
        else:
            self.connections.clear()
            self.root.destroy()

    def _finish(self, data):
        # Keep Tk responsive while the private proxy releases its port.
        if self.viewer and self.viewer.thread.is_alive():
            self.root.after(100, self._finish, data)
            return
        self.viewer = None
        self.session.lock_vault()
        self.session = None
        for engine in tuple(self.connections):
            self.models[engine].set(False)
            self._refresh_api(engine)
        if self.closing:
            self.root.destroy()
            return
        self.stop.pack_forget()
        self.running.pack_forget()
        self.form.pack(fill="x", before=self.actions)
        self.actions.pack_configure(pady=(20, 0))
        self.start.pack(side="left", expand=True, fill="x")
        self.inspect.pack(side="left", padx=(12, 0), fill="y")
        self.stop.state(["disabled"])
        self._status(
            fg=ALERT if data else MUTED,
            text=data or self._t("服务已停止。", "Service stopped."),
        )
        self.root.after(200, self._tick)

    def _tick(self):
        if self.checking:
            self._show_results()
        if self.session:
            try:
                while self.session:
                    event, data = self.session.events.get_nowait()
                    if event == "ended":
                        self._clear()
                        self._finish(data)
                        return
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
                if self.viewer:
                    self._poll_viewer()
                if self.viewer_server or not self.viewer_button.winfo_manager():
                    self._display()
        self.root.after(200, self._tick)


def run_desktop(lang=None, *, home=None):
    """Keep Tk on the main thread. Shutdown joins the service before exiting."""
    lang = language(lang)
    try:
        import tkinter as tk
    except ImportError:
        raise ValueError(
            "请安装 Python 的 Tk 组件，或运行 contextdock personal。"
            if lang == "zh"
            else "Install Tk support for Python or run contextdock personal."
        ) from None
    try:
        root = tk.Tk(className="ContextDock")
    except tk.TclError:
        raise ValueError(
            "请在带 Tk 的图形桌面打开，或运行 contextdock personal。"
            if lang == "zh"
            else "Open a graphical desktop with Tk or run contextdock personal."
        ) from None
    window = _Window(root, lang, home)
    try:
        root.mainloop()
    finally:
        for session in (window.viewer, window.session):
            if session:
                session.stop.set()
                session.thread.join()
        if window.session:
            window.session.lock_vault()
