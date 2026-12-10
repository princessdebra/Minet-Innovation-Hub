"""Lesson videos: slide parts arrive as the narrator reaches them."""
from app.media import animate, assemble, design


def test_items_arrive_in_order_and_never_leave_the_screen_empty_for_long():
    narration = ("Welcome everyone to the session. " * 20) + "Premium reconciliation is automatic. " \
        + "Claims routing is faster."
    times = animate.timings(["Premium reconciliation automatic", "Claims routing faster"], narration, 100)
    assert times[0] <= 6 and times == sorted(times) and times[-1] <= 88
    assert animate.timings([], narration, 100) == []


def test_a_screen_lasts_exactly_as_long_as_asked(tmp_path):
    _, base, layers = assemble.draw_screen("points", ["One", "Two"], {}, title="Heading",
                                           brand=design.clean_brand({}), eyebrow="Lesson",
                                           footer="Footer", counter="", secs=7.35)
    frames, last = animate.sequence(tmp_path, "s", base, layers, 7.35)
    assert abs(sum(seconds for _, seconds in frames) - 7.35) < 0.001
    assert last.size == base.size and all((tmp_path / name).exists() for name, _ in frames)
    short, _ = animate.sequence(tmp_path, "t", base, layers, 0.2, previous=last)
    assert abs(sum(seconds for _, seconds in short) - 0.2) < 0.041
