"""Private IPv4 selection and local, offline pairing instructions."""

import os
import shutil
import socket
import sys
from io import StringIO
from ipaddress import IPv4Address, IPv4Network

import segno

from .language import language

# is_private also includes loopback, link-local and documentation ranges.
_LAN = tuple(IPv4Network(block) for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def _lan_address(host: str) -> bool:
    try:
        address = IPv4Address(host)
    except ValueError:
        return False
    return any(address in network for network in _LAN)


def choose_host(host: str | None) -> str:
    """Choose one RFC 1918 address. Never fall back to binding all interfaces."""
    if host is not None:
        if _lan_address(host):
            return host
        raise ValueError("Use --host with this computer's private LAN IPv4 address.")

    try:
        # Ask the kernel which local address it would route from. UDP connect to
        # this documentation-only address sends no packet and needs no DNS.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))
            candidate = probe.getsockname()[0]
            if _lan_address(candidate):
                return candidate
    except OSError:
        pass

    try:
        addresses = socket.getaddrinfo(
            socket.gethostname(), None, socket.AF_INET, socket.SOCK_DGRAM
        )
        for *_, address in addresses:
            if _lan_address(address[0]):
                return address[0]
    except OSError:
        pass
    raise ValueError("No private LAN IPv4 found. Connect to Wi-Fi or specify --host 192.168.x.y.")


def _can_print(text: str) -> bool:
    try:
        text.encode(sys.stdout.encoding or "utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _terminal_qr(url: str) -> str:
    if (
        not sys.stdout.isatty()
        or os.environ.get("TERM") == "dumb"
        or os.environ.get("NO_COLOR")
        or not _can_print("█▀▄")
    ):
        return ""
    qr = segno.make_qr(url, error="m")
    if qr.symbol_size()[0] >= shutil.get_terminal_size().columns:
        return ""
    output = StringIO()
    qr.terminal(out=output, compact=True)
    # Segno's half-block format draws *light* modules with the foreground.
    # Set both colors so light terminal themes don't invert the symbol.
    return "\n".join(f"\x1b[97;40m{line}\x1b[0m" for line in output.getvalue().splitlines())


def print_pairing(url: str, *, edit: bool, minutes: int, lang: str | None = None) -> None:
    """Print a one-use URL on its own line, plus a QR on compatible terminals."""
    qr = _terminal_qr(url)
    plain = url.startswith("http://")
    if language(lang) == "zh" and _can_print("手机配对。"):
        mode = "可读写" if edit else "只读"
        print(f"ContextDock 手机配对 · {mode} · 最多 {minutes} 分钟")
        print("手机和电脑请连接同一个可信的私人 Wi-Fi。记录保存在电脑上。")
        if plain:
            print("HTTP 明文传输，请勿在公共网络使用。")
        print("请保密。链接仅可配对一次，5 分钟内有效。按 Ctrl+C 停止共享。")
        print(
            "用手机相机扫码，或在手机浏览器打开以下链接。" if qr else "在手机浏览器打开以下链接。"
        )
    else:
        mode = "read and write" if edit else "read-only"
        unit = "minute" if minutes == 1 else "minutes"
        print(f"ContextDock phone pairing | {mode} | up to {minutes} {unit}")
        print("Use the same trusted private Wi-Fi on both devices. Records stay on this computer.")
        if plain:
            print("HTTP traffic is unencrypted. Avoid public networks.")
        print("Keep this single-use link private. Pair within 5 minutes. Press Ctrl+C to stop.")
        print(
            "Scan the QR code or open this link on your phone."
            if qr
            else "Open this link on your phone."
        )
    print(url, flush=True)
    if qr:
        print(qr, flush=True)
