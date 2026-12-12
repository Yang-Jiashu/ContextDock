"""Verify ciphertext and signatures offline. No real push endpoints are contacted."""

import base64
import hmac
import json
import logging
import time

import httpx
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from contextdock import webpush
from contextdock.webpush import PushSender

CONTACT = "https://github.com/Yang-Jiashu"


def decode(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# Example P-256 key pairs and authentication secret from RFC 8291, section 5.
AUTH = "BTBZMqHH6r4Tts7J_aSIgg"
DEVICE = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"


def example_key(value):
    return ec.derive_private_key(int.from_bytes(decode(value), "big"), ec.SECP256R1())


@pytest.fixture
def subscription():
    return {
        "endpoint": "https://fcm.googleapis.com/fcm/send/browser:private-registration",
        "keys": {"auth": AUTH, "p256dh": DEVICE},
    }


@pytest.fixture(autouse=True)
def requests(monkeypatch):
    result = [201]
    received = []

    def respond(request):
        received.append(request)
        if isinstance(result[0], Exception):
            raise result[0]
        return httpx.Response(result[0], headers={"Location": "https://example.invalid"})

    def transport(*, trust_env):
        assert not trust_env
        return httpx.MockTransport(respond)

    monkeypatch.setattr(httpx, "HTTPTransport", transport)
    return received, result


def test_rfc8291_vector(monkeypatch):
    receiver = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), decode(DEVICE))
    sender = example_key("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw")
    salt = decode("DGv6ra1nlYgDCS1FRnbzlw")
    monkeypatch.setattr(webpush.ec, "generate_private_key", lambda curve: sender)
    monkeypatch.setattr(webpush.secrets, "token_bytes", lambda length: salt)
    encrypted = webpush._encrypt(
        b"When I grow up, I want to be a watermelon", receiver, decode(AUTH)
    )
    assert encrypted == decode(
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27ml"
        "mlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPT"
        "pK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
    )


def decrypt_on_device(record):
    # Derive the three single-block keys independently using HMAC, RFC 5869.
    def derive(secret, salt, info):
        prk = hmac.digest(salt, secret, "sha256")
        return hmac.digest(prk, info + b"\x01", "sha256")

    assert record[16:21] == bytes.fromhex("0000100041")
    sender = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), record[21:86])
    device = example_key("q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94")
    shared = device.exchange(ec.ECDH(), sender)
    ikm = derive(shared, decode(AUTH), b"WebPush: info\x00" + decode(DEVICE) + record[21:86])
    key = derive(ikm, record[:16], b"Content-Encoding: aes128gcm\x00")[:16]
    iv = derive(ikm, record[:16], b"Content-Encoding: nonce\x00")[:12]
    text = AESGCM(key).decrypt(iv, record[86:], None)
    assert text[-1:] == b"\x02"
    return json.loads(text[:-1])


def test_webpush_vapid_and_private_payload(subscription, requests, caplog):
    sent, _ = requests
    caplog.set_level(logging.DEBUG)
    sender = PushSender(CONTACT)
    assert sender.public_key != PushSender(CONTACT).public_key
    payload = {"title": "任务完成", "tag": "task-32", "body": "✅"}
    for _ in range(2):
        assert sender.send(subscription, payload, ttl=20) == "sent"
    first, second = sent
    assert first.content[:16] != second.content[:16]
    assert first.content[21:86] != second.content[21:86]
    assert b"task-32" not in first.content
    assert first.method == "POST"
    assert str(first.url) == subscription["endpoint"]
    assert first.headers["Content-Encoding"] == "aes128gcm"
    assert first.headers["Content-Type"] == "application/octet-stream"
    assert first.headers["TTL"] == "20"
    assert all(0 < value <= 5 for value in first.extensions["timeout"].values())
    assert decrypt_on_device(first.content) == payload
    assert decrypt_on_device(second.content) == payload

    prefix, key = first.headers["Authorization"].split(", k=")
    assert prefix.startswith("vapid t=")
    assert key == sender.public_key
    assert decode(key) != first.content[21:86]
    header, claims, signature = prefix.removeprefix("vapid t=").split(".")
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), decode(key))
    raw = decode(signature)
    assert len(raw) == 64
    der = utils.encode_dss_signature(
        int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")
    )
    public.verify(der, f"{header}.{claims}".encode("ascii"), ec.ECDSA(hashes.SHA256()))
    assert json.loads(decode(header))["alg"] == "ES256"
    claims = json.loads(decode(claims))
    assert claims["sub"] == CONTACT and claims["aud"] == "https://fcm.googleapis.com"
    assert time.time() < claims["exp"] <= time.time() + 86400
    assert "private-registration" not in caplog.text and AUTH not in caplog.text


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://fcm.googleapis.com/wp/eYB7:ABC",
        "https://web.push.apple.com/example",
        "https://us-west.web.push.apple.com/example",
        "https://updates.push.services.mozilla.com/wpush/v2/example==",
    ],
)
def test_known_services_copy_only_required_fields(subscription, endpoint):
    subscription["endpoint"] = endpoint
    result = PushSender.validate({**subscription, "expirationTime": None, "extra": "discard"})
    assert result == subscription
    subscription["keys"].clear()
    assert result["keys"]["auth"] == AUTH


