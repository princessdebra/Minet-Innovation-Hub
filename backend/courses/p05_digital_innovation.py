"""Course 5: Introduction to Digital Innovation (Digital, Explorer, about 30 minutes).

    docker compose exec backend python -m courses.p05_digital_innovation [--replace] [--draft]

Safe to run twice: it does nothing if the course exists unless you pass --replace.
Media comes from courses/media/p05/ (build it with `python -m courses.make_p05_media`).

The lesson video is narrated. This file holds its script and slides. After the course is added, the
worker records the narration with the local voice (Kokoro) and builds the video, so the API, the worker
and the voice must all be running. Until then the lesson shows no video. The content follows the
curriculum research pack and brief for courses 5 to 8, checked against the original sources.
"""
import json
from pathlib import Path

from app.lms_models import Course, CourseModule
from app.media import probe
from app.lms_services import unique_slug
from courses import p05_video_script as vscript
from course_builder import (TRUE_FALSE, add_asset, add_question, add_quiz, block, check_block, finish,
                            image_block, lesson, media_block, narration_block, options as opts, queue_videos,
                            run_cli, video_block)

TITLE = "Introduction to Digital Innovation"
MEDIA = Path(__file__).resolve().parent / "media" / "p05"
REVIEW_DATE = "4 December 2027"
NEXT_COURSE = "Artificial Intelligence & Generative AI"

# The narrated explainer: about 3.5 minutes. One paragraph per slide.
VIDEO_PARAGRAPHS = [
    "Imagine a client who wants to change the address on their policy. Today they print a form, sign it, "
    "scan it and email it to us. So we put the form on our website as a PDF. Is that digital transformation? "
    "Not yet. It is a useful first step, but it is only the start.",

    "There are three steps on the way. The first is digitisation. This means turning paper into digital files, "
    "such as scanning a claim form into a PDF. The work itself does not change. The information is simply "
    "easier to store and to find.",

    "The second step is digitalisation. Here we use digital tools to improve how the work is done. For example, "
    "a client sends a claim through an online portal, and it is sent to the right person automatically. "
    "The client no longer needs to visit a branch. The business is the same, but the process is better.",

    "The third step is digital transformation. Now the business itself changes: what we offer, how we earn, and "
    "how clients experience us. Imagine cover that switches on for exactly the time it is needed, arranged on a "
    "phone. This example is illustrative. It is a new kind of offer, not a faster version of the old one.",

    "Many organisations stop at step one or two, because buying technology feels like progress. But technology "
    "is only one ingredient. A well-known study looked at more than two thousand successful innovations and found "
    "ten types. Only one is about the product itself. The others cover how we make money, who we work with, "
    "and how clients meet us.",

    "M-Pesa in Kenya shows this well. It began in 2007, and it ran from a menu on the SIM card, so it worked on "
    "basic phones. But the phone was not the whole story. A network of agents let people put cash in and take it "
    "out. Small fees paid for the service. Several types of innovation worked together.",

    "Good ideas also need balance. Leaders often think in three horizons. Horizon one improves today's business. "
    "Horizon two builds something new next to it. Horizon three explores bold bets. One well-known study found "
    "that firms that did better put about seventy per cent of their effort into the first, twenty into the "
    "second and ten into the third. It is a guide, not a rule.",

    "Finally, even good ideas meet obstacles. Old systems are hard to change. Teams are measured on their own "
    "goals, not shared ones. And it can feel safer to do nothing. The answer is not a giant project. It is small, "
    "quick experiments that show what works, with colleagues and clients involved from the start.",

    "So, putting a PDF online is not digital transformation. It is a step. Ask what changes for the client, for "
    "the process and for the business. Then look beyond technology, to all ten types. In the next lessons you "
    "will practise exactly that.",
]

