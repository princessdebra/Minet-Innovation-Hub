"""The generator's narration is cleaned up, and a rewrite that invents things is not used."""
from app.media import narration_edit as ed

OLD = ("Hello, I'm Dr. Hart. There is no dense mathematics today. Claims routing saves 14 percent "
       "of handling time. " + "Teams still check each result before it is sent to the client. " * 4)
GOOD = ("Claims routing saves 14 percent of handling time. "
        + "Teams still check each result before it is sent to the client. " * 4).strip()


def _model(monkeypatch, rewrite, added):
    monkeypatch.setattr(ed.llm, "ask_text", lambda system, user, **kw: rewrite)
    monkeypatch.setattr(ed.llm, "ask_json", lambda system, user, **kw: {"added": added})


def test_a_clean_rewrite_is_used(monkeypatch):
    _model(monkeypatch, GOOD, [])
    assert ed.edit(OLD) == GOOD


def test_an_invented_statement_or_figure_means_the_original_less_its_leftovers(monkeypatch):
    for rewrite, added in ((GOOD, ["Something new."]), (GOOD.replace("14", "40"), [])):
        _model(monkeypatch, rewrite, added)
        kept = ed.edit(OLD)
        assert "14 percent" in kept and "Dr. Hart" not in kept and "mathematics" not in kept


def test_an_added_sentence_is_cut_out_when_no_attempt_is_clean(monkeypatch):
    extra = "Insurers everywhere should adopt this at once."
    _model(monkeypatch, f"{GOOD} {extra}", [extra])
    assert ed.edit(OLD) == GOOD


def test_length_follows_the_planned_minutes():
    assert ed.factor(4500, 25) == 0.75 and ed.factor(1000, 25) == 1.0 and ed.factor(9000, 10) == ed.SHORTEST
