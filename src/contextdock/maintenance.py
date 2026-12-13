"""Explicit desktop actions for encrypted backups and checking GitHub releases."""

import os
import webbrowser
from queue import Empty, SimpleQueue
from threading import Thread

from . import backup, updates


def _work(results, action, args):
    # Keep all Tk objects on the main thread. Never queue backup details or exceptions.
    try:
        if action == "backup":
            home, path, secret = args
            if not secret or len(secret.strip()) < 12:
                raise ValueError("Invalid passphrase")
            backup.create(home, path, passphrase=secret)
            result = True
        elif action == "check":
            result = updates.check()
        else:
            result = webbrowser.open(*args)
    except Exception:  # noqa: BLE001 - keep sensitive worker failures out of stderr
        result = None
    results.put((action, result))


class Controls:
    def __init__(self, parent, home, t):
        import tkinter as tk
        from tkinter import ttk

        self.parent, self.home, self.t = parent, home, t
        self.results = SimpleQueue()
        self.url = None
        row = tk.Frame(parent, bg="white")
        row.pack(fill="x", pady=(6, 0))

        def button(text, command):
            return ttk.Button(row, text=text, style="Guide.TButton", command=command)

        self.save = button(t("加密备份", "Encrypted backup"), self._backup)
        self.check = button(t("检查更新", "Check updates"), self._check)
        self.release = button(t("查看发布页", "View release"), self._open)
        self.save.pack(side="left")
        self.check.pack(side="left", padx=(6, 0))
        self.status = tk.Label(
            parent, bg="white", fg="#60636B", anchor="w", justify="left", wraplength=440
        )

    def _show(self, zh, en):
        self.status.configure(text=self.t(zh, en))
        self.status.pack(fill="x", pady=(3, 0))

    def _backup(self):
        from tkinter import filedialog, simpledialog

        t = self.t
        title = t("个人空间加密备份", "Encrypted personal backup")
        path = filedialog.asksaveasfilename(
            parent=self.parent,
            title=title,
            defaultextension=".cdenc",
            initialfile="personal.cdenc",
            confirmoverwrite=False,
        )
        if not path:
            return
        # The backup API also enforces this atomically at publication.
        if os.path.lexists(path):
            self._show("文件已存在，请换一个新文件名。", "That file exists. Choose a new name.")
            return

        def ask(prompt):
            return simpledialog.askstring(title, prompt, parent=self.parent, show="*")

        secret = ask(
            t(
                "设置至少 12 位的备份密码。\n请妥善保存，忘记密码将无法恢复。",
                "Use at least 12 characters.\nKeep the passphrase safe. A lost passphrase cannot be recovered.",
            )
        )
        if secret is None:
            return
        if len(secret.strip()) < 12:
            self._show("密码至少需要 12 个字符。", "Use at least 12 characters.")
            return
        repeat = ask(t("请再次输入备份密码。", "Confirm the backup passphrase."))
        if repeat is None:
            return
        if repeat != secret:
            self._show("两次密码不一致，未创建备份。", "Passphrases differ. No backup was created.")
            return
        self._show("正在加密备份…", "Encrypting backup…")
        self._start("backup", self.home, path, secret)

    def _check(self):
        self.url = None
        self.release.pack_forget()
        self._show("正在向 GitHub 查询最新版本…", "Checking GitHub for updates…")
        self._start("check")

    def _open(self):
        if self.url:
            self._start("open", self.url)

    def _start(self, action, *args):
        for control in (self.save, self.check, self.release):
            control.state(["disabled"])
        # Let an authorized atomic save finish if the window closes.
        Thread(target=_work, args=(self.results, action, args), daemon=action != "backup").start()
        self.parent.after(100, self._poll)

    def _poll(self):
        try:
            action, result = self.results.get_nowait()
        except Empty:
            self.parent.after(100, self._poll)
            return
        for control in (self.save, self.check, self.release):
            control.state(["!disabled"])
        if action == "backup":
            if result:
                self._show(
                    "已保存加密备份，请妥善保管密码。",
                    "Encrypted backup saved. Keep the passphrase safe.",
                )
            else:
                self._show(
                    "备份失败。请先使用个人空间，再检查文件名、权限和可用空间。",
                    "Backup failed. Check that your personal space exists, then check the filename, permissions and free space.",
                )
        elif action == "open":
            if not result:
                self._show(self.url, self.url)
        elif result:
            version = "v" + result["latest"]
            if result["update_available"]:
                self._show(
                    f"有新版本 {version}，请手动下载。",
                    f"{version} is available for manual download.",
                )
            else:
                self._show(
                    f"没有更新的正式版。最新发布为 {version}。",
                    f"No newer release. Latest stable version is {version}.",
                )
            self.url = result["url"]
            self.release.pack(side="left", padx=(6, 0))
        else:
            self._show(
                "无法核实 GitHub 版本，请稍后再试。",
                "Could not verify the release on GitHub. Try again later.",
            )
