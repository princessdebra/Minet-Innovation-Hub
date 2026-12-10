"""The text of a PDF, including scanned ones.

A scan is a picture of each page with no text behind it, so neither Minet nor OpenMAIC can
read it. On Windows the pages are read with the recogniser built into the system (on this
computer; nothing is sent anywhere) and the result is kept, so each file is read only once.
"""
from __future__ import annotations

import hashlib
import io
import logging
import subprocess
import sys
import tempfile
from pathlib import Path

from .. import config

log = logging.getLogger("minet.lms.ocr")

SCRIPT = Path(__file__).with_name("ocr_windows.ps1")
CACHE = config.BACKEND_ROOT / "var" / "ocr"
SPARSE = 300            # fewer characters a page than this and the file is probably a scan
MAX_PAGES = 120


def _recognise(reader) -> str:
    if sys.platform != "win32":
        return ""
    with tempfile.TemporaryDirectory(prefix="minet-ocr-") as folder:
        for number, page in enumerate(reader.pages[:MAX_PAGES]):
            try:
                for part, image in enumerate(page.images):
                    picture = image.image
                    if picture.width < 300 or picture.height < 100:      # logos and rules
                        continue
                    picture = picture.convert("L").rotate(-page.rotation, expand=True)
                    picture.thumbnail((2600, 2600))                       # the recogniser's limit
                    picture.save(Path(folder) / f"p{number:04}-{part:03}.png")
            except Exception as exc:  # noqa: BLE001 - an image format Pillow cannot open
                log.warning("Page %s could not be read for text recognition: %s", number + 1, exc)
        done = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
             "-Folder", folder], capture_output=True, timeout=900,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode != 0:
        log.warning("Text recognition failed: %s", done.stderr.decode("utf-8", "replace")[:500])
        return ""
    return done.stdout.decode("utf-8-sig", "replace").replace("\r\n", "\n").strip()


def pdf_text(payload: bytes) -> tuple[str, bool]:
    """(text, whether it had to be recognised from pictures of the pages)."""
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(payload))
    pages = len(reader.pages)
    text = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    if len(text) >= SPARSE * pages:
        return text, False
    kept = CACHE / f"{hashlib.sha256(payload).hexdigest()}.txt"
    if kept.is_file():
        found = kept.read_text(encoding="utf-8")
    else:
        found = _recognise(reader)
        if found:
            CACHE.mkdir(parents=True, exist_ok=True)
            kept.write_text(found, encoding="utf-8")
    return (found, True) if len(found) > len(text) * 1.5 else (text, False)