VIDEO_SLIDES = [
    {"heading": "Is a PDF online enough?",
     "points": ["Printing, signing and scanning a form is slow", "A PDF on the website is a first step",
                "It is only the start"]},
    {"heading": "Step one: digitisation",
     "points": ["Turn paper records into digital files", "Example: scan a claim form into a PDF",
                "The work itself does not change"]},
    {"heading": "Step two: digitalisation",
     "points": ["Use digital tools to improve a process", "Example: claims sent to the right person automatically",
                "Same business, better process"]},
    {"heading": "Step three: digital transformation",
     "points": ["The offer, the way we earn and the experience change",
                "Illustrative example: cover that switches on only when needed",
                "A new kind of offer, not a faster old one"]},
    {"heading": "Ten types of innovation",
     "points": ["A study of over 2,000 successful innovations found ten types",
                "Only one type is about the product itself",
                "Others: profit model, network, service, channel, brand"]},
    {"heading": "M-Pesa: more than technology",
     "points": ["Launched in Kenya in 2007", "Ran from a SIM card menu, so basic phones worked",
                "Agents put cash in and took it out", "Small fees paid for the service"]},
    {"heading": "Three horizons",
     "points": ["Horizon 1: improve today's business", "Horizon 2: build next to it",
                "Horizon 3: explore bold bets", "One study of outperformers: about 70%, 20%, 10%. A guide, not a rule"]},
    {"heading": "What gets in the way",
     "points": ["Old systems that are hard to change", "Teams measured on separate goals",
                "A feeling that waiting is safer", "The answer: small, quick experiments"]},
    {"heading": "Remember",
     "points": ["A PDF online is a step, not transformation",
                "Ask what changes for the client, process and business", "Look beyond technology to all ten types"]},
]

SLIDE_NOTES = [
    ("Title", "Welcome the group. Say that this is a short introduction for anyone at Minet, with no technical background needed."),
    ("What you will be able to do", "Read the four aims. Ask people to think of one digital change they have seen at work in the last year."),
    ("Three steps", "Walk along the staircase. The key question at each step is what changes: the files, the process, or the business itself."),
    ("Ten types of innovation", "Explain the three groups. Point out that a better product is only one of ten, and ask which types people see in their own area."),
    ("Three horizons", "Describe each horizon. Say clearly that 70, 20 and 10 comes from one study and is a starting point, not a target."),
    ("How new ideas spread", "Show the five groups and the chasm. Ask who in the room tries new things first, and who waits for proof."),
    ("Case study: M-Pesa", "Show the flow step by step. Ask the group to name the types before you reveal them, and stress that several types worked together."),
    ("What gets in the way", "Invite one example of each barrier. Use the four-part picture to show that technology, process, skills and culture have to move together. Then introduce small experiments."),
    ("Key takeaways", "Read the four points slowly. Ask each person to note one thing they will look at differently."),
    ("Check your understanding", "Explain how the check works and that people can review the course between attempts."),
]


VIDEO_FILE = "lesson-1-explainer.mp4"


