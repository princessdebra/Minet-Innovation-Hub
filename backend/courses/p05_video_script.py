"""The words and the structure of the Course 5 explainer video (lesson 1).

One place for what is said and when each point appears on screen. The video maker
(make_p05_video.py) and the course builder (p05_digital_innovation.py, for the transcript and the
chapters) both read it, so they can never drift apart.

Each slide has:
  key        which drawing to use in make_p05_video.py
  tracker    the small label above the headline
  title      the headline. It states the point of the slide in a full sentence.
  source     the source line at the foot of the slide
  sentences  what the narrator says, one short sentence at a time
  builds     for each step in the build-up of the slide, the number of the sentence at which it
             appears. A step at sentence 0 is already there when the slide opens.
"""

SLIDES = [
    {
        "key": "hook", "tracker": "The big picture",
        "title": "A PDF on the website is a first step, not digital transformation",
        "source": "Illustrative example. It is not a Minet process.",
        "sentences": [
            "Imagine a client who wants to change the address on their policy.",
            "Today they print a form, sign it, scan it and email it to us.",
            "So we put the form on our website as a PDF.",
            "Is that digital transformation?",
            "Not yet.",
            "It is a useful first step, but it is only the start.",
        ],
        "builds": [0, 1, 2, 3, 4],
    },
    {
        "key": "steps", "tracker": "Three steps",
        "title": "Digital change goes in three steps, and many organisations stop after two",
        "source": "Examples are illustrative.",
        "sentences": [
            "There are three steps on the way.",
            "The first is digitisation.",
            "This means turning paper into digital files, such as scanning a claim form into a PDF.",
            "The work itself does not change.",
            "The information is simply easier to store and to find.",
            "The second step is digitalisation.",
            "Here we use digital tools to improve how the work is done.",
            "For example, a client sends a claim through an online portal, and it is sent to the right person automatically.",
            "The client no longer needs to visit a branch.",
            "The business is the same, but the process is better.",
            "The third step is digital transformation.",
            "Now the business itself changes: what we offer, how we earn, and how clients experience us.",
            "Imagine cover that switches on for exactly the time it is needed, arranged on a phone.",
            "This example is illustrative.",
            "It is a new kind of offer, not a faster version of the old one.",
            "Many organisations stop at step one or two, because buying technology feels like progress.",
            "But technology is only one ingredient.",
        ],
        "builds": [1, 5, 10, 15],
    },
    {
        "key": "types", "tracker": "Ten types",
        "title": "Only one of the ten types of innovation is about the product itself",
        "source": "Source: Keeley, Pikkel, Quinn and Walters, Ten Types of Innovation, Wiley (2013). Doblin, part of Deloitte.",
        "sentences": [
            "A well-known study looked at more than two thousand successful innovations and found ten types.",
            "Only one is about the product itself.",
            "The others cover how we make money, who we work with, and how clients meet us.",
        ],
        "builds": [0, 1, 2],
    },
    {
        "key": "mpesa", "tracker": "Case: M-Pesa",
        "title": "M-Pesa worked because five types of innovation moved together, not because of one gadget",
        "source": "Source: Safaricom and Vodafone company histories; FSD Kenya, history of M-PESA. The types shown are one reading of the case.",
        "sentences": [
            "M-Pesa in Kenya shows this well.",
            "It began in 2007, and it ran from a menu on the SIM card, so it worked on basic phones.",
            "But the phone was not the whole story.",
            "A network of agents let people put cash in and take it out.",
            "Small fees paid for the service.",
            "Several types of innovation worked together.",
        ],
        "builds": [1, 3, 4, 5],
    },
    {
        "key": "horizons", "tracker": "Three horizons",
        "title": "Most effort goes to the core, but most long-term returns came from bold bets",
        "source": "Source: Nagji and Tuff, Managing Your Innovation Portfolio, Harvard Business Review (May 2012). Three horizons: McKinsey.",
        "sentences": [
            "Good ideas also need balance.",
            "Leaders often think in three horizons.",
            "Horizon one improves today's business.",
            "Horizon two builds something new next to it.",
            "Horizon three explores bold bets.",
            "One well-known study found that firms that did better put about seventy per cent of their effort into the first, twenty into the second and ten into the third.",
            "It is a guide, not a rule.",
            "In the same study, most of the long-term returns came from the boldest bets.",
        ],
        "builds": [1, 2, 3, 4, 5, 6, 7],
    },
    {
        "key": "adoption", "tracker": "How ideas spread",
        "title": "Many digital ideas stall in the gap between the keen few and the cautious majority",
        "source": "Source: Everett Rogers, Diffusion of Innovations (2003); Geoffrey Moore, Crossing the Chasm (1991).",
        "sentences": [
            "New ideas do not spread all at once.",
            "A few keen early users will try almost anything.",
            "The cautious majority wants proof that it works, and that it is easy to use.",
            "Many ideas stall in the gap between the two.",
            "So involve the people who will use the idea from the start.",
        ],
        "builds": [1, 2, 3, 4],
    },
    {
        "key": "barriers", "tracker": "What gets in the way",
        "title": "Ideas stall on old systems, separate goals and fear of risk. Small tests are the way through",
        "source": "Source: industry white papers on digital change (Alemba, 2017; McKinsey Global Institute, 2015).",
        "sentences": [
            "Finally, even good ideas meet obstacles.",
            "Old systems are hard to change.",
            "Teams are measured on their own goals, not shared ones.",
            "And it can feel safer to do nothing.",
            "The answer is not a giant project.",
            "It is small, quick experiments that show what works, with colleagues and clients involved from the start.",
        ],
        "builds": [1, 2, 3, 4, 5],
    },
    {
        "key": "close", "tracker": "So what",
        "title": "Three questions to ask of any digital idea",
        "source": "Minet Innovation Academy. Introduction to Digital Innovation.",
        "sentences": [
            "So, putting a PDF online is not digital transformation.",
            "It is a step.",
            "Ask what changes for the client, for the process and for the business.",
            "Then look beyond technology, to all ten types.",
            "And test small before you scale.",
            "In the next lessons you will practise exactly that.",
        ],
        "builds": [2, 3, 4],
    },
]

COURSE = "Introduction to Digital Innovation"
LESSON = "Putting a PDF online is not digital transformation"


def words() -> int:
    return sum(len(s.split()) for slide in SLIDES for s in slide["sentences"])


def transcript_paragraphs() -> list[str]:
    """One paragraph per slide, for the transcript under the video."""
    return [" ".join(slide["sentences"]) for slide in SLIDES]
