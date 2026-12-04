"""Add one sample course (with videos, reading, a PDF and a quiz) to the Innovation Academy.

    python seed_sample_course.py              add the course (does nothing if it already exists)
    python seed_sample_course.py --replace    delete the sample course and add it again
    python seed_sample_course.py --draft      add it as a draft instead of publishing

Run it inside Docker with:
    docker compose exec backend python seed_sample_course.py
"""
from pathlib import Path

from course_builder import (add_asset as _add_asset, add_question, add_quiz, asset_url, block, finish,
                            lesson, options as opts, run_cli, TRUE_FALSE)
from app.lms_models import Course, CourseModule
from app.lms_services import unique_slug

CONTENT = Path(__file__).resolve().parent / "sample_content"
TITLE = "Innovation Foundations: From Idea to Experiment"


def add_asset(db, course, owner, filename, mime, kind):
    return _add_asset(db, course, owner, CONTENT, filename, mime, kind)


def build(db, owner, publish: bool) -> Course:
    course = Course(
        slug=unique_slug(db, TITLE), title=TITLE, owner_id=owner.id, origin="manual",
        category="Innovation Foundations", difficulty="Foundation",
        summary=("A short introduction to how we think about innovation at Minet. Learn the three "
                 "horizons, how to describe a problem clearly, and how to test an idea with a "
                 "small experiment."),
        description=("This course is for any colleague who has an idea, or wants to help someone "
                     "else's idea move forward. It uses short videos, plain reading and a quick "
                     "check at the end. No earlier experience is needed."),
        objectives=["Explain what innovation means in our day-to-day work",
                    "Tell Horizon 1, 2 and 3 ideas apart",
                    "Describe a problem clearly before suggesting a solution",
                    "Plan a small experiment with a measure and a decision rule"],
        target_audience="All Minet colleagues. No experience needed.",
        tags=["innovation", "horizons", "experiments", "getting started"],
        status="draft", pass_requires_assessments=True)
    db.add(course)
    db.flush()

    thumb = add_asset(db, course, owner, "course-thumbnail.png", "image/png", "image")
    course.thumbnail_asset_id = thumb.id
    video1 = add_asset(db, course, owner, "horizons-explained.mp4", "video/mp4", "video")
    video2 = add_asset(db, course, owner, "small-experiments.mp4", "video/mp4", "video")
    canvas_pdf = add_asset(db, course, owner, "experiment-canvas.pdf", "application/pdf", "document")

    # ---------------- Module 1 ----------------
    m1 = CourseModule(title="Understanding innovation", position=0, is_published=True,
                      description="What innovation means here, and the three horizons we use to talk about it.")
    course.modules.append(m1)

    l1 = lesson(m1, "What innovation means at Minet", "reading", 6,
                "A plain look at what counts as innovation in a brokerage and advisory business.",
                ["Describe innovation in everyday terms", "Spot small improvements as innovation"])
    block(l1, "rich_text", "Innovation is not only technology", {"html": """
<p>When people hear the word innovation, they often think of new software or big launches. In our work it is usually simpler than that. Innovation is a new or better way of creating value for a client, a colleague or the business, one that actually gets used.</p>
<p>Three words matter in that sentence: <strong>new or better</strong>, <strong>value</strong> and <strong>used</strong>. An idea that stays in a slide deck is not yet innovation. An idea that changes how work gets done is.</p>"""})
    block(l1, "rich_text", "Examples from our own work", {"html": """
<p>These examples are illustrative. They show how wide the range can be.</p>
<ul>
<li><strong>A clearer renewal report.</strong> A client can see what changed and why, without a phone call.</li>
<li><strong>A faster way to share claim updates.</strong> Clients hear from us before they need to ask.</li>
<li><strong>A new advisory service.</strong> We offer risk advice to a group of clients we do not serve today.</li>
<li><strong>A shared view of risk data.</strong> Teams use one trusted source instead of many spreadsheets.</li>
</ul>
<p>Some of these are small and some are large. All of them start with a person noticing that something could work better.</p>"""})
    block(l1, "key_takeaways", "Key takeaways", {"items": [
        "Innovation means a new or better way of creating value that gets used.",
        "Small improvements count. You do not need a big budget to start.",
        "Good ideas often start with someone noticing a problem in daily work."]})
    block(l1, "notes", "Think about it", {"html": "<p>Take two minutes and write down one thing in your own work that could be done better. You will use it again in lesson 3.</p>"})

    l2 = lesson(m1, "The three horizons", "video", 5,
                "A short video on how Horizon 1, 2 and 3 innovation differ.",
                ["Name the three horizons", "Match an idea to the right horizon"])
    block(l2, "video", "The three horizons of innovation (about 1 minute)",
          {"src": asset_url(video1), "mime_type": "video/mp4"}, video1)
    block(l2, "rich_text", "Summary", {"html": """
<p>We use three horizons to sort ideas by how far they move us from today's business. Each horizon asks a different question, so each needs a different kind of patience.</p>
<ul>
<li><strong>Horizon 1, core innovation.</strong> How do we improve what we already do? Results are usually quick and easy to measure.</li>
<li><strong>Horizon 2, adjacent innovation.</strong> How do we grow into new opportunities using what we have? Results take longer and carry more uncertainty.</li>
<li><strong>Horizon 3, transformational innovation.</strong> How do we change how value is created? Results take the longest, and many early tests will not work out.</li>
</ul>
<p>A healthy mix includes all three. Judging a Horizon 3 idea by Horizon 1 standards tends to end good ideas too early.</p>"""})
    block(l2, "key_takeaways", "Key takeaways", {"items": [
        "Horizon 1 improves today's business. Horizon 2 extends it. Horizon 3 reinvents it.",
        "The further out the horizon, the more we need to learn before we commit.",
        "Different horizons need different ways of measuring progress."]})

    # ---------------- Module 2 ----------------
    m2 = CourseModule(title="From idea to experiment", position=1, is_published=True,
                      description="Describe a problem clearly, then test your idea in a small and fair way.")
    course.modules.append(m2)

    l3 = lesson(m2, "Start with a clear problem", "reading", 7,
                "How to describe a problem so that others can understand it and help.",
                ["Write a clear problem statement", "Tell a problem from a solution"])
    block(l3, "rich_text", "Problem first, solution second", {"html": """
<p>Many ideas begin as a solution: "We should build an app." It feels exciting, but it skips an important step. Before choosing a solution, it helps to say who has the problem and what it costs them.</p>
<p>A useful problem statement has three parts:</p>
<ol>
<li><strong>Who</strong> has the problem.</li>
<li><strong>What</strong> happens today, in plain words.</li>
<li><strong>Why it matters</strong>, such as time lost, errors made or clients frustrated.</li>
</ol>"""})
    block(l3, "rich_text", "A worked example", {"html": """
<p>This example is illustrative.</p>
<blockquote><p><strong>Weaker:</strong> We need a claims dashboard.</p></blockquote>
<blockquote><p><strong>Clearer:</strong> Clients with open claims often call us to ask for a status update. Our team then checks several places to find the answer, which takes time and leaves the client waiting.</p></blockquote>
<p>The second version does not mention a solution. It leaves room for many options, such as a dashboard, a weekly email or a shared tracker. It also makes it easy to see what to measure: how often clients call, and how long it takes to answer.</p>"""})
    block(l3, "key_takeaways", "Key takeaways", {"items": [
        "Describe who has the problem, what happens today and why it matters.",
        "Try to leave the solution out of the problem statement.",
        "A clear problem points to something you can measure."]})
    block(l3, "notes", "Try it", {"html": "<p>Go back to the idea you wrote down in lesson 1. Write it as a problem statement with the three parts above. Aim for three or four sentences.</p>"})

    l4 = lesson(m2, "Test it with a small experiment", "video", 6,
                "A short video and a template for planning a small, fair test.",
                ["Plan a small experiment", "Agree a decision rule before you start"])
    block(l4, "video", "Test an idea with a small experiment (about 1 minute)",
          {"src": asset_url(video2), "mime_type": "video/mp4"}, video2)
    block(l4, "rich_text", "The four steps", {"html": """
<ol>
<li><strong>Write down your assumption.</strong> For example: we believe that sending a weekly claim summary will help clients feel informed.</li>
<li><strong>Pick one thing to measure.</strong> For example: the number of status calls from those clients.</li>
<li><strong>Keep it small.</strong> Try it with a few clients for a few weeks.</li>
<li><strong>Decide before you start.</strong> Agree what result means continue, change or stop.</li>
</ol>
<p>Deciding the rule first matters. It keeps the conversation fair when the results come in, because nobody is tempted to move the goalposts.</p>"""})
    block(l4, "document", "Experiment canvas (PDF, one page)",
          {"src": asset_url(canvas_pdf), "mime_type": "application/pdf"}, canvas_pdf)
    block(l4, "key_takeaways", "Key takeaways", {"items": [
        "A small experiment tests one assumption with one clear measure.",
        "Agree the decision rule before you start.",
        "A result that says stop is still useful. It saves time and money."]})

    l5 = lesson(m2, "Check your understanding", "assessment", 5,
                "Six quick questions. You need 70% to pass.", rule="assessment")
    block(l5, "rich_text", "Quick check", {"html": "<p>This short check covers the three horizons and small experiments. You have three attempts, and you can review the course between them.</p>"})

    quiz = add_quiz(db, course, m2, l5, "Innovation Foundations check",
                    "Choose the best answer. Some questions allow more than one answer, and they say so.")

    def q(prompt, kind, options, correct, why):
        add_question(quiz, owner, prompt, kind, options, correct, why)

    q("Which question best describes Horizon 1 innovation?", "single",
      opts("How do we improve what we already do?",
           "How do we change how value is created?",
           "How do we reach a market we have never served?",
           "How do we stop doing our current work?"), ["a"],
      "Horizon 1 is about improving the current business, such as making a process faster or clearer.")
    q("A team plans to offer its existing risk advice to a new group of clients. Which horizon is this?", "single",
      opts("Horizon 1", "Horizon 2", "Horizon 3", "None of them"), ["b"],
      "It uses what we already have to reach a new opportunity, which is adjacent innovation.")
    q("True or false: a Horizon 3 idea should be judged by how quickly it saves money.", "truefalse",
      TRUE_FALSE, ["false"],
      "Horizon 3 ideas take longer and need room to learn. Judging them by quick savings tends to end them too early.")
    q("Which is the clearest problem statement?", "single",
      opts("We need a claims dashboard.",
           "Clients with open claims call us for updates, and our team checks several places to answer, which takes time.",
           "Our systems are old.",
           "We should build an app for clients."), ["b"],
      "It says who has the problem, what happens today and why it matters, without naming a solution.")
    q("Which are features of a good small experiment? Select all that apply.", "multiple",
      opts("One clear assumption to test",
           "A measure agreed before the test starts",
           "A limited group and a short time frame",
           "A launch to every client at once"), ["a", "b", "c"],
      "Small experiments are focused, measurable and limited in size. Launching to everyone is not small.")
    q("An experiment finishes and the result is below the target. What is the best next step?", "single",
      opts("Ignore the result and continue as planned",
           "Change the target so the result looks better",
           "Use the decision rule agreed before the test to continue, change or stop",
           "Keep the result private"), ["c"],
      "A rule agreed in advance keeps the decision fair, and the learning is shared.")

    finish(db, course, owner, publish)
    return course


if __name__ == "__main__":
    run_cli(TITLE, CONTENT, lambda db, owner, media, publish: build(db, owner, publish),
            label="sample course")
