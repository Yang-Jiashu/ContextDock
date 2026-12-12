"""Bounded file previews. No files are saved and no model is invoked."""

import base64
import binascii
import io
import logging
import multiprocessing
import os
import re
import subprocess
import sys
import threading
import warnings
from pathlib import Path

_LIMIT = 4 * 1024 * 1024
_PREVIEW = 12_000
_PAGES = 10
_PIXELS = 16_000_000
_FORMATS = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}
_TEXT = {"txt", "md", "csv", "json"}
_SLOT = threading.BoundedSemaphore(1)
_BAD = "Unable to read this file"
_LARGE = "The file exceeds 4 MiB"
_BUSY = "Another file is being processed"
_TIMEOUT = "File processing timed out"
_OCR = "Install Tesseract and a supported language pack on the computer"
_EMPTY = "No readable text found"
_BAD_TEXT = "Choose a UTF-8 text file"
_BAD_PDF = "Choose an unencrypted PDF with selectable text"
_BAD_IMAGE = "Choose a still JPEG, PNG or WebP up to 16 megapixels"
_UNSUPPORTED = "Choose TXT, MD, CSV, JSON, PDF, JPEG, PNG or WebP"


def _contents(name, content):
    if (
        not isinstance(name, str)
        or not 1 <= len(name) <= 255
        or re.search(r"[/\\:\x00-\x1f]", name)
    ):
        raise ValueError(_UNSUPPORTED)
    ext = name.rpartition(".")[2].lower()
    if not name.rpartition(".")[0] or ext not in {*_TEXT, *_FORMATS, "pdf"}:
        raise ValueError(_UNSUPPORTED)
    if not isinstance(content, str) or not content:
        raise ValueError(_BAD)
    if len(content) > ((_LIMIT + 2) // 3) * 4:
        raise ValueError(_LARGE)
    try:
        data = base64.b64decode(content, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError(_BAD) from None
    if len(data) > _LIMIT:
        raise ValueError(_LARGE)
    if base64.b64encode(data).decode("ascii") != content:
        raise ValueError(_BAD)
    return ext, data


def _pdf(data):
    import pypdf

    # Limit decompression and disable external decoders in this worker.
    sys.addaudithook(_deny_external_helpers)
    if hasattr(pypdf, "overwrite_configuration"):
        config = pypdf.get_configuration()
        limits = {
            "maximum_declared_stream_length": 8 * 1024**2,
            "array_based_stream_maximum_output_length": 8 * 1024**2,
            "zlib_maximum_output_length": 8 * 1024**2,
            "lzw_maximum_output_length": 8 * 1024**2,
            "run_length_maximum_output_length": 8 * 1024**2,
            "brotli_maximum_output_length": 8 * 1024**2,
            "stream_decoding_work_maximum_length": 32 * 1024**2,
            "page_tree_maximum_entries": 2000,
            "jbig2dec_binary": None,
        }
        pypdf.overwrite_configuration(**{k: v for k, v in limits.items() if hasattr(config, k)})

    if not data.startswith(b"%PDF-"):
        raise ValueError(_BAD_PDF)
    doc = pypdf.PdfReader(io.BytesIO(data), strict=True)
    if doc.is_encrypted:
        raise ValueError(_BAD_PDF)
    text = ""
    for i, page in enumerate(doc.pages):
        if i >= _PAGES or len(text) > _PREVIEW:
            return text, True
        text += ("\n\n" if text else "") + (page.extract_text() or "").strip()
    return text, len(text) > _PREVIEW


def _image(ext, data):
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data), formats=[_FORMATS[ext]]) as source:
        if source.width * source.height > _PIXELS or getattr(source, "is_animated", False):
            raise ValueError(_BAD_IMAGE)
        source.thumbnail((2000, 2000))
        image = ImageOps.exif_transpose(source)
        if "A" in image.getbands() or "transparency" in image.info:
            rgba = image.convert("RGBA")
            image = Image.new("RGB", rgba.size, "white")
            image.paste(rgba, mask=rgba.getchannel("A"))
        # Only send bounded, normalised pixels to OCR. Drop all attached metadata.
        pixels = image.convert("L")
        pixels.info.clear()
        buf = io.BytesIO()
        pixels.save(buf, format="PNG")
        return buf.getvalue()


def _deny_external_helpers(event, _args):
    # PDF filters must not launch external decoders or fetch remote resources.
    if event in ("subprocess.Popen", "os.system", "socket.connect", "socket.getaddrinfo"):
        raise ValueError(_BAD)


