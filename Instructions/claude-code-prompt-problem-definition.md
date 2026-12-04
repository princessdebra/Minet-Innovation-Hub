# Claude Code prompt: Course 4, Problem Definition & Root Cause Analysis

Paste everything below the line into Claude Code, started in the `Minet-Innovation-Hub` folder.

Before you paste it, put these in place:
1. The three source files go in `backend/course_sources/problem-definition/`
   (`5-Whys-Root-Cause-Analysis.pptx`, `how_to_use_the_5-whys_for_root_cause_analysis.pdf`, `the-5-whys.pdf`).
2. `make_course_video.py` goes in `backend/tools/` (create the folder).

---

## Context

This is the Minet Innovation Hub (React + FastAPI + MySQL, run with Docker Compose). It has a learning module called the Innovation Academy. Courses are made of modules, lessons and content blocks, and a lesson can have a quiz.

A sample course already exists and works. Read these first and follow the same approach:
- `backend/seed_sample_course.py` (loads a full course: reading, video, PDF, quiz)
- `backend/sample_content/` (its video, thumbnail and PDF)
- `backend/app/lms_models.py`, `backend/app/routers/lms_admin.py`, `backend/app/lms_services.py`
- `frontend/src/components/lms/BlockRenderer.tsx` (the block types the player can show)

I am building the first 12 Academy courses. The catalogue is below. Today we are building **Course 4 only**.

| Priority | Course | School | Level | Duration |
|---|---|---|---|---|
| 1 | What Is Innovation? | Fundamentals | Explorer | 15 min |
| 2 | The Innovation Mindset | Fundamentals | Explorer | 20 min |
| 3 | Introduction to Design Thinking | Human-Centred Design | Explorer | 25 min |
| **4** | **Problem Definition & Root Cause Analysis** | **Human-Centred Design** | **Associate** | **30 min** |
| 5 | Introduction to Digital Innovation | Digital | Explorer | 20 min |
| 6 | Artificial Intelligence & Generative AI | Digital | Explorer | 25 min |
| 7 | Introduction to InsurTech | Insurance | Explorer | 25 min |
| 8 | Understanding the Insurance Value Chain | Insurance | Explorer | 20 min |
| 9 | Embedded Insurance Fundamentals | Insurance | Associate | 30 min |
| 10 | Value Proposition Design | Product Development | Associate | 30 min |
| 11 | Lean Startup & Experimentation | Product Development | Practitioner | 35 min |
| 12 | Spot Opportunities: The Innovation Champion's Role | Championing | Champion | 25 min |

Course 4 sits in the "Human-Centred Problem Solver" pathway, whose audience is customer-facing and operational teams, and whose outcome is the Associate level. The learners are Minet colleagues in a brokerage and risk advisory business. Many of them are not technical.

## What I want you to build

1. **A reusable course builder.** Move the shared helpers out of `seed_sample_course.py` (create asset, add block, add lesson, add quiz, remove existing course, owner lookup, `--replace` and `--draft` handling) into `backend/course_builder.py`. Keep `seed_sample_course.py` working and make it use the shared module. Do not change what the sample course produces.
2. **Course 4 as its own file**, for example `backend/courses/p04_problem_definition.py`, run with:
   `docker compose exec backend python -m courses.p04_problem_definition [--replace] [--draft]`
   It must be safe to run twice, publish by default, and put its media in `backend/courses/media/p04/`.
3. **A small catalogue file**, `backend/courses/CATALOGUE.md`, holding the 12-course table above and a short "how to add the next course" section, so I can repeat this for courses 5 to 12.
4. **Two or three short videos and a thumbnail**, made with `backend/tools/make_course_video.py` (read its docstring). It needs Pillow and ffmpeg. If ffmpeg is missing on my machine, tell me how to install it and carry on with everything else.
5. **Two downloadable PDFs** made with reportlab (already in `requirements.txt`): a "Problem statement canvas" and a "5 Whys worksheet" (a Why table with columns for the question, the answer, the evidence and a possible fix, plus space to draw a simple Why Tree).

## Course settings

- Title: `Problem Definition & Root Cause Analysis`
- Category: `Human-Centred Design` (the School)
- Level: Associate. **Problem to solve:** the API only accepts the difficulty values `Foundation`, `Intermediate` and `Advanced` (`DIFFICULTIES` in `backend/app/routers/lms_admin.py`). My levels are Explorer, Associate, Practitioner and Champion. Please add the four level names to `DIFFICULTIES` and to the fallback list in `frontend/src/pages/admin/tabs/DetailsTab.tsx`, and keep the old three valid so the sample course and the tests still pass. Keep this change small. If it grows beyond that, stop and ask me.
- Target audience: customer-facing and operational teams. No technical background needed.
- Estimated time: about 30 minutes in total across all lessons.
- Tags: `problem definition`, `root cause`, `5 whys`, `human-centred design`, `associate`
- Owner: the same author account the sample course uses.
- Objectives (4 or 5, plain language). For example: tell a symptom from a root cause, write a clear problem statement, run a 5 Whys with evidence, spot when a cause is a process gap and not a person, and choose a fix that stops the problem coming back.

## Source material and how to use it

The three files in `backend/course_sources/problem-definition/` are third-party material:
- A one-slide 5 Whys summary (late customer order example).
- *Understanding How to Use the 5-Whys for Root Cause Analysis* by Mike Sondalini, Lifetime Reliability Solutions (9 pages: the Why Table, the Why Tree, AND gates, evidence, latent causes).
- *The Five Whys* from the Asian Development Bank, 2009 (4 pages: team process, worksheet, caveats, an Amazon safety example). **This PDF is a poor scan and the extracted text is garbled.** Convert its pages to images and read them visually.

