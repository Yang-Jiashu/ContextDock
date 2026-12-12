"""No model credentials, browser services or installed OCR are needed."""

import base64
import io
import os
import subprocess
from types import SimpleNamespace

import pytest
from PIL import Image, PngImagePlugin
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from contextdock import extract


def read(name, data):
    return extract.extract(name=name, content=base64.b64encode(data).decode("ascii"))


def pdf(count=1, *, password=None):
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject(k): NameObject(v)
            for k, v in (("/Type", "/Font"), ("/Subtype", "/Type1"), ("/BaseFont", "/Helvetica"))
        }
    )
    for n in range(count):
        page = writer.add_blank_page(width=200, height=200)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 14 Tf 12 60 Td (Hello #{n}) Tj ET".encode())
        page.replace_contents(stream)
    if password is not None:
        writer.encrypt(password)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize("ext", ["TXT", "md", "CSV", "json"])
def test_utf8_and_plain_text(ext):
    text = "摘要\n<script>x</script>"
    assert read(f"清单.{ext}", ("\ufeff" + text + "\u202e").encode()) == {
        "text": text,
        "truncated": False,
        "kind": "text",
    }


def test_preview_limit():
    result = read("x.txt", ("中" * 14000).encode())
    assert result["truncated"] and len(result["text"]) == 12000


@pytest.mark.parametrize("name", ["../x.txt", r"c:\doc.csv", ".txt", "foo.mp4", None, 1, "x\n.txt"])
def test_reject_paths_and_unknown_extensions(name):
    with pytest.raises(ValueError, match="Choose TXT"):
        read(name, b"private")


@pytest.mark.parametrize("encoded", ["%%", None, "", "QR==", "x", "😐", "YQ==\n", [], {}])
def test_bad_base64(encoded):
    with pytest.raises(ValueError, match="Unable to read"):
        extract.extract(name="test.txt", content=encoded)


@pytest.mark.parametrize("value", [b"\x00", b"\x1f", b"\xff"])
def test_binary_input(value):
    with pytest.raises(ValueError, match="UTF-8"):
        read("x.csv", value)


def test_bytes_limit_including_padding_and_busy_slot():
    with pytest.raises(ValueError, match="4 MiB"):
        read("one.txt", b"!" * (extract._LIMIT + 1))
    with pytest.raises(ValueError, match="4 MiB"):
        read("two.txt", b"!" * (extract._LIMIT + 3))
    with extract._SLOT, pytest.raises(ValueError, match="Another file"):
        read("three.md", b"!")


def test_pdf_and_page_limit():
    result = read("report.pdf", pdf(11))
    assert result["kind"] == "pdf"
    assert result["truncated"]
    assert "Hello #9" in result["text"]
    assert "Hello #10" not in result["text"]


def test_encrypted_pdf_and_parser_failures(capfd):
    for content in [pdf(password="test"), b"%PDF-1.6\nprivate", b"private"]:
        with pytest.raises(ValueError, match="unencrypted PDF"):
            read("report.pdf", content)
    assert "private" not in str(capfd.readouterr())


def test_ocr_receives_reencoded_pixels_without_metadata(monkeypatch):
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Author", "private")
    file = io.BytesIO()
    Image.new("RGBA", (30, 32)).save(file, format="PNG", pnginfo=metadata)
    data = file.getvalue()
    assert b"private" in data

    def fake(pixels):
        assert b"private" not in pixels
        normalized = Image.open(io.BytesIO(pixels))
        assert normalized.mode == "L" and normalized.size == (30, 32)
        return "OCR answer"

    monkeypatch.setattr(extract, "_recognize", fake)
    result = read("scan.png", data)
    assert result == {"text": "OCR answer", "kind": "image", "truncated": False}
    with pytest.raises(ValueError, match="still JPEG"):
        read("mismatch.jpg", data)


def test_oversized_image_rejected_before_decode(monkeypatch):
    monkeypatch.setattr(extract, "_PIXELS", 8)
    file = io.BytesIO()
    Image.new("L", (3, 3)).save(file, format="PNG")
    with pytest.raises(ValueError, match="16 megapixels"):
        extract._image("png", file.getvalue())


def test_tesseract_call_has_no_user_paths_or_tokens(monkeypatch, tmp_path):
    exe = str(tmp_path / "fake")
    monkeypatch.setattr(extract, "_tesseract", lambda: exe)
    monkeypatch.setenv("OPENAI_API_KEY", "never pass")
    calls = []

    def run(command, **kw):
        assert not kw["shell"] and kw["check"]
        assert kw["stderr"] == subprocess.DEVNULL
        assert "OPENAI_API_KEY" not in kw["env"]
        calls.append((command, kw["input"]))
        if len(calls) == 1:
            return SimpleNamespace(stdout=b"chi_sim\neng\nhidden\n")
        return SimpleNamespace(stdout=b"test")

    monkeypatch.setattr(extract.subprocess, "run", run)
    assert extract._recognize(b"pixels") == "test"
    assert calls == [
        ([exe, "--list-langs"], b""),
        ([exe, "stdin", "stdout", "-l", "chi_sim+eng"], b"pixels"),
    ]


def test_no_ocr_in_current_folder(monkeypatch, tmp_path):
    path = tmp_path / ("tesseract.exe" if os.name == "nt" else "tesseract")
    path.touch(mode=0o700)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(os, "get_exec_path", lambda: ["", ".", str(tmp_path)])
    try:
        # macOS/Windows may have an independent system install.
        assert extract._tesseract() != str(path)
    except ValueError as exc:
        assert "Tesseract" in str(exc)


def test_ocr_timeout_is_private(monkeypatch):
    monkeypatch.setattr(extract, "_tesseract", lambda: "fake")

    def fail(*args, **kwargs):
        raise subprocess.TimeoutExpired("private", 1)

    monkeypatch.setattr(extract.subprocess, "run", fail)
    with pytest.raises(ValueError, match="timed out") as exc:
        extract._recognize(b"pixels")
    assert "private" not in str(exc.value)
