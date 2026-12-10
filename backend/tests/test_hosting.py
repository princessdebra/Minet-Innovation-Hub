"""What hosting relies on: the website is served by the API, the site's address is allowed,
and the video slides use the font bundled with Minet."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import main
from app.media import assemble


def _site(tmp_path: Path) -> TestClient:
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('site')")
    (tmp_path / "index.html").write_text("<html>the app</html>")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    application = FastAPI()

    @application.get("/api/ping")
    def ping():
        return {"ok": True}

    main.mount_website(application, tmp_path)
    return TestClient(application)


def test_the_api_serves_the_built_website(tmp_path):
    client = _site(tmp_path)
    assert client.get("/api/ping").json() == {"ok": True}              # the API still wins
    assert client.get("/assets/app.js").text == "console.log('site')"
    assert client.get("/favicon.svg").text == "<svg/>"
    for page in ("/", "/learn", "/learn/courses/12", "/admin/course-studio"):
        r = client.get(page)
        assert r.status_code == 200 and "the app" in r.text, page      # the browser router takes over
    assert client.get("/api/nothing-here").status_code == 404           # an API typo is not the website


def test_the_website_cannot_be_used_to_read_other_files(tmp_path):
    (tmp_path.parent / "secret.txt").write_text("private")
    client = _site(tmp_path)
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt"):
        assert "private" not in client.get(path).text, path


def test_the_sites_own_address_is_allowed(monkeypatch):
    monkeypatch.setenv("APP_BASE_URL", "https://hub.example.com/")
    monkeypatch.setenv("CORS_ORIGINS", "https://other.example.com, http://10.0.0.5:8080/")
    origins = main._allowed_origins()
    assert {"https://hub.example.com", "https://other.example.com", "http://10.0.0.5:8080",
            "http://localhost:5173"} <= set(origins)


def test_video_slides_use_the_bundled_font():
    for weight in ("regular", "light", "bold"):
        font = assemble._font(weight, 30)
        assert Path(font.path).parent == assemble.FONT_DIR, weight
    assert (assemble.FONT_DIR / "OFL.txt").is_file()                    # the font's licence travels with it


def test_service_addresses_are_reachable_from_inside_docker(monkeypatch):
    """One .env works on the host and in containers: local addresses change only when RUNNING_IN_DOCKER is set."""
    from app.config import docker_reachable
    from app.media import narration

    monkeypatch.delenv("RUNNING_IN_DOCKER", raising=False)
    assert docker_reachable("http://127.0.0.1:3000") == "http://127.0.0.1:3000"    # on the host: untouched

    monkeypatch.setenv("RUNNING_IN_DOCKER", "true")
    assert docker_reachable("http://127.0.0.1:3000") == "http://host.docker.internal:3000"
    assert docker_reachable("http://localhost:8880/v1") == "http://host.docker.internal:8880/v1"
    assert docker_reachable("https://ai.example.com/v1") == "https://ai.example.com/v1"   # other hosts untouched
    assert docker_reachable("http://db:3306") == "http://db:3306"
    assert docker_reachable("") == ""

    monkeypatch.setenv("KOKORO_URL", "http://127.0.0.1:8880/v1")
    assert narration.voice_url() == "http://host.docker.internal:8880/v1"
