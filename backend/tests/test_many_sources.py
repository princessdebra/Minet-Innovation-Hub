"""More source files than OpenMAIC accepts in one run."""
from types import SimpleNamespace

from app.jobs import tasks


def test_extra_sources_are_sent_as_one_file(monkeypatch):
    uploads = []
    files = {n: SimpleNamespace(asset_id=n, deleted_at=None, openmaic_material_id=None,
                                extraction_status=None, id=n) for n in range(1, 8)}
    storage = SimpleNamespace(exists=lambda key: True, read_bytes=lambda key: f"Text of {key}".encode())
    db = SimpleNamespace(
        commit=lambda: None,
        get=lambda model, n: files[n] if model is tasks.SourceMaterial else SimpleNamespace(
            storage_key=f"file{n}", original_filename=f"file{n}.md", mime_type="text/markdown"))

    def upload(**kwargs):
        uploads.append(kwargs)
        return SimpleNamespace(material_id=f"mat{len(uploads)}", extraction=None)

    monkeypatch.setattr(tasks, "get_storage", lambda: storage)
    client = SimpleNamespace(material_extensions=lambda: {".md"}, upload_material=upload)
    ids = tasks._upload_materials(db, SimpleNamespace(id=1, material_ids=list(files)), client)
    assert len(ids) == tasks.MAX_FILES == len(uploads)
    combined = uploads[-1]["payload"].decode()
    assert all(f"Text of file{n}" in combined for n in (5, 6, 7))


def test_a_run_stopped_by_an_oversized_material_is_not_resumed():
    view = SimpleNamespace(status="failed", error="... more than the 100 MB a material may keep; split")
    client = SimpleNamespace(get_job=lambda run: view)
    assert tasks._resume_run(None, SimpleNamespace(id=1, openmaic_job_id="run-1"), client) is False


def test_a_picture_heavy_pdf_is_sent_as_text(monkeypatch):
    monkeypatch.setattr(tasks, "pdf_text", lambda payload: ("The words", False))
    monkeypatch.setattr(tasks, "_picture_bytes", lambda payload: tasks.MAX_PICTURE_BYTES + 1)
    assert tasks._text_instead("guide.pdf", b"") == "The words"
    monkeypatch.setattr(tasks, "_picture_bytes", lambda payload: 1000)
    assert tasks._text_instead("guide.pdf", b"") == ""