def _decode(pipe, ext, data):
    # Avoid exposing document contents in parser warnings or tracebacks.
    logging.disable(logging.CRITICAL)
    warnings.filterwarnings("ignore")
    try:
        if sys.platform.startswith("linux"):
            import resource

            maximum = 512 * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (maximum, maximum))
        if ext == "pdf":
            text, clipped = _pdf(data)
            pipe.send_bytes((b"+" if clipped else b"=") + text[:_PREVIEW].encode())
        else:
            pipe.send_bytes(b"=" + _image(ext, data))
    except Exception:  # noqa: BLE001 - prevent parser messages leaking private document content
        pipe.send_bytes(b"!")
    finally:
        pipe.close()


def _isolated(ext, data):
    # A fresh process prevents malformed PDFs and compressed images from blocking
    # the server indefinitely. The parent only accepts bytes, never pickled output.
    ctx = multiprocessing.get_context("spawn")
    reader, writer = ctx.Pipe(duplex=False)
    child = ctx.Process(target=_decode, args=(writer, ext, data), daemon=True)
    invalid = _BAD_PDF if ext == "pdf" else _BAD_IMAGE
    with reader, writer:
        try:
            child.start()
            writer.close()
            if not reader.poll(6):
                raise ValueError(_TIMEOUT)
            value = reader.recv_bytes(5 * 1024 * 1024)
            if value[:1] not in (b"=", b"+"):
                raise ValueError(invalid)
            return value[1:], value[:1] == b"+"
        except (OSError, EOFError, RuntimeError, AssertionError):
            raise ValueError(invalid) from None
        finally:
            if child.pid:
                child.join(0.1)
                if child.is_alive():
                    child.kill()
                    child.join()
            child.close()


def _tesseract():
    # Ignore the working directory, including Windows' implicit current-dir search.
    name = "tesseract.exe" if os.name == "nt" else "tesseract"
    paths = [Path(p.strip('"')) for p in os.get_exec_path()]
    if os.name == "nt" and os.getenv("ProgramFiles"):
        paths.append(Path(os.environ["ProgramFiles"]) / "Tesseract-OCR")
    elif sys.platform == "darwin":
        paths.extend([Path("/opt/homebrew/bin"), Path("/usr/local/bin")])
    cwd = Path.cwd()
    for folder in paths:
        path = folder / name
        if (
            path.is_absolute()
            and path.is_file()
            and path.parent != cwd
            and (cwd.parent == cwd or not path.resolve().is_relative_to(cwd))
            and os.access(path, os.X_OK)
        ):
            return str(path)
    raise ValueError(_OCR)


def _recognize(pixels):
    binary = _tesseract()
    env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "LANG"}}
    env["OMP_THREAD_LIMIT"] = "1"

    def run(*args, data=b"", timeout):
        return subprocess.run(
            [binary, *args],
            shell=False,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            env=env,
            cwd=str(Path(binary).parent),
            check=True,
        ).stdout

    try:
        installed = run("--list-langs", timeout=1).decode().splitlines()
        langs = "+".join(x for x in ("chi_sim", "chi_tra", "eng") if x in installed)
        if not langs:
            raise ValueError(_OCR)
        return run("stdin", "stdout", "-l", langs, data=pixels, timeout=5).decode()
    except subprocess.TimeoutExpired:
        raise ValueError(_TIMEOUT) from None
    except (OSError, subprocess.SubprocessError, UnicodeError):
        raise ValueError(_OCR) from None


def extract(*, name, content):
    """Return a short, untrusted text preview to an authenticated editor."""
    if not _SLOT.acquire(blocking=False):
        raise ValueError(_BUSY)
    try:
        ext, data = _contents(name, content)
        clipped = False
        if ext in _TEXT:
            kind = "text"
            try:
                text = data.decode("utf-8-sig")
            except UnicodeError:
                raise ValueError(_BAD_TEXT) from None
            if re.search(r"[\x00-\x08\x0b\x0e-\x1f]", text):
                raise ValueError(_BAD_TEXT)
        else:
            value, clipped = _isolated(ext, data)
            kind = "pdf" if ext == "pdf" else "image"
            text = value.decode() if ext == "pdf" else _recognize(value)
        # Keep visible text and whitespace, strip embedded control and bidi overrides.
        text = re.sub(r"[\x00-\x08\x0b\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]", "", text).strip()
        if not text:
            raise ValueError(_EMPTY)
        return {"text": text[:_PREVIEW], "truncated": clipped or len(text) > _PREVIEW, "kind": kind}
    finally:
        _SLOT.release()
