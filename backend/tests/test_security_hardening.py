"""Fixes from the December 2026 security assessment."""
import io
import zipfile

import pytest
from helpers import admin_client

from app import filecheck, ratelimit
from app.filecheck import UnsafeFile
from app.main import app
from app.textclean import clean_text
from fastapi.testclient import TestClient

client = admin_client()
ADMIN = "/api/lms/admin"


def idea(**over):
    body = {"title": "A clear title", "problem": "Who experiences the problem and when?",
            "solution": "Something done differently", "expected_value": "Speed", "horizon": "Core",
            "type_ids": [1], "submit": False}
    return {**body, **over}


def test_idea_text_is_cleaned_and_unknown_fields_refused():
    r = client.post("/api/ideas", json=idea(title="Safe <script>alert(1)</script> title\u0000"))
    assert r.status_code == 201, r.text
    saved = client.get(f"/api/ideas/{r.json()['id']}").json()
    assert "<script" not in saved["title"] and "\u0000" not in saved["title"]
    assert "alert(1)" in saved["title"]                      # only the markup goes
    client.delete(f"/api/ideas/{r.json()['id']}")
    extra = client.post("/api/ideas", json=idea(is_admin=True, role="SuperAdmin"))
    assert extra.status_code == 422


def test_clean_text_keeps_ordinary_writing():
    assert clean_text("Cut cost by 5 < 10 days, and 3 > 2") == "Cut cost by 5 < 10 days, and 3 > 2"
    assert clean_text("line one\nline two\ttabbed") == "line one\nline two\ttabbed"
    assert "javascript:" not in clean_text("click javascript:alert(1)")


def test_headers_and_hidden_files():
    api = client.get("/api/health")
    assert api.headers["content-security-policy"].startswith("default-src 'none'")
    assert api.headers["x-frame-options"] == "DENY"
    secure = TestClient(app, base_url="https://testserver").get("/api/health")
    assert "max-age" in secure.headers["strict-transport-security"]


def test_burst_of_anonymous_requests_is_limited(monkeypatch):
    monkeypatch.setattr(ratelimit, "ANONYMOUS_PER_MINUTE", 5)
    ratelimit._hits.clear()
    anonymous = TestClient(app)
    codes = [anonymous.get("/api/me").status_code for _ in range(8)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429] * 3
    ratelimit._hits.clear()


def make(path, payload):
    path.write_bytes(payload)
    return path


def test_files_must_match_their_extension(tmp_path):
    with pytest.raises(UnsafeFile):
        filecheck.check_file(make(tmp_path / "a.pdf", b"MZ\x90\x00" + b"\x00" * 100), "fake-invoice.pdf")
    with pytest.raises(UnsafeFile):
        filecheck.check_file(make(tmp_path / "b.pdf", b"just some text"), "notes.pdf")
    with pytest.raises(UnsafeFile):
        filecheck.check_file(make(tmp_path / "c.txt", filecheck.EICAR), "eicar.txt")
    with pytest.raises(UnsafeFile):
        filecheck.check_file(make(tmp_path / "d.png", b"%PDF-1.4"), "image.png")
    with pytest.raises(UnsafeFile):
        filecheck.check_file(make(tmp_path / "e.docx", b"PK\x03\x04junk"), "brief.docx")
    filecheck.check_file(make(tmp_path / "f.pdf", b"%PDF-1.7\n..."), "ok.pdf")
    filecheck.check_file(make(tmp_path / "g.md", "# Héllo\nbody".encode()), "ok.md")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<x/>")
        archive.writestr("word/document.xml", "<x/>")
    filecheck.check_file(make(tmp_path / "h.docx", buffer.getvalue()), "ok.docx")


def test_a_program_renamed_to_pdf_is_refused_on_upload():
    course = client.post(f"{ADMIN}/courses", json={"title": "Upload check (test)"}).json()
    try:
        r = client.post(f"{ADMIN}/courses/{course['id']}/materials",
                        files={"file": ("fake-invoice.pdf", b"MZ\x90\x00" + b"\x00" * 200, "application/pdf")})
        assert r.status_code == 422, r.text
        assert client.get(f"{ADMIN}/courses/{course['id']}/materials").json() == []
    finally:
        from test_lms import _delete_course
        _delete_course(course["id"])


def test_a_missing_file_is_not_answered_with_the_website():
    assert client.get("/.env").status_code == 404
    assert client.get("/backup.sql").status_code == 404
    assert client.get("/learn/courses/1").status_code == 200       # pages still load
