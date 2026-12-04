"""Course 4: Problem Definition & Root Cause Analysis (Human-Centred Design, Associate, about 30 minutes).

    docker compose exec backend python -m courses.p04_problem_definition [--replace] [--draft]

Safe to run twice: it does nothing if the course exists unless you pass --replace.
Media comes from courses/media/p04/ (build it with `python -m courses.make_p04_media`).
If a video file is missing, that video block is skipped and a warning is printed.
"""
from pathlib import Path

from app.lms_models import Course, CourseModule
from app.lms_services import unique_slug
from course_builder import (TRUE_FALSE, add_asset, add_question, add_quiz, block, finish, lesson,
                            media_block, options as opts, run_cli)

TITLE = "Problem Definition & Root Cause Analysis"
MEDIA = Path(__file__).resolve().parent / "media" / "p04"
REVIEW_DATE = "30 November 2027"
NEXT_COURSE = "Value Proposition Design"


def build(db, owner, media_dir: Path, publish: bool) -> Course:
    course = Course(
        slug=unique_slug(db, TITLE), title=TITLE, owner_id=owner.id, origin="manual",
        category="Human-Centred Design", difficulty="Associate",
        summary=("Learn to tell a symptom from a root cause, write a clear problem statement and use "
                 "the 5 Whys, with evidence, to find a fix that stops a problem coming back."),
        description=("This course is for colleagues in customer-facing and operational teams. You do "
                     "not need a technical background. It uses plain reading, two short videos, two "
                     "downloadable templates and a quick check at the end. It takes about 30 minutes."),
        objectives=["Tell a symptom from a root cause",
                    "Write a clear problem statement",
                    "Run a 5 Whys with evidence for each answer",
                    "Spot when a cause is a gap in the process and not a person",
                    "Choose a fix that stops the problem coming back"],
        target_audience="Customer-facing and operational teams. No technical background needed.",
        tags=["problem definition", "root cause", "5 whys", "human-centred design", "associate"],
        status="draft", pass_requires_assessments=True)
    db.add(course)
    db.flush()

    def media(filename, mime, kind):
        if not (media_dir / filename).exists():
            print(f"WARNING: {filename} not found in {media_dir}, so it was skipped.")
            return None
        return add_asset(db, course, owner, media_dir, filename, mime, kind)

    thumb = media("course-thumbnail.png", "image/png", "image")
    if thumb:
        course.thumbnail_asset_id = thumb.id
    video1 = media("five-whys-in-one-minute.mp4", "video/mp4", "video")
    video2 = media("more-than-one-cause.mp4", "video/mp4", "video")
    canvas_pdf = media("problem-statement-canvas.pdf", "application/pdf", "document")
    worksheet_pdf = media("five-whys-worksheet.pdf", "application/pdf", "document")
    # Third-party sources, shown as cited downloads. Copyright stays with the owners.
    src_pptx = media("sources/five-whys-model-summary.pptx",
                     "application/vnd.openxmlformats-officedocument.presentationml.presentation", "document")
    src_sondalini = media("sources/sondalini-understanding-the-5-whys.pdf", "application/pdf", "document")
    src_serrat = media("sources/serrat-the-five-whys-technique-adb-2009.pdf", "application/pdf", "document")

    def video_block(lesson_, title, asset):
        if asset:
            media_block(lesson_, "video", title, asset)

    # ---------------- Module 1 ----------------
    m1 = CourseModule(title="Get the problem right", position=0, is_published=True,
                      description="Why the problem comes before the solution, and how to describe it clearly.")
    course.modules.append(m1)

    l1 = lesson(m1, "Why the problem comes before the solution", "reading", 4,
                "Symptoms, problems and solutions, and why a quick fix often brings the problem back.",
                ["Tell a symptom from a root cause", "Explain why jumping to a fix can backfire"])
    block(l1, "rich_text", "Symptoms, root causes and solutions", {"html": """
<p>Most of us notice a problem by what we see or hear. A client phones to ask where their claim has got to. A renewal notice goes out late. A policy document has a wrong detail.</p>
<p>These are <strong>symptoms</strong>. A symptom is what we notice on the surface. Behind it there is usually a <strong>root cause</strong>, which is the underlying reason the problem happens. A <strong>solution</strong> is what we decide to do about it.</p>
<p>It helps to keep the three apart. When we mix them up, we end up solving the wrong thing.</p>"""})
    block(l1, "rich_text", "Why a quick fix can backfire", {"html": """
<p>This example is illustrative.</p>
<p>Clients with open claims keep phoning the team for updates. The team decides to answer the phones faster. Calls are now handled in less time, and everyone feels better for a while.</p>
<p>A few weeks later the calls are back. The team fixed how quickly it answers, but not why clients need to ask. Perhaps updates are held in several places and nobody is sure who should send them. Until that is fixed, clients will keep calling.</p>
<p>Fixing a symptom is not wrong. It can give quick relief. The risk is that we stop there and believe the problem is solved.</p>"""})
    block(l1, "rich_text", "Start with the person who feels the problem", {"html": """
<p>Human-centred design begins with what the other person actually experiences. That might be a client waiting for news, or a colleague re-typing the same detail twice.</p>
<p>Before suggesting a fix, it helps to ask: who feels this, what happens to them, and how do we know? The answers give us a problem worth solving.</p>"""})
    block(l1, "key_takeaways", "Key takeaways", {"items": [
        "A symptom is what we notice. A root cause is the underlying reason it happens.",
        "Fixing only the symptom often means the problem comes back.",
        "Start from what the client or colleague actually experiences."]})
    block(l1, "notes", "Try it", {"html": "<p>Think of a problem you see often at work. Write down what you notice, which is the symptom. Then write one guess at why it happens. You will use it again in lesson 2.</p>"})

    l2 = lesson(m1, "Writing a clear problem statement", "reading", 5,
                "How to describe a problem so that others can understand it and help.",
                ["Write a clear problem statement", "Include what it costs"])
    block(l2, "rich_text", "What a clear problem statement includes", {"html": """
<p>A problem statement is a short description of the problem, written before anyone suggests a solution. A simple way to build one is to answer five questions. They are often called the <strong>3W2H</strong>, which stands for three W questions and two H questions:</p>
<ol>
<li><strong>What</strong> is happening?</li>
<li><strong>When</strong> does it happen?</li>
<li><strong>Where</strong> does it happen?</li>
<li><strong>How</strong> does it happen? What do people see or do?</li>
<li><strong>How much</strong>? How often, how many, how long?</li>
</ol>
<p>Then add <strong>who</strong> is affected and <strong>what it costs</strong>. The cost might be time, money, errors, client trust or colleague stress. Use real figures where you have them.</p>"""})
    block(l2, "rich_text", "Weaker and clearer", {"html": """
<p>These examples are illustrative.</p>
<blockquote><p><strong>Weaker:</strong> Our renewals process is slow and we need to automate it.</p></blockquote>
<blockquote><p><strong>Clearer:</strong> Some renewal notices for commercial clients are sent after the planned date. It tends to happen in busy months, when notices wait for a second check. Clients then have less time to review their cover, and the team spends time answering their questions.</p></blockquote>
<p>The weaker version already names a solution, and it does not say who is affected. The clearer version describes what happens, when and to whom. It also points to things we can measure, such as how many notices are late and by how many days.</p>
<p>If you do not have the figures yet, say so. "We do not yet know how many" is a useful line in a problem statement. It tells the team what to find out first.</p>"""})
    if canvas_pdf:
        media_block(l2, "document", "Problem statement canvas (PDF, one page)", canvas_pdf)
    block(l2, "key_takeaways", "Key takeaways", {"items": [
        "Describe what, when, where, how and how much, plus who is affected.",
        "Say what the problem costs, with real figures where you can.",
        "Leave the solution out. It keeps the team open to better ideas."]})
    block(l2, "notes", "Try it", {"html": "<p>Download the canvas. Use it to turn the problem you chose in lesson 1 into a problem statement of three or four sentences.</p>"})

    # ---------------- Module 2 ----------------
    m2 = CourseModule(title="Find the root cause", position=1, is_published=True,
                      description="Use the 5 Whys, with evidence, to move from a symptom to a cause you can fix.")
    course.modules.append(m2)

    l3 = lesson(m2, "The 5 Whys in one minute", "video", 4,
                "A short video that introduces the 5 Whys.",
                ["Describe what the 5 Whys is and where it came from"])
    video_block(l3, "The 5 Whys in one minute (about 50 seconds)", video1)
    block(l3, "rich_text", "In short", {"html": """
<p>The <strong>5 Whys</strong> is a way of finding a root cause by asking "why?" again and again. You begin with a problem and ask why it happened. Each answer becomes the next question.</p>
<p>It was developed by Sakichi Toyoda for the Toyota Production System. It is popular because it is simple, needs no special tools and can be done in a short meeting.</p>
<p>The number five is a guide. Many problems need three whys, and some need seven. You stop when you reach a cause in the process that your team can change.</p>"""})
    block(l3, "key_takeaways", "Key takeaways", {"items": [
        "Ask why, then turn each answer into the next question.",
        "Five is a guide. Three to seven whys is normal.",
        "The aim is a fix that stops the problem coming back."]})

    l4 = lesson(m2, "Using the 5 Whys well", "reading", 6,
                "The rules that make the 5 Whys useful, and the habits that make it go wrong.",
                ["Run a 5 Whys with evidence for each answer", "Spot when a cause is a process gap and not a person"])
    block(l4, "rich_text", "Four helpful rules", {"html": """
<ol>
<li><strong>Look at the process, not the people.</strong> "Human error" is a place to keep asking, not a place to stop. If someone made a mistake, ask what let the mistake happen and what would make it harder to repeat.</li>
<li><strong>Use facts, not assumptions.</strong> Check each answer against a record, a count or something you have seen for yourself.</li>
<li><strong>Read your answers backwards with "therefore".</strong> For example: "Nobody was named as cover, <em>therefore</em> the check was not done, <em>therefore</em> the notice was late." If a link does not hold, something is missing.</li>
<li><strong>Treat five as a guide.</strong> Stop when you reach something in the process that can be changed. That may be at three whys or at seven.</li>
</ol>"""})
    block(l4, "rich_text", "Every answer needs evidence", {"html": """
<p>It is easy to answer a "why?" with a confident guess. A guess can sound sensible and still be wrong, and then the team fixes something that was never the cause.</p>
<p>So for each answer, ask: what is our evidence? It might be a log, a count, a sample of files or a short chat with the people involved. If there is no evidence, pause. Go and find it, then come back to the next question.</p>
<p>The same rule works for the problem statement. If you do not know how often something happens, find out before you start asking why.</p>"""})
    block(l4, "rich_text", "A simple team process", {"html": """
<p>The 5 Whys works better with a small team than alone, because different people see different parts of the process. A neutral person to guide the discussion, called a <strong>facilitator</strong>, also helps.</p>
<ol>
<li>Agree the problem statement first.</li>
<li>Ask the first "why?" and record every sensible answer, not just the first one.</li>
<li>Follow up each answer with the next "why?".</li>
<li>Check the evidence and read the chain backwards with "therefore".</li>
<li>Share the result with others to see if the logic makes sense to them.</li>
<li>Only then choose fixes.</li>
</ol>"""})
    block(l4, "key_takeaways", "Key takeaways", {"items": [
        "Focus on the process, not people. Do not stop at \"human error\".",
        "Every answer needs evidence. If there is none, go and find it.",
        "Read the chain backwards with \"therefore\" to test the logic.",
        "Agree the problem first, record all answers, and check the logic before choosing a fix."]})
    block(l4, "notes", "Try it", {"html": "<p>Take the problem statement from lesson 2. Write down the first \"why?\" and two possible answers. For each one, note what evidence you would look for.</p>"})

    l5 = lesson(m2, "When there is more than one cause", "video", 4,
                "A short video and a worksheet for problems with several causes.",
                ["Use a Why Tree when a question has more than one answer", "Describe the limits of the 5 Whys"])
    video_block(l5, "When there is more than one cause (about 50 seconds)", video2)
    block(l5, "rich_text", "Why Trees and AND gates", {"html": """
<p>Sometimes a "why?" has more than one answer. A late claim update could be caused by missing information, a busy team or an unclear handover. A <strong>Why Tree</strong> shows all of these. You put the problem at the top, add each possible cause below it, and then follow only the branches that the evidence supports.</p>
<p>Sometimes two causes must both be present before the problem happens. This is called an <strong>AND gate</strong>. For example, a wrong detail only reaches the client if it is typed in wrongly <em>and</em> nobody checks it. Fixing either cause can stop the problem. Knowing about both gives you more choices.</p>
<p>Look out for deeper causes too. These are sometimes called <strong>latent</strong> causes, because they sit in the background. Examples are missing knowledge, unclear habits or "that is how we have always done it". They are often the hardest to see, so approach them with curiosity, not blame.</p>"""})
    block(l5, "rich_text", "What the 5 Whys cannot do alone", {"html": """
<p>The 5 Whys is helpful, but it has limits. It is worth knowing them.</p>
<ul>
<li>Different teams can reach different answers to the same problem.</li>
<li>People often stop too early, at a symptom or at "human error".</li>
<li>It depends on what the team already knows. Missing knowledge can hide a cause.</li>
<li>It works best with a team and a facilitator who keeps asking for evidence.</li>
</ul>
<p>None of this means the method is not worth using. It means we use it carefully, check our answers and stay open to being wrong.</p>"""})
    if worksheet_pdf:
        media_block(l5, "document", "5 Whys worksheet (PDF, two pages)", worksheet_pdf)
    block(l5, "key_takeaways", "Key takeaways", {"items": [
        "A Why Tree shows every possible cause. Evidence tells you which branches are real.",
        "An AND gate means two causes must both be present.",
        "The 5 Whys has limits. A team, a facilitator and evidence make it stronger."]})

    l6 = lesson(m2, "A worked example", "reading", 4,
                "One full 5 Whys, from a late notice to a fix that lasts.",
                ["See a 5 Whys with evidence from start to finish", "Compare a symptom fix with a root cause fix"])
    block(l6, "rich_text", "The situation", {"html": """
<p>This example is illustrative. It is not a real Minet process, client or incident.</p>
<p><strong>Problem statement:</strong> A renewal notice for a commercial client was sent two days after the planned date. The client had less time to review their cover and phoned twice to ask about it.</p>"""})
    block(l6, "rich_text", "The Why table", {"html": """
<table>
<caption>Illustrative 5 Whys for a late renewal notice</caption>
<thead><tr><th>Why?</th><th>Answer</th><th>Evidence</th></tr></thead>
<tbody>
<tr><td>1. Why was the notice sent late?</td><td>It was still waiting for its second check on the planned day.</td><td>The workflow record shows it sat in the checking queue for two days.</td></tr>
<tr><td>2. Why was it waiting for the check?</td><td>The one colleague who does the check was on leave.</td><td>The team leave calendar.</td></tr>
<tr><td>3. Why did nobody else do the check?</td><td>No cover was named, and others did not see it as their task.</td><td>The written steps name one checker only. Two colleagues confirmed this in a short chat.</td></tr>
<tr><td>4. Why was no cover named?</td><td>Booking leave has no step for handing over regular tasks.</td><td>The leave form has no handover question. Recurring checks sit in personal task lists.</td></tr>
</tbody>
</table>
<p>The team stopped at four whys. The fourth answer points to something in the process that they can change.</p>
<p><strong>Reading it backwards:</strong> Leave booking has no handover step, <em>therefore</em> no cover is named, <em>therefore</em> nobody else does the check, <em>therefore</em> the notice waits, <em>therefore</em> it is sent late. Each link holds.</p>"""})
    block(l6, "rich_text", "Two kinds of fix", {"html": """
<table>
<thead><tr><th>Symptom fix</th><th>Root cause fix</th></tr></thead>
<tbody>
<tr><td>Send this notice today.</td><td>Add a handover step to leave booking, and name cover for each recurring check.</td></tr>
<tr><td>Quick and needed, but the same thing can happen next month.</td><td>Takes more effort, and it helps with every task that depends on one person.</td></tr>
</tbody>
</table>
<p>Notice what the team did not do. They could have stopped at "the checker was away", or at "someone forgot". Neither answer points to something they can change. Looking at the process gave them a fix that does not depend on anyone being perfect.</p>"""})
    block(l6, "key_takeaways", "Key takeaways", {"items": [
        "Each answer became the next question, and each had evidence.",
        "The root cause was a gap in the process, not a person.",
        "A symptom fix gives relief. A root cause fix stops the problem coming back."]})

    l7 = lesson(m2, "Check your understanding", "assessment", 3,
                "Eight quick questions. You need 70% to pass.", rule="assessment")
    block(l7, "rich_text", "Quick check", {"html": "<p>This short check covers symptoms and root causes, problem statements and the 5 Whys. You have three attempts, and you can review the course between them.</p>"})
    block(l7, "rich_text", "Course information", {"html": f"""
<ul>
<li><strong>Audience and level:</strong> Customer-facing and operational teams. Associate level.</li>
<li><strong>Estimated time:</strong> About 30 minutes.</li>
<li><strong>Pass criteria:</strong> Score at least 70% on the final check. You have three attempts.</li>
<li><strong>Content owner:</strong> {owner.name}, Innovation Academy.</li>
<li><strong>Next review date:</strong> {REVIEW_DATE}.</li>
<li><strong>Recommended next course:</strong> {NEXT_COURSE}.</li>
</ul>"""})
    block(l7, "rich_text", "Sources and further reading", {"html": """
<p>This course explains the ideas in its own words. It draws on the three sources below. They were not written by Minet. Each one is shown here unchanged, with its author and publisher, so you can read the original.</p>
<ol>
<li><em>The 5 Whys Model: Practical Root Cause Analysis</em>. One-page presentation slide. The author is not stated in the file.</li>
<li>Mike Sondalini. <em>Understanding How to Use the 5-Whys for Root Cause Analysis</em>. Lifetime Reliability Solutions. Publication date not stated in the file.</li>
<li>Olivier Serrat. <em>The Five Whys Technique</em>. Knowledge Solutions, no. 30. Asian Development Bank, Manila, February 2009.</li>
</ol>
<blockquote><p><strong>Copyright and use.</strong> These documents belong to their authors and publishers, who keep all rights. Minet does not own them and does not claim any right over them. They are provided here only as reference reading for Minet colleagues, with credit to the sources. Please do not copy them outside Minet, sell them or change them. The Asian Development Bank asks that its material is used only for personal and non-commercial purposes, with proper acknowledgement of ADB. Contact the Innovation Academy team if you have a question about use.</p></blockquote>
<p>The PDF files open in your browser. The presentation downloads to your computer. All Minet examples in this course are illustrative.</p>"""})
    for asset, title in (
            (src_pptx, "Source 1: The 5 Whys Model (presentation, one slide). Author not stated."),
            (src_sondalini, "Source 2: Mike Sondalini, Understanding How to Use the 5-Whys for Root Cause Analysis, Lifetime Reliability Solutions (PDF, 9 pages)"),
            (src_serrat, "Source 3: Olivier Serrat, The Five Whys Technique, Asian Development Bank, February 2009 (PDF, 3 pages)")):
        if asset:
            media_block(l7, "document", title, asset)

    quiz = add_quiz(db, course, m2, l7, "Problem Definition & Root Cause Analysis check",
                    "Choose the best answer. Some questions allow more than one answer, and they say so.")

    def q(prompt, kind, options, correct, why):
        add_question(quiz, owner, prompt, kind, options, correct, why)

    q("Which of these is a symptom, not a root cause?", "single",
      opts("Clients keep phoning to ask for claim updates",
           "Claim status is recorded in several places and nobody owns the update",
           "There is no agreed step for who sends updates",
           "New colleagues are not shown where updates are kept"), ["a"],
      "The calls are what we notice. The other options are possible reasons behind them.")
    q("True or false: if the answer to a \"why?\" is \"human error\", the analysis can stop there.", "truefalse",
      TRUE_FALSE, ["false"],
      "\"Human error\" is a place to keep asking. The next question is what let the error happen and how to make it harder to repeat.")
    q("A team answers a \"why?\" with \"because the team is careless\". Nobody has checked this. What is the best next step?", "single",
      opts("Accept it and move on to the next question",
           "Look for evidence before asking the next question",
           "Write a reminder asking everyone to be more careful",
           "Remove the question from the table"), ["b"],
      "Every answer needs evidence. Without it, the team may fix something that was never the cause.")
    q("Which belong in a clear problem statement? Select all that apply.", "multiple",
      opts("Who is affected and what happens",
           "When and where it happens, and how often",
           "What it costs, with figures where you have them",
           "The solution the team prefers"), ["a", "b", "c"],
      "A clear statement describes the problem and its cost. A preferred solution closes the door on better ideas.")
    q("A team reads its answers backwards using \"therefore\". Which link does not hold?", "single",
      opts("The leave form has no handover step, therefore no cover was named.",
           "No cover was named, therefore the check was not done.",
           "The check was not done, therefore the notice was late.",
           "The notice was late, therefore the client has a new address."), ["d"],
      "A late notice does not explain a new address. A link that does not hold means something is missing or wrong.")
    q("True or false: you must always ask exactly five whys.", "truefalse",
      TRUE_FALSE, ["false"],
      "Five is a guide. Stop when you reach a cause in the process that you can change. That may take three whys or seven.")
    q("When is a Why Tree most useful? Select all that apply.", "multiple",
      opts("One question has several possible answers",
           "Two causes must both be present for the problem to happen",
           "Every question has one obvious answer",
           "People give different answers and you cannot yet tell which is right"), ["a", "b", "d"],
      "A Why Tree shows all the possible causes and how they connect. Evidence then tells you which branches are real.")
    q("Policy documents are sometimes issued with a wrong detail because the details are typed in again by hand from the proposal. Which fix addresses the root cause?", "single",
      opts("Ask the team to check more carefully",
           "Correct and re-issue each document when a client reports a mistake",
           "Change the process so details are carried over from the proposal and not typed in again",
           "Ask the person who made the last mistake to be more careful"), ["c"],
      "It removes the step where the error can happen. The other options depend on people being perfect, or only deal with the symptom.")

    finish(db, course, owner, publish)
    return course


if __name__ == "__main__":
    run_cli(TITLE, MEDIA, build, label="Course 4")
