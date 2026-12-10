"""The video design system: layout choice, per-slide design, preview and company style."""
import io

import pytest
from PIL import Image

from app.media import assemble, deck, design, layouts, visuals

BRAND = design.clean_brand({})


@pytest.mark.parametrize("points, layout", [
    ([], "section"),
    (["Trust is built when a claim is paid."], "insight"),
    (["Penetration is 2.3% of GDP"], "stats"),
    (["2010: mobile payments", "2020: automated claims"], "timeline"),
    (["Step 1: notify", "Step 2: assess", "Step 3: pay"], "process"),
    (["Broker: acts for the client", "Agent: acts for the insurer"], "compare"),
    (["Pricing: sets the premium", "Claims: pays losses", "Service: informs"], "grid"),
    (["Insurers pool premiums", "Claims are paid from the pool", "Pricing follows risk"], "concept"),
])
def test_the_layout_follows_what_the_bullets_are(points, layout):
    assert layouts.choose(points) == layout == layouts.choose(points)


def test_a_chosen_layout_that_would_lose_bullets_is_not_used():
    assert layouts.choose(["a", "b", "c"], wanted="compare") != "compare"
    assert layouts.choose(["a", "b"], wanted="process") == "process"


@pytest.mark.parametrize("name", list(layouts.TEXT_LAYOUTS))
def test_every_layout_draws_at_full_size_even_with_too_much_text(name, tmp_path):
    long = "A very long consideration that an underwriter weighs before agreeing terms " * 3
    count = {"section": 1, "insight": 1, "compare": 2, "stats": 3}.get(name, 5)
    slide = {"design": {} if name == "auto" else {"layout": name}}
    for points in (["Short"] * count, [long] * count):
        _, base, layers = assemble.draw_screen(
            "points", points, slide, title=long, brand=BRAND, eyebrow="Lesson", footer="Footer",
            counter="1 / 2", secs=12, narration=" ".join(points))
        assert base.size == (1920, 1080) and layers
        assert all(0 <= layer.at < 12 for layer in layers)


def test_slide_design_keeps_only_real_choices():
    assert visuals.clean_design(None) == {}
    assert visuals.clean_design({"theme": "neon", "accent": "red", "layout": "spin", "size": "normal"}) == {}
    assert visuals.clean_design({"theme": "dark", "accent": "#0e9f6e", "layout": "grid"}) == {
        "theme": "dark", "accent": "#0E9F6E", "layout": "grid"}


def test_each_screen_of_a_passage_gets_its_own_part_of_the_narration():
    text = "One two three. Four five six. Seven eight nine. Ten eleven twelve."
    first, second = assemble.narration_parts(text, [0.5, 0.5])
    assert first == "One two three. Four five six." and second.startswith("Seven")


def test_captions_stay_short_and_inside_their_audio_clip():
    long = "This sentence has a great many words in it, far more than fit one caption, so it is split."
    cues = assemble._cues([long, "A second passage."], [8.0, 2.0], 3.2)
    assert all(len(text.split()) <= assemble.CAPTION_WORDS for _, _, text in cues)
    assert " ".join(text for _, _, text in cues) == f"{long} A second passage."
    assert cues[0][0] == 3.2 and abs(cues[-1][1] - 13.2) < 1e-6 and abs(cues[-1][0] - 11.2) < 1e-6