def build(db, owner, media_dir: Path, publish: bool, custom_video: bool | None = None) -> Course:
    """`custom_video`: use the finished video in the media folder (None = if it is there). Without it
    the lesson gets a narration script and the worker records and builds the video."""
    course = Course(
        slug=unique_slug(db, TITLE), title=TITLE, owner_id=owner.id, origin="manual",
        category="Digital", difficulty="Explorer",
        summary=("Learn the difference between digitising, digitalising and transforming a business. Spot the ten "
                 "types of innovation in real cases from Kenya and abroad, and plan a small test for a digital idea."),
        description=("This course is for colleagues across Minet. You do not need a technical background. It has one "
                     "short narrated video, a ten-slide overview, three real cases, a hands-on worksheet, a reading on "
                     "what gets in the way, quick checks along the way and a short final quiz. It takes about 30 minutes."),
        objectives=["Tell digitisation, digitalisation and digital transformation apart",
                    "Use the ten types of innovation and the three horizons to look beyond a new app",
                    "Spot the types of innovation at work in real cases from Kenya and abroad",
                    "Describe how a new idea spreads, and why it can stall",
                    "Name common barriers to digital innovation and plan a small experiment"],
        target_audience="Colleagues across Minet. No technical background needed.",
        tags=["digital innovation", "digitalisation", "ten types of innovation", "three horizons", "explorer"],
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
    # Eight pictures. Each one is used once, in the place where it helps most.
    img = {name: media(f"{name}.png", "image/png", "image") for name in (
        "digitisation-to-transformation", "ten-types-of-innovation", "three-horizons", "adoption-curve",
        "mpesa-how-it-works", "four-pillars", "three-cases-ten-types", "small-experiment-loop")}
    worksheet = media("ten-types-worksheet.pdf", "application/pdf", "document")

    def picture(lesson_, name, title, alt, caption):
        if img[name]:
            image_block(lesson_, title, img[name], alt, caption)

    # ================= Module 1: Start here =================
    m1 = CourseModule(title="Start here", position=0, is_published=True,
                      description="A short video and a ten-slide overview of the main ideas.")
    course.modules.append(m1)

    l1 = lesson(m1, "Putting a PDF online is not digital transformation", "video", 4,
                "A short narrated video on the three steps from paper to a new way of working.",
                ["Tell digitisation, digitalisation and digital transformation apart",
                 "Explain why technology alone is not innovation"])
    use_video = (media_dir / VIDEO_FILE).exists() if custom_video is None else custom_video
    if use_video:
        mp4 = media("lesson-1-explainer.mp4", "video/mp4", "video")
        vtt = media("lesson-1-explainer.vtt", "text/vtt", "document")
        chapters_file = media_dir / "lesson-1-explainer.chapters.json"
        chapters = json.loads(chapters_file.read_text(encoding="utf-8")) if chapters_file.exists() else None
        try:
            seconds = probe.probe(media_dir / VIDEO_FILE).duration
        except probe.MediaInvalid:
            seconds = None
        video_block(l1, mp4, vtt, chapters, seconds, title="Lesson video")
        # The transcript is plain text, not a narration script, so the platform never tries to rebuild the video.
        transcript = "".join(f"<p>{p}</p>" for p in vscript.transcript_paragraphs())
        block(l1, "notes", "Transcript", {"html": transcript, "collapsed": True})
    else:
        narration_block(l1, VIDEO_PARAGRAPHS, VIDEO_SLIDES)
    block(l1, "key_takeaways", "Key takeaways", {"items": [
        "Digitisation turns paper into digital files. Digitalisation improves a process. Digital transformation changes the business.",
        "Putting a form online is a useful step, but it is not transformation.",
        "Technology is one ingredient. Innovation also covers how we earn, who we work with and how clients feel."]})

    l2 = lesson(m1, "Digital innovation in ten slides", "slides", 6,
                "Ten slides with six diagrams that cover the main ideas. Use the arrow keys or the buttons to move.",
                ["See how the main ideas fit together", "Look at M-Pesa through the ten types"])
    block(l2, "slide", "1. Introduction to Digital Innovation",
          {"html": "<p>Digital | Explorer | about 30 minutes</p><p>Minet Innovation Academy</p>"})
    block(l2, "slide", "2. What you will be able to do", {"html": """
<ul>
<li>Tell digitisation, digitalisation and digital transformation apart</li>
<li>Use the ten types and three horizons to look beyond a new app</li>
<li>Name common barriers and how small experiments help</li>
<li>Describe how a new idea spreads</li>
</ul>"""})
    block(l2, "slide", "3. Three steps, each going further", {"html": """
<table>
<thead><tr><th>Step</th><th>What changes</th><th>Illustrative example</th></tr></thead>
<tbody>
<tr><td>Digitisation</td><td>Paper becomes files</td><td>Scan a claim form</td></tr>
<tr><td>Digitalisation</td><td>A process works better</td><td>Claims routed from a portal</td></tr>
<tr><td>Digital transformation</td><td>The offer and model change</td><td>Cover that switches on when needed</td></tr>
</tbody>
</table>"""})
    picture(l2, "digitisation-to-transformation", "From paper to a new way of working",
            "Three steps rising from left to right: digitisation, digitalisation and digital transformation, each with a short example.",
            "The three steps from paper to a new way of working. Examples are illustrative.")
    block(l2, "slide", "4. Ten types of innovation, in financial services", {"html": """
<ul>
<li><strong>Configuration:</strong> profit model, network, structure, process</li>
<li><strong>Offering:</strong> product performance, product system</li>
<li><strong>Experience:</strong> service, channel, brand, customer engagement</li>
<li>Strong ideas combine several types</li>
</ul>"""})
    picture(l2, "ten-types-of-innovation", "The ten types of innovation",
            "Ten cards in three groups: configuration, offering and experience. Five cards are marked as types M-Pesa used.",
            "The ten types of innovation, from Doblin. The red dots show the types M-Pesa used, on one reading of the case.")
    block(l2, "slide", "5. Three horizons", {"html": """
<ul>
<li>Horizon 1: improve the core business</li>
<li>Horizon 2: build next to the core</li>
<li>Horizon 3: explore bold bets</li>
<li>Outperforming firms in one study: about 70%, 20% and 10%. A guide, not a rule.</li>
</ul>"""})
    picture(l2, "three-horizons", "Three horizons",
            "Three circles sized 70, 20 and 10 per cent for the core, adjacent and transformational horizons.",
            "A typical share of innovation effort in outperforming firms, and the share of long-term returns, from one study.")
    block(l2, "slide", "6. How a new idea spreads", {"html": """
<ul>
<li>Five groups: innovators 2.5%, early adopters 13.5%, early majority 34%, late majority 34%, laggards 16%</li>
<li>Ideas often stall at the chasm, between early adopters and the early majority</li>
<li>Involve users early to cross it</li>
</ul>"""})
    picture(l2, "adoption-curve", "How a new idea spreads",
            "A bell curve split into five groups of adopters, with a marker for the chasm between early adopters and the early majority.",
            "The adoption curve (Rogers) and the chasm (Moore).")
    block(l2, "slide", "7. Case study: M-Pesa in Kenya", {"html": """
<ul>
<li>Launched in 2007 by Safaricom</li>
<li>Ran from a SIM card menu, so basic phones worked</li>
<li>Agents put cash in and took it out</li>
<li>Small fees paid for the service</li>
<li>Several types worked together, not only technology</li>
</ul>"""})
    picture(l2, "mpesa-how-it-works", "How M-Pesa moves money",
            "Four steps in a row: cash in at an agent, money on the phone, send from a menu, and cash out at an agent. Small fees pay for the service.",
            "How M-Pesa moves money, and the type of innovation at work in each step.")
    block(l2, "slide", "8. What gets in the way", {"html": """
<ul>
<li>Old systems that are hard and costly to change</li>
<li>Teams measured on separate goals</li>
<li>A feeling that waiting is safer</li>
<li>Small experiments show what works</li>
</ul>"""})
    picture(l2, "four-pillars", "Four things must move together",
            "Four boxes around a circle labelled value for the client: technology, process, people's skills and culture, each with a note on when it stalls.",
            "Technology alone rarely changes a business. These four tend to stall together.")
    block(l2, "slide", "9. Key takeaways", {"html": """
<ul>
<li>A PDF online is a step, not transformation</li>
<li>Ask what changes for the client, the process and the business</li>
<li>Look at all ten types, not only the product</li>
<li>Balance today's business with bold bets, and test small</li>
</ul>"""})
    block(l2, "slide", "10. Check your understanding", {"html": """
<p>Two quick checks come next, then the cases. The final quiz has eight questions. You need 70% to pass and you have three attempts.</p>"""})
    check_block(l2, "Which of these is an example of digitalisation?",
                opts("Scanning paper claim forms into PDFs",
                     "Clients send claims through a portal, and each claim is routed to the right person automatically",
                     "Launching cover that switches on only for the time it is needed"), ["b"],
                "Digitalisation uses digital tools to improve how a process works. Scanning is digitisation, and a new kind of offer is digital transformation.")
    check_block(l2, "Which statement about the 70-20-10 split is right?",
                opts("Every company must follow it",
                     "It is a common starting point from one study, and the best balance differs between companies",
                     "It means that 70% of new ideas succeed"), ["b"],
                "The split comes from one study of companies that did better than their peers. Treat it as a starting point for a conversation, not a target.")
    notes_html = "".join(f"<h4>{n}. {title}</h4><p>{text}</p>" for n, (title, text) in enumerate(SLIDE_NOTES, 1))
    block(l2, "notes", "For workshops: presenter notes", {"html": notes_html, "collapsed": True})
    block(l2, "key_takeaways", "Key takeaways", {"items": [
        "Three steps: digitisation, digitalisation and digital transformation.",
        "Ten types of innovation, three horizons and an adoption curve give you ways to look beyond an app.",
        "Barriers are real, and small experiments are a practical way past them."]})

    # ================= Module 2: See it in action =================
    m2 = CourseModule(title="See it in action", position=1, is_published=True,
                      description="Real cases, and a worksheet to try the ten types on an idea of your own.")
    course.modules.append(m2)

    l3 = lesson(m2, "Three cases: M-Pesa, Pula and Lemonade", "reading", 6,
                "Look at three real cases and name the types of innovation at work in each.",
                ["Name the types of innovation in a real case", "See how several types work together"])
    block(l3, "rich_text", "Why look at cases", {"html": """
<p>Ideas on a page are one thing. Real cases show how several types of innovation work together. Here you will read three short cases, from Kenya and from abroad, and then compare them. For each one, try to name the types before you read the answer.</p>
<p>The cases come from public company information. They are here to learn from, not to rank. They say nothing about how well each company is doing today.</p>"""})
    block(l3, "rich_text", "Case 1: M-Pesa (Kenya, 2007)", {"html": """
<p>Safaricom launched M-Pesa with Vodafone in March 2007. People could send and store money using a menu on the SIM card, so it worked on basic phones. A bank account was not needed.</p>
<p>A wide network of local agents handled cash in and cash out, which gave people places to use the service close to home. Small fees on transactions paid for it.</p>
<p><strong>Types you can spot:</strong> product performance, network, channel, service and profit model.</p>"""})
    block(l3, "rich_text", "Case 2: Pula (Kenya, 2015)", {"html": """
<p>Pula is an insurance technology company based in Nairobi. Rose Goslinga and Thomas Njeru started it in 2015. Many small farmers have never bought insurance, and most insurers do not serve them.</p>
<p>Pula bundles insurance with things farmers already buy, such as seed and fertiliser, through partners like seed companies, banks and governments. The cover is based on an index. It uses satellite and yield data, so a payout does not depend on a visit to each farm. Pula also offers digital advice on farming. Insurance and reinsurance companies underwrite the products.</p>
<p><strong>Types you can spot:</strong> product system, network, channel, process, service and profit model.</p>"""})
    block(l3, "rich_text", "Case 3: Lemonade (USA, 2015)", {"html": """
<p>Lemonade started in New York in 2015. Customers buy renters or home cover in an app, and they chat with a bot to sign up and to make a claim.</p>
<p>Lemonade takes a flat fee from the premium, pays claims from the rest, and gives any money left over to charities that customers choose. The company calls this the Giveback. It says this removes the temptation to hold back a fair claim.</p>
<p><strong>Types you can spot:</strong> profit model, process, service, channel, brand and customer engagement.</p>"""})
    picture(l3, "three-cases-ten-types", "Three cases, ten types",
            "A grid with the ten types down the side and three cases across: M-Pesa, Pula and Lemonade. Red dots mark the types clearly at work. M-Pesa has five, Pula six and Lemonade six.",
            "The ten types in three cases. This is one reading of each case, not the only one.")
    block(l3, "rich_text", "What the cases have in common", {"html": """
<ul>
<li><strong>None relied on technology alone.</strong> Agents, partners, a flat fee and a charity promise mattered as much as the phone or the app.</li>
<li><strong>Each combined five or six types.</strong> A better product was only part of the story.</li>
<li><strong>Each changed how money is earned.</strong> The profit model was part of the idea, not an afterthought.</li>
<li><strong>Each started from a problem real people had.</strong> Moving cash safely, getting cover on a small farm, and claims that feel like a fight.</li>
</ul>"""})
    check_block(l3, "Pula bundles insurance with seed and fertiliser. Which type of innovation does this show most clearly?",
                opts("Product system", "Brand", "Structure", "Customer engagement"), ["a"],
                "A product system links a main offer with the products and services that go with it. Selling through input suppliers also uses the channel type.")
    check_block(l3, "Lemonade takes a flat fee and gives unclaimed money to charities that customers choose. Which type is this mainly?",
                opts("Profit model", "Process", "Network", "Structure"), ["a"],
                "How a business earns, and what it does with what is left, is the profit model.")
    block(l3, "key_takeaways", "Key takeaways", {"items": [
        "Real innovations combine several types. Look for them in the money, the partners, the channel and the experience.",
        "A new technology is rarely enough. People, partners and promises matter too.",
        "Naming the types helps you ask better questions about your own ideas."]})

    l4 = lesson(m2, "Try it: look at an idea through the ten types", "reading", 4,
                "A worked example and a one-page worksheet to use on an idea of your own.",
                ["Use the ten types to look at an idea", "Find one type you could add"])
    block(l4, "rich_text", "What you will do", {"html": """
<p>In about four minutes you will look at one idea through all ten types. Use an idea from your own work, or the practice idea below. You do not need to finish. The aim is to see more options than you saw before.</p>"""})
    block(l4, "rich_text", "A worked example", {"html": """
<p>This example is illustrative. It is not a Minet plan.</p>
<p><strong>The idea:</strong> a claim tracker that sends clients a short message at each step of their claim.</p>
<table>
<caption>The ten types, looked at through this idea</caption>
<thead><tr><th>Type</th><th>Does the idea use it?</th></tr></thead>
<tbody>
<tr><td>Service</td><td>Yes. Clients are told where their claim has got to.</td></tr>
<tr><td>Process</td><td>Yes. Each step has to be recorded digitally.</td></tr>
<tr><td>Channel</td><td>Could. Use a messaging app clients already use.</td></tr>
<tr><td>Customer engagement</td><td>Could. Make it easy to ask a question in reply.</td></tr>
<tr><td>Profit model, network, structure, product performance, product system, brand</td><td>Not yet. Which one could you add?</td></tr>
</tbody>
</table>"""})
    block(l4, "rich_text", "How to do it", {"html": """
<ol>
<li>Write your idea in one or two sentences.</li>
<li>Go through the ten types in turn. Tick each one the idea uses today.</li>
<li>Pick one type you have not used. Ask: what if we changed this too?</li>
<li>Choose a horizon: 1 (core), 2 (adjacent) or 3 (transformational).</li>
<li>Write one small experiment you could run. The next lesson shows you how.</li>
</ol>"""})
    if worksheet:
        media_block(l4, "document", "Ten types check (PDF, one page)", worksheet)
    check_block(l4, "A team lets clients buy cover from a retailer's checkout page. Which type does this show?",
                opts("Channel", "Brand", "Process", "Structure"), ["a"],
                "Channel is how clients reach you. Offering cover where people already shop is a channel idea.")
    check_block(l4, "An idea only improves a product's features. Which questions could you ask next? Choose all that apply.",
                opts("How could we change the way we earn money?",
                     "Who could we work with to reach clients?",
                     "How do clients find us and get help?",
                     "Could we make our logo bigger?"), ["a", "b", "c"],
                "The first three open up the profit model, the network and the channel and service types. A bigger logo does not change the idea.")
    block(l4, "key_takeaways", "Key takeaways", {"items": [
        "Going through all ten types shows options you would miss if you only looked at the product.",
        "You do not need to use every type. Look for one or two you could add.",
        "Write the idea down. It is much easier to improve something you can see."]})

    # ================= Module 3: Make it happen =================
    m3 = CourseModule(title="Make it happen", position=2, is_published=True,
                      description="What gets in the way of a good idea, and how a small experiment helps.")
    course.modules.append(m3)

    l5 = lesson(m3, "Getting a digital idea past the barriers", "reading", 5,
                "Three common barriers, who to test with first, and how to plan a small experiment.",
                ["Name common barriers and what helps", "Plan a small experiment for an idea"])
    block(l5, "rich_text", "Why good ideas stall", {"html": """
<p>Most digital ideas do not fail because the technology does not work. They stall because of what surrounds them.</p>
<table>
<caption>Three common barriers</caption>
<thead><tr><th>Barrier</th><th>What it looks like</th><th>What helps</th></tr></thead>
<tbody>
<tr><td>Legacy debt</td><td>Old systems and quick fixes make every change slow and costly.</td><td>Start with one small piece that connects to the old system, and replace parts over time.</td></tr>
<tr><td>Separate goals</td><td>Teams are measured on their own targets, and nobody owns the whole client journey.</td><td>Agree one shared goal and name one owner for the journey.</td></tr>
<tr><td>Fear of risk</td><td>Waiting feels safer than trying something new.</td><td>Make the test small, so being wrong costs little.</td></tr>
</tbody>
</table>"""})
    block(l5, "rich_text", "Four things need to move together", {"html": """
<p>Industry white papers on digital change describe four things that have to move together. New software without the other three tends to stall.</p>
<ul>
<li><strong>Technology:</strong> tools that fit the job and connect to the systems you already have.</li>
<li><strong>Process:</strong> work redesigned around the client, not copied from paper.</li>
<li><strong>People's skills:</strong> colleagues who learn the new tools and feel trusted to use them.</li>
<li><strong>Culture:</strong> teams that share goals, test small and learn from what happens.</li>
</ul>"""})
    check_block(l5, "Two teams are measured on separate targets, and nobody owns the whole client journey. What helps most?",
                opts("Agree one shared goal and name one owner for the journey",
                     "Buy new software",
                     "Wait for a quieter year",
                     "Ask each team for a longer report"), ["a"],
                "Separate goals are a barrier of culture and measures, not of technology. A shared goal and one owner fix the cause.")
    block(l5, "rich_text", "Who to test with first", {"html": """
<p>Remember the adoption curve. Early adopters like new things. They will try a rough first version and tell you what is wrong with it. The cautious majority wants something that works and is easy to use.</p>
<p>So start with the keen few, listen, and improve. Then widen to everyone else. Many ideas stall because they jump from a handful of fans to the whole organisation in one step.</p>"""})
    block(l5, "rich_text", "Plan a small experiment", {"html": """
<p>A small experiment is a quick, low-cost test with a few real clients or colleagues, over a few weeks. It makes it easier for cautious teams to say yes, because it costs little and teaches a lot.</p>"""})
    picture(l5, "small-experiment-loop", "A small experiment, step by step",
            "Four steps in a row: pick one question, try it small, look at what happened, and decide. An arrow leads back to step one.",
            "A small experiment, step by step. Use what you learn in the next test.")
    block(l5, "rich_text", "An example", {"html": """
<p>This example is illustrative.</p>
<ul>
<li><strong>Question:</strong> Will clients use a claim tracker?</li>
<li><strong>Try:</strong> send status messages to 20 clients for four weeks.</li>
<li><strong>Look:</strong> how many clients opened the messages, and what did they ask?</li>
<li><strong>Decide:</strong> carry on, change the messages, or stop.</li>
</ul>"""})
    check_block(l5, "What makes an experiment small? Choose all that apply.",
                opts("A few people", "A few weeks", "Low cost", "A full launch to every client"), ["a", "b", "c"],
                "A small experiment tests one question with a few people, for a few weeks, at low cost. A full launch is not small.")
    block(l5, "key_takeaways", "Key takeaways", {"items": [
        "Ideas stall because of old systems, separate goals and fear of risk, more often than because of the technology.",
        "Technology, process, skills and culture need to move together.",
        "Start with the keen few, then widen. Test one question, small, and decide: carry on, change or stop."]})

    # ================= Module 4: Check =================
    m4 = CourseModule(title="Check your understanding", position=3, is_published=True,
                      description="A short quiz. You need 70% to pass.")
    course.modules.append(m4)

    l6 = lesson(m4, "Final quiz", "assessment", 5,
                "Eight questions. You need 70% to pass.", rule="assessment")
    block(l6, "rich_text", "Before you start", {"html": "<p>This quiz covers the three steps, the ten types, the three horizons and the barriers to digital innovation. Four questions check what you remember. Four ask you to apply it to a short situation. You have three attempts, and you can go back to any lesson between them.</p>"})
    block(l6, "rich_text", "Course information", {"html": f"""
<ul>
<li><strong>Audience and level:</strong> Colleagues across Minet. Explorer level.</li>
<li><strong>Estimated time:</strong> About 30 minutes.</li>
<li><strong>Pass criteria:</strong> Score at least 70% on the final quiz. You have three attempts.</li>
<li><strong>Content owner:</strong> {owner.name}, Innovation Academy.</li>
<li><strong>Next review date:</strong> {REVIEW_DATE}.</li>
<li><strong>Recommended next course:</strong> {NEXT_COURSE}.</li>
</ul>"""})
    block(l6, "rich_text", "Sources and further reading", {"html": """
<p>This course explains the ideas in its own words. It draws on the sources below, which were not written by Minet. Their authors and publishers keep all rights. Examples marked illustrative are not real Minet processes.</p>
<ol>
<li>Larry Keeley, Ryan Pikkel, Brian Quinn and Helen Walters (2013). <em>Ten Types of Innovation: The Discipline of Building Breakthroughs</em>. Wiley. Doblin, part of Deloitte.</li>
<li>Bansi Nagji and Geoff Tuff (2012). Managing Your Innovation Portfolio. <em>Harvard Business Review</em>, May 2012.</li>
<li>Everett Rogers (2003). <em>Diffusion of Innovations</em>, 5th edition. Free Press.</li>
<li>Geoffrey Moore (1991). <em>Crossing the Chasm</em>. HarperBusiness.</li>
<li>Gregory Vial (2019). Understanding Digital Transformation: A Review and a Research Agenda. <em>Journal of Strategic Information Systems</em>, 28(2). Further reading.</li>
<li>Alemba (2017). <em>Developing a Digital Transformation Strategy</em>, white paper. McKinsey Global Institute (2015). <em>Digital Globalization: The New Era of Global Flows</em>.</li>
<li>M-Pesa: company histories from Vodafone and Safaricom (launch in Kenya, March 2007), and the history of M-PESA published by FSD Kenya.</li>
<li>Pula: the company profile on MIT Solve, and TechCrunch, "Kenya-based Pula gets $20M Series B funding" (14 April 2024).</li>
<li>Lemonade: the company's own explanation of its flat fee and Giveback (lemonade.com/giveback), and CNBC, "Peer-to-peer companies set their sights on disrupting the insurance industry" (21 September 2016).</li>
</ol>"""})

    quiz = add_quiz(db, course, m4, l6, "Introduction to Digital Innovation quiz",
                    "Choose the best answer. Some questions allow more than one answer, and they say so.")


    def q(prompt, kind, options, correct, why):
        add_question(quiz, owner, prompt, kind, options, correct, why)

    # Four questions that check recall and understanding
    q("Which best describes digitisation?", "single",
      opts("Using digital tools to improve how a process runs",
           "Turning paper or other analogue records into digital files",
           "Reinventing the business model with digital technology",
           "Moving all staff to remote work"), ["b"],
      "Digitisation is the conversion of paper records into digital form, such as scanning a claim form. Option a describes digitalisation and option c describes digital transformation.")
    q("True or false: digital transformation simply means buying new software.", "truefalse",
      TRUE_FALSE, ["false"],
      "Technology is one ingredient. Digital transformation changes the business itself: what it offers, how it earns and how clients experience it.")
    q("Which of these are types of innovation in the Doblin ten types? Select all that apply.", "multiple",
      opts("Profit model", "Network", "Channel", "Office size"), ["a", "b", "c"],
      "Profit model, network and channel are three of the ten types. Office size is not one of them.")
    q("In the three horizons view, which describes Horizon 3?", "single",
      opts("Improving today's core business",
           "Building new offers next to the core",
           "Exploring bold bets that may create new businesses",
           "Reducing costs in the back office"), ["c"],
      "Horizon 3 is about bold, transformational bets. Improving the core is Horizon 1 and building next to the core is Horizon 2.")

    # Four questions that apply the ideas to a short situation
    q("A broker lets clients upload claim documents in an online portal, and each claim is sent to the right handler automatically. Which step is this?", "single",
      opts("Digitisation", "Digitalisation", "Digital transformation", "None of these"), ["b"],
      "A digital tool improves how an existing process works, but the business itself is the same. That is digitalisation.")
    q("A team plans a new cover and works only on its features and a new app. A colleague asks how it will be sold and how clients will pay. Which types of innovation is the colleague adding?", "single",
      opts("Channel and profit model",
           "Only product performance",
           "Structure and brand only",
           "None, because these are technology questions"), ["a"],
      "How the cover is sold is the channel, and how clients pay and how the business earns is the profit model. Both go beyond the product.")
    q("A leader wants to protect today's business and still explore the future. Which actions fit a balanced portfolio? Select all that apply.", "multiple",
      opts("Keep most effort on improving the core business",
           "Put a smaller share into ideas next to the core",
           "Set aside a small share for bold bets",
           "Stop work on today's products to focus only on new ones"), ["a", "b", "c"],
      "A balanced portfolio spreads effort across the three horizons, with the largest share usually on the core. Stopping today's work would put the business at risk.")
    q("A pilot of a new digital service is stuck. Teams are measured on separate targets, and nobody owns the whole client journey. What fits best?", "single",
      opts("Separate goals: agree a shared goal and run a small joint experiment",
           "Legacy systems: replace everything at once",
           "Fear of risk: wait until the idea is perfect",
           "Low demand: stop the pilot straight away"), ["a"],
      "Separate goals are a common barrier. A shared goal and a small joint experiment let the teams learn together at low cost and low risk.")

    finish(db, course, owner, publish)
    return course


def build_and_queue(db, owner, media_dir: Path, publish: bool) -> Course:
    """Build the course, then ask the worker to record the narration and build the video."""
    course = build(db, owner, media_dir, publish)
    queued = queue_videos(db, course, owner)
    if queued:
        print(f"Queued {queued} lesson video. The worker records the narration and builds it "
              f"(the API, the worker and the voice must be running).")
    else:
        print(f"Used the finished video {VIDEO_FILE} with its captions and chapters. No video job is needed.")
    return course


if __name__ == "__main__":
    run_cli(TITLE, MEDIA, build_and_queue, label="Course 5")
