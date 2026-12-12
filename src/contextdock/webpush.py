"""Encrypted Web Push delivery for a single running ContextDock server.

The VAPID signing key lasts for the session. Each push uses a fresh ECDH key
and salt for RFC 8291 content encryption. Subscription URLs are credentials.
"""

import base64
import json
import re
import secrets
import struct
import time
from typing import Literal

import httpx
import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

# Match the entire URL before handing it to a URL parser. Accept only the
# providers used by supported browsers, without arbitrary ports or userinfo.
_ENDPOINT = re.compile(
    r"https://(fcm\.googleapis\.com|(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*web\.push\.apple\.com"
    r"|updates\.push\.services\.mozilla\.com)(?::443)?(/[a-zA-Z0-9._~:/+=-]+)"
)
_SUBJECT = re.compile(r"(?:https://[a-zA-Z0-9.-]+(?:/[^\s]*)?|mailto:[^@\s]+@[^@\s]+)")
Delivery = Literal["sent", "retry", "gone", "failed"]


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode(value: str, length: int) -> bytes:
    if not isinstance(value, str) or len(value) != (length * 8 + 5) // 6:
        raise ValueError("Invalid push subscription key")
    try:
        raw = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
    except ValueError:
        raise ValueError("Invalid push subscription key") from None
    if len(raw) != length or _b64(raw) != value:
        raise ValueError("Invalid push subscription key")
    return raw


def _public(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


def _subscription(data: dict) -> tuple[str, ec.EllipticCurvePublicKey, bytes]:
    if (
        not isinstance(data, dict)
        or "endpoint" not in data
        or not isinstance(data.get("keys"), dict)
    ):
        raise ValueError("Missing Web Push subscription keys")
    url = data.get("endpoint")
    match = _ENDPOINT.fullmatch(url) if isinstance(url, str) and len(url) <= 4096 else None
    if (
        not match
        or len(match[1]) > 253
        or any(segment in ("", ".", "..") for segment in match[2][1:].split("/"))
    ):
        raise ValueError("Unsupported Web Push endpoint")
    auth = _decode(data["keys"].get("auth"), 16)
    point = _decode(data["keys"].get("p256dh"), 65)
    try:
        receiver = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
    except ValueError:
        raise ValueError("Invalid Web Push public key") from None
    return "https://" + match[1] + match[2], receiver, auth


def _encrypt(data: bytes, receiver: ec.EllipticCurvePublicKey, auth: bytes) -> bytes:
    """RFC 8291 sections 3–4, one final aes128gcm record per notification."""
    # Account for the 86-byte header, one delimiter and a 16-byte GCM tag.
    if len(data) > 3993:
        raise ValueError("Web Push payload exceeds 3993 UTF-8 bytes")
    sender = ec.generate_private_key(ec.SECP256R1())
    public = _public(sender.public_key())
    shared = sender.exchange(ec.ECDH(), receiver)
    info = b"WebPush: info\x00" + _public(receiver) + public
    ikm = HKDF(hashes.SHA256(), 32, auth, info).derive(shared)
    salt = secrets.token_bytes(16)
    key = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    header = salt + struct.pack("!IB", 4096, len(public)) + public
    return header + AESGCM(key).encrypt(nonce, data + b"\x02", None)


class PushSender:
    """Send notifications to browser subscriptions bound to this VAPID key."""

    def __init__(self, subject: str):
        if not isinstance(subject, str) or len(subject) > 512 or not _SUBJECT.fullmatch(subject):
            raise ValueError("Use an HTTPS or mailto contact for Web Push")
        self.subject = subject
        self._signing_key = ec.generate_private_key(ec.SECP256R1())
        self.public_key = _b64(_public(self._signing_key.public_key()))

    @staticmethod
    def validate(subscription: dict) -> dict:
        """Return a fresh subscription without untrusted extra fields."""
        url, receiver, auth = _subscription(subscription)
        return {"endpoint": url, "keys": {"p256dh": _b64(_public(receiver)), "auth": _b64(auth)}}

    def send(self, subscription: dict, payload: dict, *, ttl: int = 300) -> Delivery:
        """Report whether the push service accepted the notification for delivery."""
        if type(ttl) is not int or not 0 <= ttl <= 86400:
            raise ValueError("Push TTL must be in 0..86400 seconds")
        if not isinstance(payload, dict) or any(not isinstance(key, str) for key in payload):
            raise ValueError("Expected a JSON notification object")
        url, receiver, auth = _subscription(subscription)
        try:
            text = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            data = text.encode("utf-8")
        except (ValueError, TypeError, RecursionError):
            raise ValueError("Invalid notification JSON") from None
        body = _encrypt(data, receiver, auth)
        claims = {
            "aud": str(httpx.URL(url).copy_with(path="")),
            "sub": self.subject,
            "exp": int(time.time()) + 3600,
        }
        token = jwt.encode(claims, self._signing_key, algorithm="ES256")
        request = httpx.Request(
            "POST",
            url,
            headers={
                "Authorization": f"vapid t={token}, k={self.public_key}",
                "TTL": str(ttl),
                "Content-Encoding": "aes128gcm",
                "Content-Type": "application/octet-stream",
                "Urgency": "high",
            },
            content=body,
            extensions={"timeout": httpx.Timeout(5.0, connect=3.0).as_dict()},
        )
        try:
            # One direct, verified TLS request. Do not follow redirects, load
            # environment proxies, log the endpoint via Client or read bodies.
            with httpx.HTTPTransport(trust_env=False) as transport:
                response = transport.handle_request(request)
                status = response.status_code
                response.close()
        except (httpx.HTTPError, OSError):
            return "retry"
        if 200 <= status < 300:
            return "sent"
        if status in (404, 410):
            return "gone"
        if status in (408, 425, 429) or 500 <= status < 600:
            return "retry"
        return "failed"
