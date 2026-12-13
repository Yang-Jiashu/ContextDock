"""Explicit desktop actions for encrypted backups and checking GitHub releases."""

import os
import webbrowser
from queue import Empty, SimpleQueue
from threading import Thread

from . import backup, updater, updates, vault


def _work(results, action, args):
    # Keep all Tk objects on the main thread. Never queue backup details or exceptions.
    try:
        if action == "backup":
            home, path, secret = args
            if not secret or len(secret.strip()) < 12:
                raise ValueError("Invalid passphrase")
            backup.create(home, path, passphrase=secret)
            result = True
        elif action == "vault":
            vault.backup(*args)
            result = True
        elif action in ("prepare", "launch"):
            result = updates.stage(*args)
        elif action in ("check", "startup"):
            result = updates.check()
        else:
            result = webbrowser.open(*args)
    except Exception:  # noqa: BLE001 - keep sensitive worker failures out of stderr
        result = None
    results.put((action, result))


class Controls:
    def __init__(self, parent, home, t, *, notify=None, idle=None, vault_enabled=None):
        import tkinter as tk
        from tkinter import ttk

        self.parent, self.home, self.t = parent, home, t
        self.notify = notify
        self.idle = idle or (lambda: True)
        self.vault_enabled = vault_enabled or (lambda: False)
        self.results = SimpleQueue()
        self.latest = None
        self.url = None
        row = tk.Frame(parent, bg="white")
        row.pack(fill="x", pady=(6, 0))

        def button(text, command):
            return ttk.Button(row, text=text, style="Guide.TButton", command=command)

        self.save = button(t("加密备份", "Encrypted backup"), self._backup)
        self.check = button(t("检查更新", "Check updates"), self._check)
        self.release = button(t("查看发布页", "View release"), self._open)
        self.refresh_vault()
        self.save.pack(side="left")
        self.check.pack(side="left", padx=(6, 0))
        prefs = tk.Frame(parent, bg="white")
        prefs.pack(fill="x", pady=(4, 0))
        self.mode = updater.mode(home)
        self.auto = tk.BooleanVar(parent, value=self.mode != "off")
        self.prepare = tk.BooleanVar(parent, value=self.mode == "prepare")
        for label, value in (
            (t("启动时检查更新", "Check GitHub at startup"), self.auto),
            (t("自动下载并校验", "Download and verify"), self.prepare),
        ):
            if value is self.prepare and not updater.platform_name():
                continue
            tk.Checkbutton(
                prefs,
                text=label,
                variable=value,
                bg="white",
                activebackground="white",
                fg="#141519",
                activeforeground="#141519",
                selectcolor="white",
                command=lambda setting=value: self._preference(setting),
            ).pack(side="left", padx=(0, 6))
        self.install = ttk.Button(parent, style="Guide.TButton", command=self._install)
        self.status = tk.Label(
            parent, bg="white", fg="#60636B", anchor="w", justify="left", wraplength=440
        )

        if self.mode != "off":
            self._check(startup=True)

    def refresh_vault(self):
        self.save.configure(
            text=self.t("备份加密空间", "Back up vault")
            if self.vault_enabled()
            else self.t("加密备份", "Encrypted backup")
        )

    def _preference(self, changed):
        if changed is self.prepare and self.prepare.get():
            self.auto.set(True)
        elif not self.auto.get():
            self.prepare.set(False)
        mode = "prepare" if self.prepare.get() else "check" if self.auto.get() else "off"
        try:
            updater.set_mode(self.home, mode)
        except (ValueError, OSError):
            self.auto.set(self.mode != "off")
            self.prepare.set(self.mode == "prepare")
            self._show(
                "无法保存更新偏好，请检查目录权限。", "Could not save the update preference."
            )
            return
        self.mode = mode
        if mode == "prepare":
            self._show(
                "下次启动时会自动下载并校验新版，启动新版前需确认。",
                "At startup, download and verify new releases. Launch requires confirmation.",
            )
        elif mode == "check":
            self._show(
                "下次启动时仅向 GitHub 查询版本。",
                "At startup, check GitHub for the latest version only.",
            )
        else:
            self._show("已关闭启动检查。", "Startup checks are off.")

    def _show(self, zh, en):
        self.status.configure(text=self.t(zh, en))
        self.status.pack(fill="x", pady=(3, 0))

    def _backup(self):
        from tkinter import filedialog, simpledialog

        t = self.t
        use_vault = self.vault_enabled()
        if use_vault:
            try:
                created = vault.exists(self.home)
            except (OSError, ValueError):
                created = False
            if not created:
                self._show("请先创建加密空间，再备份。", "Create a vault before backing it up.")
                return
        title = (
            t("备份加密空间", "Back up vault")
            if use_vault
            else t("个人空间加密备份", "Encrypted personal backup")
        )
        extension = ".cdvault" if use_vault else ".cdenc"
        path = filedialog.asksaveasfilename(
            parent=self.parent,
            title=title,
            defaultextension=extension,
            initialfile="personal" + extension,
            confirmoverwrite=False,
        )
        if not path:
            return
        # The backup API also enforces this atomically at publication.
        if os.path.lexists(path):
            self._show("文件已存在，请换一个新文件名。", "That file exists. Choose a new name.")
            return

        if use_vault:
            if not path.lower().endswith(".cdvault"):
                self._show("请使用 .cdvault 扩展名。", "Use the .cdvault file extension.")
                return
            self._show("正在备份加密空间…", "Backing up the encrypted vault…")
            self._start("vault", self.home, path)
            return

        if path.lower().endswith(".cdvault"):
            self._show("普通空间加密备份请使用 .cdenc。", "Use .cdenc for personal snapshots.")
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

    def _check(self, startup=False):
        self.autoprepare = startup and self.mode == "prepare"
        self.latest = None
        self.install.pack_forget()
        self.url = None
        self.release.pack_forget()
        self._show("正在向 GitHub 查询最新版本…", "Checking GitHub for updates…")
        self._start("startup" if startup else "check")

    def _install(self):
        from tkinter import messagebox

        if not self.latest or not self.idle():
            return
        if messagebox.askyesno(
            self.t("启动新版", "Open new version"),
            self.t(
                f"从 GitHub 核验并启动 v{self.latest}？旧版仍会保留。两版共用数据，请先备份，避免同时启动服务。",
                f"Verify v{self.latest} via GitHub and open it alongside this copy? Back up first. Both versions share data. Only run one service at a time.",
            ),
            parent=self.parent,
            default="no",
        ):
            self._show("正在准备并核验新版…", "Preparing and verifying the new version…")
            self._start("launch", self.home, self.latest)

    def _open(self):
        if self.url:
            self._start("open", self.url)

    def _start(self, action, *args):
        for control in (self.save, self.check, self.release, self.install):
            control.state(["disabled"])
        # Let an authorized atomic save finish if the window closes.
        Thread(
            target=_work,
            args=(self.results, action, args),
            daemon=action not in ("backup", "vault"),
        ).start()
        self.parent.after(100, self._poll)

    def _poll(self):
        try:
            action, result = self.results.get_nowait()
        except Empty:
            self.parent.after(100, self._poll)
            return
        for control in (self.save, self.check, self.release, self.install):
            control.state(["!disabled"])
        if action in ("backup", "vault"):
            if result:
                self._show(
                    "已保存加密备份，请妥善保管密码。",
                    "Encrypted backup saved. Keep the passphrase safe.",
                )
            elif action == "vault":
                self._show(
                    "无法备份加密空间，请检查文件、存储权限和可用空间。",
                    "Vault backup failed. Check the file, permissions and free space.",
                )
            else:
                self._show(
                    "备份失败。请先使用个人空间，再检查文件名、权限和可用空间。",
                    "Backup failed. Check that your personal space exists, then check the filename, permissions and free space.",
                )
        elif action in ("prepare", "launch"):
            if not result:
                self._show(
                    "更新未完成。请检查网络和磁盘空间，或查看发布页。",
                    "Update unavailable. Check your connection and free space, or view the release.",
                )
            elif action == "prepare":
                self.install.configure(text=self.t("启动已校验的新版", "Launch verified release"))
                self._show(
                    f"v{self.latest} 已准备好。旧版仍会保留。",
                    f"v{self.latest} is ready. Your existing version stays installed.",
                )
            elif not self.idle():
                self._show(
                    "请先停止服务，再打开新版。", "Stop the service before opening the new version."
                )
            else:
                try:
                    updater.launch_verified(self.home, result)
                except (OSError, ValueError):
                    self._show(
                        "无法启动新版，请查看发布页。",
                        "Could not open the new version. View the release page.",
                    )
                else:
                    self._show(
                        "已请求打开新版。请确认启动后再关闭旧版。",
                        "Opening the new version. Check it before closing this one.",
                    )
        elif action == "open":
            if not result:
                self._show(self.url, self.url)
        elif result:
            version = "v" + result["latest"]
            if result["update_available"]:
                self._show(
                    f"有新版本 {version}。",
                    f"{version} is available.",
                )
            else:
                self._show(
                    f"没有更新的正式版。最新发布为 {version}。",
                    f"No newer release. Latest stable version is {version}.",
                )
            self.url = result["url"]
            self.release.pack(side="left", padx=(6, 0))
            if result["update_available"]:
                if action == "startup" and self.notify:
                    self.notify(
                        self.t(
                            f"发现 {version}，请打开「检查环境」。",
                            f"{version} available. Open Check setup.",
                        )
                    )
                if updater.platform_name():
                    self.latest = result["latest"]
                    self.install.configure(text=self.t("下载并启动新版", "Download and launch"))
                    self.install.pack(anchor="w")
                    if self.autoprepare and self.mode == "prepare":
                        self._show("正在下载并校验新版…", "Downloading and verifying the release…")
                        self._start("prepare", self.home, self.latest)
        else:
            self._show(
                "无法核实 GitHub 版本，请稍后再试。",
                "Could not verify the release on GitHub. Try again later.",
            )
