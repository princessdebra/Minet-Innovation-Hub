"""Answer options of AI questions are mixed, and the explanation still points at the right ones."""
import string

from app import config
from app.importer.maic import _questions
from app.importer.report import ImportReport
from app.importer.shuffle import shuffle_options

OPTIONS = [{"id": x, "text": f"Choice number {x}"} for x in "abcd"]
WHY = "A is correct: it fits. B is wrong because it is not. C and D are wrong. A team would agree."


def test_answer_key_and_explanation_follow_the_options():
    positions = set()
    for n in range(30):
        options, correct, why = shuffle_options(f"Question {n}?", OPTIONS, ["a"], WHY)
        assert [o["id"] for o in options] == list("abcd")
        assert sorted(o["text"] for o in options) == sorted(o["text"] for o in OPTIONS)
        right = next(o for o in options if o["id"] == correct[0])
        assert right["text"] == "Choice number a"
        assert why.startswith(f"{correct[0].upper()} is correct")
        wrong = next(o["id"] for o in options if o["text"] == "Choice number b").upper()
        assert f"{wrong} is wrong" in why and "A team would agree." in why
        positions.add(correct[0])
        assert shuffle_options(f"Question {n}?", OPTIONS, ["a"], WHY) == (options, correct, why)
    assert positions == set("abcd")


def test_questions_that_cannot_be_mixed_safely_are_left_alone():
    above = OPTIONS[:3] + [{"id": "d", "text": "All of the above"}]
    assert shuffle_options("Q?", above, ["d"], None)[0] == above
    assert shuffle_options("Q?", OPTIONS, ["a"], "The trap here (B) is tempting.")[0] == OPTIONS
    pair = OPTIONS[:2]
    assert shuffle_options("Q?", pair, ["a"], None)[0] == pair


def test_import_mixes_only_when_switched_on(monkeypatch):
    scene = {"content": {"questions": [
        {"type": "single", "question": f"Question {n}?", "answer": ["a"],
         "options": [{"label": f"Text {x}", "value": x.upper()} for x in string.ascii_lowercase[:4]]}
        for n in range(12)]}}
    monkeypatch.setattr(config, "SHUFFLE_QUIZ_OPTIONS", True)
    mixed = _questions(scene, "Quiz", ImportReport())
    assert len({q.correct[0] for q in mixed}) > 1
    assert all(next(o["text"] for o in q.options if o["id"] == q.correct[0]) == "Text a" for q in mixed)
    monkeypatch.setattr(config, "SHUFFLE_QUIZ_OPTIONS", False)
    assert {q.correct[0] for q in _questions(scene, "Quiz", ImportReport())} == {"a"}
