"""Private HTTPS via a single foreground Tailscale Serve route."""

import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from .language import language

_DNS_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_DNS = re.compile(rf"{_DNS_LABEL}\.{_DNS_LABEL}\.ts\.net")


class _DNSPrerequisite(ValueError):
    """Safe, localized guidance with a stable step for the phone setup check."""

    def __init__(self, step: str, message: str):
        super().__init__(message)
        self.step = step


def _executable(zh: bool) -> str:
    # Search absolute paths only. Windows can implicitly search the project
    # directory for executables, and a checkout may contain its own tailscale.exe.
    name = "tailscale.exe" if sys.platform == "win32" else "tailscale"
    candidates = []
    if sys.platform == "win32":
        for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
            if folder := os.getenv(key):
                candidates.append(Path(folder) / "Tailscale" / name)
    candidates.extend(Path(folder.strip('"')) / name for folder in os.get_exec_path())
    if sys.platform == "darwin":
        app = "Applications/Tailscale.app/Contents/MacOS/Tailscale"
        candidates.extend([Path("/") / app, Path.home() / app, Path("/opt/homebrew/bin") / name])
    if sys.platform != "win32":
        candidates.extend(
            Path(folder) / name for folder in ("/usr/local/bin", "/usr/bin", "/snap/bin")
        )
    for path in candidates:
        if path.is_absolute() and path.is_file() and os.access(path, os.X_OK):
            return str(path)
    raise ValueError(
        "未找到 Tailscale。请安装并启动 Tailscale，确保终端可运行 tailscale 命令。"
        if zh
        else "Install and start Tailscale. Make sure its CLI is available in your terminal."
    )


def _read(command: str, *args: str, error: str) -> dict:
    try:
        # Never pass the node inventory, configuration or diagnostic links to the UI.
        result = subprocess.run(
            [command, *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=6,
        )
        value = json.loads(result.stdout)
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError):
        raise ValueError(error) from None
    if value is None:  # Serve returns JSON null when it has no configuration.
        return {}
    if isinstance(value, dict):
        return value
    raise ValueError(error)


def _hostname(command: str, zh: bool) -> str:
    offline = (
        "请在电脑上启动并登录 Tailscale，等待连接成功后重试。"
        if zh
        else "Start Tailscale on the computer, sign in and wait for it to connect."
    )
    status = _read(command, "status", "--json", "--peers=false", error=offline)
    node = status.get("Self")
    if (
        status.get("BackendState") != "Running"
        or not isinstance(node, dict)
        or node.get("Online") is not True
    ):
        raise ValueError(offline)
    dns = node.get("DNSName")
    hostname = dns.lower().removesuffix(".") if isinstance(dns, str) else ""
    tailnet = status.get("CurrentTailnet", {})
    if (
        not _DNS.fullmatch(hostname)
        or not isinstance(tailnet, dict)
        or tailnet.get("MagicDNSEnabled") is False
    ):
        raise _DNSPrerequisite(
            "dns",
            "请在 Tailscale 管理页的 DNS 设置中启用 MagicDNS。"
            if zh
            else "Enable MagicDNS in the Tailscale admin DNS settings.",
        )
    if "CertDomains" in status:
        domains = status["CertDomains"]
        if not isinstance(domains, list) or not any(
            isinstance(d, str) and d.lower().removesuffix(".") == hostname for d in domains
        ):
            raise _DNSPrerequisite(
                "https",
                "请在 Tailscale 管理页的 DNS 设置中启用 HTTPS 证书。证书中的设备域名会记录在公开证书日志中。"
                if zh
                else "Enable HTTPS certificates in Tailscale's DNS settings. The device DNS "
                "name on a certificate appears in public certificate transparency logs.",
            )
    return hostname


def _route_ready(config: dict, hostname: str, port: int, target: str | None, zh: bool) -> bool:
    """Reserve an unused node port, then check our new route before pairing.

    Foreground routes are keyed by IPN session ID. Named Tailscale services
    have independent virtual IPs and do not share the node's listener.
    """
    key = f"{hostname}:{port}"
    conflict = (
        f"Tailscale Serve 端口 {port} 已使用或配置冲突。请选择其他 HTTPS 端口。"
        if zh
        else f"Tailscale Serve port {port} is in use or conflicts with another route. "
        "Choose a different HTTPS port."
    )
    found = False
    try:
        for index, route in enumerate([config, *config.get("Foreground", {}).values()]):
            tcp = route.get("TCP", {})
            web = route.get("Web", {})
            public = route.get("AllowFunnel", {})
            if any(on and host.endswith(f":{port}") for host, on in public.items()):
                raise ValueError(conflict)
            if not all(isinstance(obj, dict) for obj in (tcp, web)):
                raise ValueError(conflict)
            listeners = [hp for hp in web if hp.endswith(f":{port}")]
            if str(port) not in tcp and not listeners:
                continue
            if (
                not target
                or index == 0
                or found
                or listeners != [key]
                or tcp.get(str(port), {}).get("HTTPS") is not True
            ):
                raise ValueError(conflict)
            handlers = web[key].get("Handlers", {})
            if set(handlers) != {"/"} or handlers["/"].get("Proxy") not in (target, target + "/"):
                raise ValueError(conflict)
            found = True
    except (AttributeError, TypeError):
        raise ValueError(conflict) from None
    return found


def _stop(process: subprocess.Popen) -> None:
    # The CLI owns the IPN bus session. Closing that process removes only its
    # foreground handler. Do not edit the node's background configuration.
    if process.poll() is not None:
        return
    try:
        process.terminate()
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
    except ProcessLookupError:
        process.wait()


@contextmanager
def private_https(
    local_port: int,
    https_port: int = 8443,
    *,
    lang: str | None = None,
) -> Iterator[tuple[str, Callable[[], bool]]]:
    """Run a tailnet-only proxy until the caller closes its local server."""
    zh = language(lang) == "zh"
    if any(type(p) is not int or not 1 <= p <= 65535 for p in (local_port, https_port)):
        raise ValueError("端口号应在 1 到 65535 之间。" if zh else "Ports must be in 1..65535.")
    command = _executable(zh)
    hostname = _hostname(command, zh)
    target = f"http://127.0.0.1:{local_port}"
    origin = f"https://{hostname}" + (f":{https_port}" if https_port != 443 else "")
    issue = (
        "无法启动 Tailscale Serve。请升级 Tailscale、确认有 Serve 权限，并在管理页启用 MagicDNS 和 HTTPS 证书。"
        if zh
        else "Tailscale Serve did not start. Update Tailscale, check Serve permissions "
        "and enable MagicDNS and HTTPS certificates in the admin console."
    )

    def ready(expected):
        config = _read(command, "serve", "status", "--json", error=issue)
        return _route_ready(config, hostname, https_port, expected, zh)

    ready(None)
    try:
        process = subprocess.Popen(
            [command, "serve", f"--https={https_port}", target],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        raise ValueError(issue) from None
    try:
        deadline = time.monotonic() + 8
        while process.poll() is None and time.monotonic() < deadline:
            if ready(target) and process.poll() is None:
                yield origin, lambda: process.poll() is None
                return
            time.sleep(0.2)
        raise ValueError(issue)
    finally:
        _stop(process)
