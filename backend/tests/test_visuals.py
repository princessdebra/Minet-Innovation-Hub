"""Slide diagrams drawn in code."""
from PIL import ImageChops

from app.media import animate, deck, visuals

SAMPLES = [
    {"type": "layers", "items": [{"label": "AI", "note": "broad"}, {"label": "Machine learning"}]},
    {"type": "flow", "items": [{"label": "Plain", "steps": ["Question", "Model", "Answer"]},
                               {"label": "RAG", "steps": ["Question", "Search documents", "Answer"]}]},
    {"type": "compare", "items": [{"label": "Weak", "steps": ["Vague"]}, {"label": "Strong", "steps": ["Role"]}]},
    {"type": "bars", "unit": "%", "items": [{"label": "Overall", "value": 14}, {"label": "Novices", "value": "34%"}]},
    {"type": "grid", "items": [{"label": "Pricing", "icon": "money"}, {"label": "Claims"}]},
    {"type": "timeline", "items": [{"label": "2010", "note": "Mobile"}, {"label": "2020", "note": "Automated"}]},
    {"type": "stats", "items": [{"label": "2.3%", "note": "Penetration"}]},
    {"type": "hub", "items": [{"label": "Customer"}, {"label": "Broker"}, {"label": "Insurer"}]},
]


def test_every_kind_is_drawn_and_half_formed_ones_are_not():
    for sample in SAMPLES:
        visual = visuals.clean(sample)
        assert visual, sample["type"]
        base, layers = visuals.screen(visual, eyebrow="Lesson", title="Heading", footer="Footer", secs=20)
        assert ImageChops.difference(base, animate._compose(base, layers, 1e9)).getbbox()
    for bad in (None, {"type": "pie", "items": []}, {"type": "layers", "items": [{"label": "Only"}]},
                {"type": "bars", "items": [{"label": "a", "value": "many"}, {"label": "b", "value": 1}]}):
        assert visuals.clean(bad) is None


def test_a_chart_with_figures_the_source_does_not_state_is_dropped(monkeypatch):
    def ask(system, user):
        if system == deck.VISUAL_SYSTEM:
            return {"visuals": [{"index": 1, "visual": SAMPLES[3]}]}
        return {"1": {"heading": "Productivity", "points": []}}      # the shape the prompt asks for

    monkeypatch.setattr(deck.llm, "ask_json", ask)
    assert deck.draft(["It rose 14% overall and 34% for novices."], [0], title="T", on_screen="")[0]["visual"]
    assert deck.draft(["It rose a lot."], [0], title="T", on_screen="")[0]["visual"] is None
