"""Desktop-only prompts and phone controls. No pairing secrets leave this window."""

from queue import Empty, SimpleQueue
from threading import Thread

from . import backup, vault


def vault_options(root, home, t):
    from tkinter import messagebox, simpledialog

    create = not vault.exists(home)
    copy = False
    title = t("加密空间", "Encrypted space")
    if create and backup._personal(home).is_file():
        copy = messagebox.askyesnocancel(
            title,
            t(
                "导入原有个人记录吗？请先停用原空间。\n\n原文件会保留，仍是明文。选「否」可创建空的加密空间。",
                "Copy your existing personal records? Stop the original space first.\n\n"
                "The original stays unencrypted. Choose No for an empty vault.",
            ),
            parent=root,
        )
        if copy is None:
            return None
    prompt = (
        t(
            "设置至少 12 个字符的口令，遗失无法找回。",
            "Choose 12+ characters. Lost passphrases cannot be recovered.",
        )
        if create
        else t("输入口令以解锁。", "Enter your passphrase to unlock.")
    )
    secret = simpledialog.askstring(title, prompt, show="*", parent=root)
    if secret is None:
        return None
    if create:
        if len(secret.strip()) < 12:
            raise ValueError("short")
        repeat = simpledialog.askstring(
            title, t("再次输入口令。", "Repeat the passphrase."), show="*", parent=root
        )
        if repeat is None:
            return None
        if secret != repeat:
            raise ValueError("mismatch")
    return {"passphrase": secret, "create": create, "import_existing": copy}


def _change(server, label, results):
    try:
        if label:
            server.revoke_device(label)
        else:
            server.new_code()
    except ValueError:
        results.put("expired")
    except Exception:  # noqa: BLE001 - do not display storage errors or private paths
        results.put("error")
    else:
        results.put("done")


class Devices:
    """List only opaque labels and local pairing times for this specific listener."""

    def __init__(self, root, server, t, refresh):
        import tkinter as tk
        from tkinter import ttk

        self.server = server
        self.t = t
        self.refresh = refresh
        self.results = SimpleQueue()
        self.items = None
        self.pending = False
        self.window = tk.Toplevel(root, bg="white", padx=20, pady=16)
        self.window.transient(root)
        self.window.resizable(False, False)
        self.window.title(t("设备管理", "Devices"))
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.bind("<Escape>", lambda e: self.close())
        self.header = tk.Label(
            self.window, bg="white", fg="#141519", anchor="w", font=("TkDefaultFont", 12, "bold")
        )
        self.header.pack(fill="x")
        self.rows = tk.Frame(self.window, bg="white")
        self.rows.pack(fill="x", pady=10)
        self.tip = tk.Label(
            self.window,
            fg="#60636B",
            bg="white",
            anchor="w",
            justify="left",
            wraplength=386,
            text=t(
                "请在手机「设置」中核对设备编号。生成新码会立即替换所有未使用的配对码。",
                "Match the ID in phone settings. A new code replaces all unused codes immediately.",
            ),
        )
        self.tip.pack(fill="x")
        controls = tk.Frame(self.window, bg="white")
        controls.pack(fill="x", pady=(14, 0))
        self.new = ttk.Button(
            controls,
            style="Pair.Run.TButton",
            text=t("生成新码", "New code"),
            command=lambda: self.change(None),
        )
        self.new.pack(side="left")
        ttk.Button(
            controls, style="Pair.Soft.TButton", text=t("关闭", "Close"), command=self.close
        ).pack(side="right")
        self.tick()

    def close(self):
        if self.window.winfo_exists():
            self.window.destroy()

    def change(self, label):
        from tkinter import messagebox

        if self.pending:
            return
        if label and not messagebox.askyesno(
            self.t("撤销设备", "Revoke device"),
            self.t(
                f"断开 {label} 并停发此设备的通知？", f"Disconnect {label} and stop its alerts?"
            ),
            parent=self.window,
        ):
            return
        if not self.window.winfo_exists():
            return
        self.pending = True
        self.new.state(["disabled"])
        Thread(
            target=_change, args=(self.server, label, self.results), name="contextdock-device"
        ).start()
        self.window.after(80, self.poll, label)

    def poll(self, label):
        try:
            result = self.results.get_nowait()
        except Empty:
            self.window.after(80, self.poll, label)
            return
        self.pending = False
        self.items = None
        if result == "done" and not label:
            self.close()
            self.refresh()
            return
        if result == "done":
            message = self.t(f"已撤销 {label}。", f"Revoked {label}.")
        elif result == "expired":
            message = self.t(
                "名额或连接已变化，请重试。",
                "Pairing changed. Check available slots and try again.",
            )
        else:
            message = self.t(
                "清理未完成。请重试或停止服务。", "Cleanup incomplete. Retry or stop the service."
            )
        self.tip.configure(text=message)

    def tick(self):
        import tkinter as tk
        from tkinter import ttk

        if not self.pending and self.server.lock.acquire(blocking=False):
            try:
                items = self.server.device_list()
            finally:
                self.server.lock.release()
            if items != self.items:
                self.items = items
                count = f"{len(items)} / {self.server.device_limit}"
                self.header.configure(text=self.t("已配对设备", "Paired devices") + "    " + count)
                for child in self.rows.winfo_children():
                    child.destroy()
                for i, (label, at) in enumerate(items):
                    tk.Label(self.rows, bg="white", fg="#141519", text=label).grid(
                        row=i, column=0, sticky="w"
                    )
                    tk.Label(self.rows, bg="white", fg="#60636B", text=at).grid(
                        row=i, column=1, padx=15
                    )
                    ttk.Button(
                        self.rows,
                        style="Pair.Soft.TButton",
                        text=self.t("撤销", "Revoke"),
                        command=lambda value=label: self.change(value),
                    ).grid(row=i, column=2, sticky="e")
                self.rows.columnconfigure(1, weight=1)
                self.new.state(
                    ["disabled"] if len(items) >= self.server.device_limit else ["!disabled"]
                )
        self.window.after(300, self.tick)