Rules for using it:
- Teach the ideas in your own words. **Do not copy sentences, tables or figures** from these files, and do not put the files themselves into the app, the Docker image or git. Add `backend/course_sources/` to `.gitignore` and `.dockerignore`.
- Do not reuse the poker and gambling example from the Sondalini paper. It is not suitable for a workplace course. Use Minet-style examples instead.
- The Amazon thumb example can be mentioned in one or two sentences with credit, or skipped.
- Add a final "Sources and further reading" block that names the three sources (title, author, publisher). Do not add web links unless I give them to you.
- **Minet examples must be clearly marked as illustrative.** Do not invent real Minet processes, figures, clients or incidents. Use believable, generic scenarios from brokerage work, such as a renewal notice sent late, a claim update that clients keep asking about, or a policy document issued with a wrong detail.

What the material teaches, to cover in the course:
- What the 5 Whys is, where it came from (Toyota, Sakichi Toyoda), and why we use it.
- Symptom versus root cause, and why fixing a symptom brings the problem back.
- Rules: focus on process and not people, use facts and not assumptions, check the chain by reading it backwards with "therefore", and treat 5 as a guideline (3 to 7 is normal).
- Each answer becomes the next question.
- Evidence for every answer. If there is no evidence, stop and go and find it.
- A question can have more than one answer, so use a Why Tree to see all the branches, and note that sometimes two causes must both be present (an AND gate).
- Look for the root cause in the system or process, and note deeper "latent" causes such as missing knowledge or habits.
- Limits: different teams can reach different answers, people stop too early, and it works best with a team and a facilitator.
- Team process: agree the problem statement first, record all the answers, follow up each one, then check the logic with others before choosing fixes.
- Problem statement detail from the paper: what, when, where, how, how much (the "3W2H"), plus the business cost.

## Suggested structure (about 30 minutes)

Adjust if you see a better flow, but keep to the time.

**Module 1: Get the problem right**
1. *Why the problem comes before the solution* (reading, 5 min). Symptoms, problems and solutions. Why jumping to a fix backfires. Link to human-centred design: start from what the client or colleague actually experiences.
2. *Writing a clear problem statement* (reading plus PDF, 5 min). Who, what, when, where, how much, and what it costs. Weak versus clear examples. Problem statement canvas PDF.

**Module 2: Find the root cause**
3. *The 5 Whys in one minute* (video, 5 min). About 50 seconds, based on the one-slide summary.
4. *Using the 5 Whys well* (reading, 6 min). The rules, evidence, process and not people, the "therefore" test, when 5 is not the right number.
5. *When there is more than one cause* (video plus reading, 4 min). Why Tree, AND gates, the limits of the method. 5 Whys worksheet PDF.
6. *A worked Minet example* (reading, 5 min). One full walk-through with a Why table that includes an evidence column, a root cause, a symptom fix and a root cause fix side by side. Clearly illustrative.
7. *Check your understanding* (quiz). 8 questions, pass mark 70%, 3 attempts. Mix single answer, true or false and select-all. Each question needs a short explanation. Test understanding (for example, spotting a symptom, spotting "human error" as a stopping point, spotting an answer with no evidence), not memory of the slide.

Add `key_takeaways` blocks to every reading lesson and a short reflection or "Try it" note where it helps. Total estimated minutes should land near 30.

## Technical rules (learned from the sample course)

- Block data for video, image and document blocks needs `src` set to `/api/lms/assets/{id}`, and `asset_id` set on the block. Assets use `visibility="course"` and the course id.
- Rich text is sanitised. Only use these tags: `p, br, strong, em, ul, ol, li, blockquote, h3, h4, table, thead, tbody, tr, th, td, caption`. Tables are fine for the Why table example. Keep them simple.
- The quiz lives on the final lesson: `lesson_type="assessment"`, `completion_rule="assessment"`, and the `Assessment` row has `lesson_id` set. Option ids are `a`, `b`, `c`, `d`. True or false uses ids `true` and `false`. `correct` is a list of ids.
- Store files through `get_storage()` from `app.storage`, not by writing to disk directly.
- Videos must be H.264 MP4. Keep each one small (a minute should be well under 1 MB).
- Do not use OpenMAIC or AI generation. It is not configured.
- Do not add Python or npm packages beyond what `requirements.txt` and `package.json` already have, except Pillow for the video tool. If Pillow is needed inside the container, add it to `requirements.txt`.

## Writing style (important)

Everything learners read must follow these rules:
- Plain, easy-to-understand English. Short sentences. British spelling.
- **No em dashes** and no en dashes used as dashes. Use full stops, commas or colons.
- Avoid AI-sounding phrases (for example "delve", "unlock", "leverage", "in today's fast-paced world", "it's important to note"). Do not open with a big claim.
- A calm, encouraging tone. Do not be too strong or preachy. Suggest, do not command.
- Define any term the first time it appears.
- Videos: short lines, one idea per line, maximum 4 lines on a slide.

## How to check your work

1. Rebuild and run: `docker compose up --build -d`, then run the course script with `--replace`.
2. Run `pytest -q` in `backend` (inside the container is fine). Existing tests must still pass. Add a small test if it is easy.
3. Sign in as an Employee (`alex.mwangi@example.com`) through the API or the browser and confirm: the course appears in the catalogue with a thumbnail, every lesson opens, both videos return `200` with `video/mp4`, the PDFs download, and the quiz can be started and passed with the correct answers.
4. Search every learner-facing string for em dashes and fix any you find.
5. Tell me at the end what you built, what you changed in existing files, and anything you were unsure about. Ask me before doing anything that deletes data or changes the database schema.
