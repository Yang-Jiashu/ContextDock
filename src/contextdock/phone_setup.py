"""Read local Tailscale status without opening a route or returning node details."""

from . import tailnet
from .language import language

_PORTS = (8443, 8444, 8843)


def _result(step: str, message: str, *, port: int | None = None, guide: str | None = None):
    return {
        "ready": port is not None,
        "step": step,
        "message": message,
        "https_port": port,
        "guide": guide,
    }


def inspect(lang: str | None = None) -> dict:
    """Suggest a private HTTPS port. Only startup can verify the live connection."""
    zh = language(lang) == "zh"
    try:
        command = tailnet._executable(zh)
    except (OSError, ValueError):
        return _result(
            "install",
            "未找到 Tailscale 命令。请安装并启动 Tailscale，重开窗口后再检查。"
            if zh
            else "Tailscale CLI missing. Install and start Tailscale, then reopen the app.",
            guide="tailscale",
        )

    try:
        hostname = tailnet._hostname(command, zh)
    except tailnet._DNSPrerequisite as issue:
        return _result(issue.step, str(issue), guide="dns")
    except (OSError, ValueError):
        return _result(
            "login",
            "请在电脑上启动并登录 Tailscale，确认已连接后再检查。"
            if zh
            else "Start Tailscale on this computer, sign in and check again once connected.",
        )

    unavailable = (
        "无法读取 Tailscale Serve 状态。请更新客户端，确认有 Serve 权限后重试。"
        if zh
        else "Cannot read Tailscale Serve status. Update Tailscale and check Serve permissions."
    )
    try:
        config = tailnet._read(command, "serve", "status", "--json", error=unavailable)
    except (OSError, ValueError):
        return _result("serve", unavailable)

    for port in _PORTS:
        try:
            # With no target, the launcher's route check rejects any existing listener.
            tailnet._route_ready(config, hostname, port, None, zh)
        except ValueError:
            continue
        if port == _PORTS[0]:
            message = (
                "Tailscale 已连接，建议使用 HTTPS 端口 8443。启动手机访问后，请用流量测试。"
                if zh
                else "Tailscale connected. Use HTTPS port 8443. Start phone access and test over cellular."
            )
        else:
            message = (
                f"8443 已被占用或存在冲突。建议改用 HTTPS 端口 {port}，启动后用流量测试。"
                if zh
                else f"Port 8443 conflicts with a route. Use HTTPS port {port} and test over cellular."
            )
        return _result("ready", message, port=port)
    return _result(
        "ports",
        "未找到可用端口。请检查 Tailscale Serve 配置，或用 --https-port 指定其他私网端口。"
        if zh
        else "No free port found. Check Tailscale Serve routes or select another port with --https-port.",
    )
