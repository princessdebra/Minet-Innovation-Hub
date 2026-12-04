# Innovation Academy: first 12 courses

| Priority | Course | School | Level | Duration | Status |
|---|---|---|---|---|---|
| 1 | What Is Innovation? | Fundamentals | Explorer | 15 min | Not built |
| 2 | The Innovation Mindset | Fundamentals | Explorer | 20 min | Not built |
| 3 | Introduction to Design Thinking | Human-Centred Design | Explorer | 25 min | Not built |
| 4 | Problem Definition & Root Cause Analysis | Human-Centred Design | Associate | 30 min | Built: `p04_problem_definition.py` |
| 5 | Introduction to Digital Innovation | Digital | Explorer | 20 min | Not built |
| 6 | Artificial Intelligence & Generative AI | Digital | Explorer | 25 min | Not built |
| 7 | Introduction to InsurTech | Insurance | Explorer | 25 min | Not built |
| 8 | Understanding the Insurance Value Chain | Insurance | Explorer | 20 min | Not built |
| 9 | Embedded Insurance Fundamentals | Insurance | Associate | 30 min | Not built |
| 10 | Value Proposition Design | Product Development | Associate | 30 min | Not built |
| 11 | Lean Startup & Experimentation | Product Development | Practitioner | 35 min | Not built |
| 12 | Spot Opportunities: The Innovation Champion's Role | Championing | Champion | 25 min | Not built |

Levels are Explorer, Associate, Practitioner and Champion. The School goes in the course Category.

## Running a course

```
docker compose exec backend python -m courses.p04_problem_definition            add it (does nothing if it exists)
docker compose exec backend python -m courses.p04_problem_definition --replace  delete it and add it again
docker compose exec backend python -m courses.p04_problem_definition --draft    add it unpublished
```

## How to add the next course

1. Copy `courses/p04_problem_definition.py` to `courses/pNN_short_name.py` (for example `p05_digital_innovation.py`).
2. Change `TITLE`, `MEDIA` (use `courses/media/pNN/`), the course fields, and the modules, lessons and blocks.
   Helpers come from `course_builder.py`: `lesson`, `block`, `media_block`, `add_quiz`, `add_question`, `options`, `TRUE_FALSE`, `finish`, `run_cli`.
3. Copy `courses/make_p04_media.py` to `courses/make_pNN_media.py`. Edit the `SCENES`, the PDFs and the thumbnail text.
   Run it with `python -m courses.make_pNN_media`. It needs Pillow and reportlab. The videos also need ffmpeg on the PATH.
   Keep video scenes to 4 lines or fewer, one idea per line. A 9 second scene fits 3 lines, and 4 lines need about 10 seconds.
4. Put third-party source files in `backend/course_sources/<course>/`. That folder is ignored by git and Docker. Teach the ideas in your own words and name the sources in a final block.
5. Rebuild and run: `docker compose up --build -d`, then run the course with `--replace`.
6. Update the Status column above.

## Rules every course follows

- Reading content uses only these tags: `p, br, strong, em, ul, ol, li, blockquote, h3, h4, table, thead, tbody, tr, th, td, caption`.
- The quiz is on the final lesson (`lesson_type="assessment"`, `completion_rule="assessment"`). Option ids are `a`, `b`, `c`, `d`. True or false uses `true` and `false`.
- Mark every Minet example as illustrative. Do not invent real processes, figures, clients or incidents.
- Plain British English, short sentences, no em dashes or en dashes, a calm tone.
- Each course needs: audience and level, objectives, description and time, lessons, examples, a quiz, a template or exercise where useful, pass criteria, a named owner, a review date and a recommended next course. The last three go in a "Course information" block on the final lesson.
- Course 4 review date: 30 November 2027.
