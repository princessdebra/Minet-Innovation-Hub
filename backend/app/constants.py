SOURCES = ["Client insights", "Employee ideas", "Partners", "Market signals"]
HORIZON_CHOICES = ["Core", "Adjacent", "Transformational", "Not sure"]
MENTOR_AREAS = ["Customer research", "Data", "Operations", "Technology"]

LIBRARY_CATEGORIES = [
    {"slug": "playbooks", "title": "Experiment playbooks",
     "description": "Reusable templates, methods and checklists.",
     "meta": "Templates and checklists", "cta": "Browse templates"},
    {"slug": "case-studies", "title": "Case studies",
     "description": "What we tried, what happened and what we learned.",
     "meta": "Experiment learnings", "cta": "Read learnings"},
    {"slug": "market-insights", "title": "Market insights",
     "description": "Research, trends and external inspiration.",
     "meta": "Research and trends", "cta": "Explore insights"},
    {"slug": "lessons", "title": "Lessons learned",
     "description": "What changed our thinking, including tests that did not work.",
     "meta": "Evidence and decisions", "cta": "Explore lessons"},
]

# The path an idea follows once it is submitted. "Source" is the submission stage; the rest are the
# gates the Innovation team moves it through. The older Assess / Test / Scale-Adapt-Stop stages stay
# for experiments.
IDEA_PIPELINE = ["Source", "Validate", "Incubate", "Build", "Pilot", "Launch", "Scale"]
IDEA_STAGE_DESCRIPTIONS = {
    "Validate": "Check the problem is real, the fit is strategic and the idea has a clear owner.",
    "Incubate": "Shape the concept, test the assumptions and form a team.",
    "Build": "Build the first working version of the solution.",
    "Pilot": "Try it with a small, real group and measure what happens.",
    "Launch": "Release it to its intended users.",
    "Scale": "Grow what works across the business.",
}
