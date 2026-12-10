"""AI courses: one slide per topic rather than one per narration paragraph."""
from app import config
from app.importer.html_blocks import ExtractedBlock
from app.media import deck


def test_a_topic_becomes_one_passage_unless_it_is_too_long(monkeypatch):
    monkeypatch.setattr(config, "SLIDE_PASSAGE_CHARS", 100)
    assert deck.passages(["One.", "Two.", "Three."]) == ["One. Two. Three."]
    long = ["a" * 40, "b" * 40, "c" * 40, "d" * 40]
    assert deck.passages(long) == [f"{long[0]} {long[1]}", f"{long[2]} {long[3]}"]
    assert deck.passages(["x" * 150, "y"]) == ["x" * 150, "y"]          # never cut


def test_enough_passages_for_the_tables_and_zero_keeps_paragraphs(monkeypatch):
    monkeypatch.setattr(config, "SLIDE_PASSAGE_CHARS", 1000)
    three = ["One.", "Two.", "Three."]
    assert len(deck.passages(three, at_least=2)) == 2
    assert deck.passages(three, at_least=9) == three
    monkeypatch.setattr(config, "SLIDE_PASSAGE_CHARS", 0)
    assert deck.passages(three) == three


def test_screen_text_is_not_piled_onto_a_joined_slide(monkeypatch):
    monkeypatch.setattr(config, "SLIDE_PASSAGE_CHARS", 1000)
    monkeypatch.setattr(deck.llm, "configured", lambda: False)
    blocks = [ExtractedBlock(block_type="rich_text", title="Slide", data={
        "html": "<p>Premiums reconcile automatically every night.</p>"
                "<table><tr><th>Stage</th><th>Example</th></tr><tr><td>One</td><td>Scan</td></tr></table>"})]
    slides = deck.draft_topic("Claims", ["Claims move faster. Customers notice quickly."], blocks)
    assert len(slides) == 1 and slides[0]["table"]
    assert not any("reconcile" in p for p in slides[0]["points"])


def test_an_unusable_reply_is_asked_for_again(monkeypatch):
    replies = [deck.llm.ReviewModelError("no JSON"),
               {"slides": [{"index": 1, "heading": "Claims move faster", "points": ["Quicker notice"]}]}]

    def ask(system, user):
        if system == deck.VISUAL_SYSTEM:
            return {"visuals": []}
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(deck.llm, "ask_json", ask)
    out = deck.draft(["Claims move faster."], [0], title="Claims", on_screen="")
    assert out[0]["heading"] == "Claims move faster" and not replies
