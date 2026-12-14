"""The encrypted backup envelope. Only process private staging files."""

import os
from pathlib import Path
from struct import Struct

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

# Version 1: authenticated magic/version, salt, nonce, plaintext length in bytes,
# followed by the AES-GCM ciphertext and its full 16-byte authentication tag.
_MAGIC = b"CDPBENC\x01"
_HEADER = Struct(">8s16s12sQ")
_TAG = 16
_MAX_BYTES = (1 << 36) - 32  # SP 800-38D maximum plaintext per GCM invocation.
_INVALID = "Incorrect passphrase or damaged encrypted backup."


def encrypted(source: Path) -> bool:
    with source.open("rb") as data:
        return data.read(len(_MAGIC)).startswith(_MAGIC[:-1])


def _cipher(passphrase: str, salt: bytes, nonce: bytes) -> Cipher:
    # Fixed by the format version. Never let a file choose the KDF resource costs.
    key = Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(passphrase.encode("utf-8"))
    return Cipher(algorithms.AES(key), modes.GCM(nonce))


def _copy(data, stream, cipher, length):
    while length:
        block = data.read(min(length, 1024 * 1024))
        if not block:
            raise ValueError("Incomplete backup.")
        stream.write(cipher.update(block))
        length -= len(block)


def _private(path, flags):
    return os.open(path, flags, 0o600)


def seal(source: Path, target: Path, passphrase: str, *, magic: bytes = _MAGIC) -> None:
    with source.open("rb") as data, open(target, "xb", opener=_private) as stream:
        size = os.fstat(data.fileno()).st_size
        if not 0 < size <= _MAX_BYTES:
            raise ValueError("Encrypted backups must be smaller than 64 GiB.")
        salt, nonce = os.urandom(16), os.urandom(12)
        header = _HEADER.pack(magic, salt, nonce, size)
        cipher = _cipher(passphrase, salt, nonce).encryptor()
        cipher.authenticate_additional_data(header)
        stream.write(header)
        _copy(data, stream, cipher, size)
        stream.write(cipher.finalize())
        stream.write(cipher.tag)
        stream.flush()
        os.fsync(stream.fileno())


def unseal(source: Path, target: Path, passphrase: str, *, magic: bytes = _MAGIC) -> None:
    """Authenticate the entire private temporary copy before SQLite can open it."""
    with source.open("rb") as data:
        header = data.read(_HEADER.size)
        if len(header) != _HEADER.size or header[:8] != magic:
            raise ValueError("Expected an encrypted ContextDock backup.")
        _, salt, nonce, size = _HEADER.unpack(header)
        if (
            not 0 < size <= _MAX_BYTES
            or os.fstat(data.fileno()).st_size != len(header) + size + _TAG
        ):
            raise ValueError(_INVALID)
        cipher = _cipher(passphrase, salt, nonce).decryptor()
        cipher.authenticate_additional_data(header)
        with open(target, "xb", opener=_private) as stream:
            _copy(data, stream, cipher, size)
            tag = data.read(_TAG)
            if len(tag) != _TAG or data.read(1):
                raise ValueError(_INVALID)
            try:
                stream.write(cipher.finalize_with_tag(tag))
            except InvalidTag:
                raise ValueError(_INVALID) from None