@pytest.mark.parametrize(
    "bad",
    [
        "http://fcm.googleapis.com/fcm/send/registration",
        "https://fcm.googleapis.com:444/send",
        "https://trusted@fcm.googleapis.com/send",
        "https://fcm.googleapis.com@example.invalid/send",
        "https://web.push.apple.com.example.invalid/path",
        "https://notweb.push.apple.com/path",
        "https://127.0.0.1/send",
        "https://fcm.googleapis.com/../invalid",
        "https://fcm.googleapis.com/\nignored",
        "https://fcm.googleapis.com/x?query",
        "https://fcm.googleapis.com/x#fragment",
        "https://fcm.googleapis.com/",
        None,
        1,
        {},
    ],
)
def test_send_cannot_bypass_validation(subscription, requests, bad):
    subscription["endpoint"] = bad
    with pytest.raises(ValueError):
        PushSender(CONTACT).send(subscription, {"tag": "1"})
    assert not requests[0]


@pytest.mark.parametrize(
    "keys",
    [
        {},
        [],
        {"p256dh": DEVICE, "auth": "X" * 22},
        {"p256dh": DEVICE, "auth": AUTH + "=="},
        {"p256dh": "A" * 87, "auth": AUTH},
        {
            "p256dh": base64.urlsafe_b64encode(b"\x04" + b"\x00" * 64).decode().rstrip("="),
            "auth": AUTH,
        },
        {"p256dh": DEVICE, "auth": "!" * 22},
    ],
)
def test_bad_keys_are_rejected(subscription, keys):
    with pytest.raises(ValueError, match="key"):
        PushSender.validate({**subscription, "keys": keys})


def test_limit_and_subject_validation(subscription, requests):
    for subject in ("", "http://test.invalid", "mailto:", "mailto:user@example.invalid\r\n"):
        with pytest.raises(ValueError):
            PushSender(subject)
    sender = PushSender("mailto:contact@example.invalid")
    for ttl in (True, -1, 86401, 1.5):
        with pytest.raises(ValueError):
            sender.send(subscription, {}, ttl=ttl)
    for payload in ({"body": "文" * 1331}, {"value": float("nan")}, {"bad": b"bytes"}, []):
        with pytest.raises(ValueError):
            sender.send(subscription, payload)
    assert requests[0] == []


@pytest.mark.parametrize(
    ("code", "status"),
    [
        (202, "sent"),
        (302, "failed"),
        (401, "failed"),
        (403, "failed"),
        (404, "gone"),
        (410, "gone"),
        (429, "retry"),
        (503, "retry"),
        (httpx.ConnectTimeout("private-registration"), "retry"),
    ],
)
def test_no_redirect_or_internal_retry(subscription, requests, caplog, code, status):
    calls, result = requests
    result[0] = code
    assert PushSender(CONTACT).send(subscription, {"tag": "1"}) == status
    assert len(calls) == 1
    assert "private-registration" not in caplog.text
