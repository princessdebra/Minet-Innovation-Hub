"""The nudge rule catalogue.

Each rule has a trigger (evaluated in tick.py from real activity), a category the employee
can switch off, a priority, whether it may email, whether it waits for the employee's
preferred reminder hour, a cooldown, and built-in wording. Administrators can disable a
rule or change its wording (eng_message_templates) without code changes.

Wording principles: small steps, visible progress, positive reinforcement, autonomy.
No guilt, shame, fear or false urgency. Placeholders are filled only from real data.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    key: str
    category: str            # learning | milestones | recommendations | innovation
    priority: int            # higher first; deadlines and thanks outrank optional nudges
    email: bool              # may send an email (subject to preferences and caps)
    at_reminder_hour: bool   # email waits for the employee's preferred reminder time
    essential: bool          # deadline-type: bypasses the weekly engagement email cap
    cooldown_hours: int      # no second notification of this rule within this window
    title: str
    body: str
    action: str
    email_subject: str


RULES: dict[str, Rule] = {r.key: r for r in [
    Rule("learning.not_started", "learning", 50, False, True, False, 72,
         "A course is waiting for you",
         "You enrolled in {course}. Start with the first lesson today. It only takes a few minutes.",
         "Start the course", "Your course is ready when you are"),
    Rule("learning.unfinished_lesson", "learning", 60, True, True, False, 24,
         "Pick up where you left off",
         "You started \"{lesson}\" in {course}. Finish it in a few minutes and keep your progress moving.",
         "Continue the lesson", "Continue where you left off"),
    Rule("learning.missed_day", "learning", 55, True, True, False, 24,
         "Your learning journey is waiting",
         "Spend a few minutes today building a new skill. One short lesson is enough.",
         "Find a short lesson", "A few minutes of learning today?"),
    Rule("learning.reengage", "learning", 60, True, True, False, 72,
         "Ready to get back into learning?",
         "It has been {days} days since your last lesson. We have picked a few short ones you might enjoy.",
         "See suggestions", "Ready to get back into learning?"),
    Rule("learning.personalised_return", "recommendations", 65, True, True, False, 168,
         "A few lessons picked for you",
         "Here are some short, relevant courses to restart your learning: {short_list}.",
         "Browse your picks", "A few lessons picked for you"),
    Rule("learning.almost_done", "learning", 70, True, True, False, 48,
         "You're almost there!",
         "Just {remaining} lesson{plural} left to complete {course}.",
         "Finish the course", "You're almost there"),
    Rule("learning.refresher", "recommendations", 60, False, False, False, 72,
         "A refresher could help",
         "{course}'s assessment can be retaken. Reviewing the lessons first is a good next step.",
         "Review the course", "A refresher before you retry"),
    Rule("milestone.streak", "milestones", 40, False, False, False, 24,
         "{streak}-day learning streak!",
         "Fantastic consistency. You have been learning for {streak} days in a row.",
         "Keep going", "{streak}-day learning streak"),
    Rule("milestone.course_completed", "milestones", 80, True, False, False, 0,
         "Course complete: {course}",
         "Congratulations on completing {course}. {next_hint}",
         "See what's next", "Congratulations on completing {course}"),
    Rule("recommendation.new_course", "recommendations", 30, True, True, False, 72,
         "New course for you: {course}",
         "{course} was just published. {reason}",
         "Take a look", "A new course you might like"),
    Rule("innovation.new_challenge", "innovation", 50, True, True, False, 24,
         "New innovation challenge: {challenge}",
         "A new challenge is open. Have an idea that could make a difference?",
         "View the challenge", "A new innovation challenge is open"),
    Rule("innovation.deadline", "innovation", 85, True, True, True, 48,
         "There's still time: {challenge}",
         "This challenge closes in {days_left} day{plural}. There is still time to contribute.",
         "Share an idea", "There's still time to contribute"),
    Rule("innovation.viewed_no_idea", "innovation", 45, False, False, False, 72,
         "Still thinking about {challenge}?",
         "Your perspective could make a difference. Even a rough idea is a good start.",
         "Share an idea", "Still thinking about that challenge?"),
    Rule("innovation.idea_quiet", "innovation", 20, False, False, False, 720,
         "Noticed something we could improve?",
         "Share your idea with the Minet community. Small improvements count.",
         "Submit an idea", "Noticed something we could improve?"),
    Rule("innovation.idea_returned", "idea_review", 95, True, False, True, 0,
         "Your idea needs an update: {idea}",
         "The Innovation team sent \"{idea}\" back at the {stage} stage. Their feedback: {note}",
         "Update your idea", "Your idea needs an update"),
    Rule("innovation.idea_advanced", "idea_review", 88, False, False, False, 0,
         "Your idea moved forward: {idea}",
         "\"{idea}\" has passed the {previous} stage and is now at {stage}. {note}",
         "View your idea", "Your idea moved forward"),
    Rule("innovation.idea_archived", "idea_review", 87, False, False, False, 0,
         "Your idea was archived: {idea}",
         "\"{idea}\" was archived. {note}",
         "View your ideas", "Your idea was archived"),
    Rule("innovation.idea_thanks", "innovation", 90, False, False, False, 0,
         "Thank you for contributing!",
         "Your idea \"{idea}\" is now part of our innovation journey.",
         "View your ideas", "Thank you for your idea"),
]}

PLACEHOLDERS = ("course", "lesson", "streak", "remaining", "plural", "days", "days_left",
                "challenge", "idea", "short_list", "next_hint", "reason", "stage", "previous", "note")


class _Safe(dict):
    def __missing__(self, key):  # unknown placeholder -> left visible, never crashes
        return "{" + key + "}"


def render(text: str, context: dict) -> str:
    return text.format_map(_Safe({k: v for k, v in context.items() if v is not None}))


# Realistic sample data for "send me every email" demos. Never used for real notifications.
SAMPLE_CONTEXT: dict[str, tuple[dict, str]] = {
    "learning.unfinished_lesson": ({"lesson": "The Principle of Utmost Good Faith",
                                    "course": "Fundamentals of Insurance & Risk Management"},
                                   "/learn/my-learning"),
    "learning.missed_day": ({"days": 2}, "/learn/my-learning"),
    "learning.reengage": ({"days": 4}, "/learn/my-learning"),
    "learning.personalised_return": ({"short_list": "The Claims Process, Insurance Case Studies, "
                                                    "Design Thinking Fundamentals", "days": 8},
                                     "/learn/my-learning"),
    "learning.almost_done": ({"course": "Fundamentals of Insurance & Risk Management",
                              "remaining": 2, "plural": "s"}, "/learn/my-learning"),
    "milestone.course_completed": ({"course": "Fundamentals of Insurance & Risk Management",
                                    "next_hint": "A good next step: The Idea Pipeline."},
                                   "/learn"),
    "recommendation.new_course": ({"course": "Fundamentals of Insurance & Risk Management",
                                   "reason": "Related to Insurance, which you have been learning."},
                                  "/learn"),
    "innovation.new_challenge": ({"challenge": "Faster claims updates for SME clients"}, "/explore"),
    "innovation.deadline": ({"challenge": "Faster claims updates for SME clients",
                             "days_left": 2, "plural": "s"}, "/explore"),
    "innovation.idea_returned": ({"idea": "Simplify claims status updates", "stage": "Validate",
                                  "note": "Add a cost estimate and name a sponsor."}, "/workspace"),
}
