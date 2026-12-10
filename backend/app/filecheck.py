"""Check that an uploaded file really is what its name says, before it is kept.

A client chooses the file name and the declared type, so neither is trusted. The first bytes of
the file (its signature) must match the extension, executables are refused whatever they are
called, and an optional ClamAV daemon can scan the file too (CLAMAV_HOST, off by default).
"""
from __future__ import annotations

import os
import socket
import struct
import zipfile
from pathlib import Path
from typing import Optional

from . import config

EXECUTABLE_SIGNATURES = (
    (b"MZ", "a Windows program"), (b"\x7fELF", "a Linux program"),
    (b"\xcf\xfa\xed\xfe", "a macOS program"), (b"\xfe\xed\xfa\xcf", "a macOS program"),
    (b"\xca\xfe\xba\xbe", "a program"), (b"#!", "a script"),
)
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"          # legacy Word, Excel and PowerPoint
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
OOXML = {".docx": "word/", ".pptx": "ppt/", ".xlsx": "xl/"}
TEXT = {".txt", ".md", ".markdown", ".csv", ".vtt", ".srt", ".json"}
IMAGES = {
    ".png": (b"\x89PNG\r\n\x1a\n",), ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",),
    ".gif": (b"GIF87a", b"GIF89a"), ".webp": (b"RIFF",),
}


class UnsafeFile(ValueError):
    """The message is safe to show to the person uploading."""


def _text_like(head: bytes) -> bool:
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
    except UnicodeDecodeError as exc:
        if exc.start < len(head) - 4:       # a multi-byte character cut by the sample is fine
            return False
    return True


def check_file(path: Path, filename: str, *, images_only: bool = False) -> None:
    """Raise UnsafeFile if the stored file at `path` is not what `filename` says it is."""
    ext = Path(filename).suffix.lower()
    with open(path, "rb") as fh:
        head = fh.read(8192)
        if fh.read(1) == b"" and EICAR in head:
            raise UnsafeFile("This file was rejected as a malware test file.")
    if not head:
        raise UnsafeFile("This file is empty.")
    for signature, what in EXECUTABLE_SIGNATURES:
        if head.startswith(signature) and not (signature == b"#!" and ext in TEXT):
            raise UnsafeFile(f"This file is {what}, not a document. It was not kept.")

    if ext in IMAGES:
        if not head.startswith(IMAGES[ext]) or (ext == ".webp" and head[8:12] != b"WEBP"):
            raise UnsafeFile(f"This is not a real {ext.lstrip('.').upper()} image.")
    elif images_only:
        raise UnsafeFile("Use a PNG, JPEG, WebP or GIF image.")
    elif ext == ".pdf":
        if b"%PDF-" not in head[:1024]:
            raise UnsafeFile("This is not a real PDF.")
    elif ext in OOXML:
        try:
            with zipfile.ZipFile(path) as archive:
                names = archive.namelist()
        except zipfile.BadZipFile:
            raise UnsafeFile(f"This is not a real {ext.lstrip('.').upper()} file.") from None
        if "[Content_Types].xml" not in names or not any(n.startswith(OOXML[ext]) for n in names):
            raise UnsafeFile(f"This is not a real {ext.lstrip('.').upper()} file.")
    elif ext in (".doc", ".ppt", ".xls"):
        if not head.startswith(OLE):
            raise UnsafeFile(f"This is not a real {ext.lstrip('.').upper()} file.")
    elif ext in TEXT or ext in (".html", ".htm"):
        if not _text_like(head):
            raise UnsafeFile("This looks like a binary file, not text.")
    # Other types (audio, video) are validated by the media tools that read them.
    scan_with_clamav(path)


def scan_with_clamav(path: Path) -> None:
    """Scan with a ClamAV daemon when CLAMAV_HOST is set. Raises UnsafeFile if infected, and
    (unless CLAMAV_FAIL_OPEN=true) when the scanner cannot be reached."""
    host = os.getenv("CLAMAV_HOST", "").strip()
    if not host:
        return
    port = config._int("CLAMAV_PORT", 3310)
    try:
        with socket.create_connection((host, port), timeout=30) as sock, open(path, "rb") as fh:
            sock.sendall(b"zINSTREAM\0")
            while chunk := fh.read(64 * 1024):
                sock.sendall(struct.pack("!I", len(chunk)) + chunk)
            sock.sendall(struct.pack("!I", 0))
            reply = sock.makefile("rb").read().decode("utf-8", "replace")
    except OSError:
        if config._flag("CLAMAV_FAIL_OPEN", False):
            return
        raise UnsafeFile("The virus scanner is not available, so this file was not kept.") from None
    if "FOUND" in reply:
        raise UnsafeFile("The virus scanner found a threat in this file. It was not kept.")


def check_stored(storage, stored, filename: str, **options) -> Optional[str]:
    """Check a just-stored file; on failure delete it and return the reason."""
    try:
        check_file(storage.path(stored.storage_key), filename, **options)
    except UnsafeFile as exc:
        storage.delete(stored.storage_key)
        return str(exc)
    return None
