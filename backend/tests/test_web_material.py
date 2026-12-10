"""Pasted text and linked pages as source material. No test touches the real network."""
from __future__ import annotations

import gzip

import httpx
import pytest
from helpers import ALEX, admin_client, login

from app.integrations import web_material as web
from app.storage import get_storage
from app.db import SessionLocal
from app.lms_models import Course, MediaAsset, SourceMaterial

ADMIN = "/api/lms/admin"
PUBLIC_IP = "93.184.216.34"
PARAGRAPH = "Claims triage sorts new claims by urgency and complexity. " * 12
HTML = (f"<html><head><title>Triage guide</title><script>secret()</script></head><body>"
        f"<nav>Menu</nav><svg><title>Icon label</title></svg><main><h1>Triage</h1><p>{PARAGRAPH}</p><ul><li>First step</li></ul></main>"
        f"<footer>Cookies</footer></body></html>")


def public(host, port):
    return [PUBLIC_IP]


def serve(handler, resolver=public, link="https://example.org/guide"):
    return web.fetch_page(link, resolver=resolver, transport=httpx.MockTransport(handler))


def test_links_are_found_without_sentence_punctuation():
    text = ("See https://example.org/a, (www.example.org/b). Wiki: "
            "https://en.wikipedia.org/wiki/Risk_(finance). Again https://example.org/a#top\n"
            "Mail someone@www.example.org")
    assert web.find_links(text) == ["https://example.org/a", "https://www.example.org/b",
                                    "https://en.wikipedia.org/wiki/Risk_(finance)"]


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.5", "192.168.1.1", "172.16.0.1", "169.254.169.254", "100.64.0.1",
    "0.0.0.0", "224.0.0.1", "::1", "fe80::1", "fd00::1", "::ffff:127.0.0.1", "2002:7f00:1::",
    "64:ff9b::a00:1", "not-an-address"])
def test_private_and_special_addresses_are_not_public(address):
    assert not web.is_public_address(address)


def test_public_addresses_are_accepted():
    assert web.is_public_address(PUBLIC_IP)
    assert web.is_public_address("2606:4700:4700::1111")


@pytest.mark.parametrize("link", [
    "http://127.0.0.1/", "http://localhost/", "http://[::1]/", "http://2130706433/",
    "http://192.168.0.1/router", "http://169.254.169.254/latest/meta-data/"])
def test_local_links_are_never_requested(link):
    def handler(request):
        raise AssertionError("a private address was requested")
    page = web.fetch_page(link, transport=httpx.MockTransport(handler))
    assert not page.ok


@pytest.mark.parametrize("link", [
    "ftp://example.org/file", "file:///etc/passwd", "http://example.org:3000/",
    "https://user:pw@example.org/"])
def test_other_schemes_ports_and_credentials_are_refused(link):
    def handler(request):
        raise AssertionError("a refused link was requested")
    assert not serve(handler, link=link).ok


def test_a_host_with_any_private_address_is_refused():
    page = serve(lambda r: httpx.Response(200), resolver=lambda h, p: [PUBLIC_IP, "10.0.0.1"])
    assert not page.ok and "private" in page.error


def test_the_connection_goes_to_the_checked_address():
    seen = {}

    def handler(request):
        seen.update(host=request.url.host, header=request.headers["host"],
                    sni=request.extensions.get("sni_hostname"))
        return httpx.Response(200, headers={"content-type": "text/html"},
                              stream=httpx.ByteStream(HTML.encode()))

    page = serve(handler)
    assert seen == {"host": PUBLIC_IP, "header": "example.org", "sni": "example.org"}
    assert page.ok and page.title == "Triage guide"
    assert "Claims triage" in page.text and "- First step" in page.text
    assert not any(word in page.text for word in ("secret", "Menu", "Cookies"))


def test_a_redirect_to_a_private_address_is_not_followed():
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://internal.example/admin"})

    page = serve(handler, resolver=lambda h, p: ["10.1.1.1"] if h == "internal.example" else [PUBLIC_IP])
    assert not page.ok and "private" in page.error and len(calls) == 1


def test_endless_redirects_stop():
    page = serve(lambda r: httpx.Response(302, headers={"location": "/again"}))
    assert not page.ok and "too many" in page.error


def test_oversized_and_compressed_bomb_pages_are_dropped(monkeypatch):
    monkeypatch.setattr(web, "MAX_PAGE_BYTES", 10_000)
    plain = serve(lambda r: httpx.Response(200, headers={"content-type": "text/plain"},
                                           stream=httpx.ByteStream(b"a" * 20_000)))
    bomb = serve(lambda r: httpx.Response(
        200, headers={"content-type": "text/plain", "content-encoding": "gzip"},
        stream=httpx.ByteStream(gzip.compress(b"a" * 5_000_000))))
    assert not plain.ok and "too large" in plain.error
    assert not bomb.ok and "too large" in bomb.error


def test_the_document_fits_the_ai_limit_and_keeps_the_pasted_text():
    pages = [web.Page("https://a.example/", True, text="short page " * 30),
             web.Page("https://b.example/", True, text="long line\n" * 20_000),
             web.Page("https://c.example/", False, error="nope")]
    document, report = web.compose("Title", "My own notes", pages)
    assert len(document) <= web.MAX_DOCUMENT_CHARS + 1 and "My own notes" in document
    assert report[0]["chars_used"] == report[0]["chars_found"]
    assert 40_000 < report[1]["chars_used"] < report[1]["chars_found"]
    assert report[2]["chars_used"] == 0


@pytest.fixture
def course():
    client = admin_client()
    created = client.post(f"{ADMIN}/courses", json={"title": "Pasted material test course"})
    assert created.status_code == 201, created.text
    course_id = created.json()["id"]
    yield client, course_id
    with SessionLocal() as db:
        db.query(SourceMaterial).filter_by(course_id=course_id).delete()
        db.query(MediaAsset).filter_by(course_id=course_id).delete()
        db.delete(db.get(Course, course_id))
        db.commit()
    get_storage().delete_prefix(f"courses/{course_id}")


def test_pasted_text_and_pages_become_one_material(course, monkeypatch):
    client, course_id = course
    monkeypatch.setattr(web, "fetch_pages", lambda links: [
        web.Page(links[0], True, title="Guide", text="Page words. " * 40),
        web.Page(links[1], False, error="The site could not be found.")])
    r = client.post(f"{ADMIN}/courses/{course_id}/materials/text", json={
        "title": "Claims / basics", "text": "Notes https://a.example/x and https://b.example/y"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["material"]["asset"]["filename"] == "Claims - basics.md"
    assert [link["ok"] for link in body["links"]] == [True, False]
    saved = client.get(body["material"]["asset"]["url"]).text
    assert "Page words." in saved and "Notes https://a.example/x" in saved


def test_nothing_is_added_when_only_unreadable_links_were_pasted(course, monkeypatch):
    client, course_id = course
    monkeypatch.setattr(web, "fetch_pages",
                        lambda links: [web.Page(u, False, error="refused") for u in links])
    r = client.post(f"{ADMIN}/courses/{course_id}/materials/text",
                    json={"text": "https://a.example/x"})
    assert r.status_code == 422
    assert client.get(f"{ADMIN}/courses/{course_id}/materials").json() == []


def test_too_many_links_and_employees_are_refused(course):
    client, course_id = course
    many = "\n".join(f"https://example.org/{i}" for i in range(web.MAX_LINKS + 1))
    url = f"{ADMIN}/courses/{course_id}/materials/text"
    assert client.post(url, json={"text": many}).status_code == 422
    assert login(*ALEX).post(url, json={"text": "hello"}).status_code == 403
