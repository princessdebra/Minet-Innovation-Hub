# Innovation Academy: first 12 courses

| Priority | Course | School | Level | Duration | Status |
|---|---|---|---|---|---|
| 1 | What Is Innovation? | Fundamentals | Explorer | 15 min | Not built |
| 2 | The Innovation Mindset | Fundamentals | Explorer | 20 min | Not built |
| 3 | Introduction to Design Thinking | Human-Centred Design | Explorer | 25 min | Not built |
| 4 | Problem Definition & Root Cause Analysis | Human-Centred Design | Associate | 30 min | Built: `p04_problem_definition.py` |
| 5 | Introduction to Digital Innovation | Digital | Explorer | 20 min | Built: `p05_digital_innovation.py` |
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

## Courses with a narrated video (Course 5 onwards)

Course 4 uses short silent videos made from scene files. From Course 5 a video lesson is narrated, and the
platform builds it:

1. In the course file, write the script as a list of short paragraphs and one slide for each (`heading` and 3 to 5
   `points`). Add them with `narration_block(lesson, paragraphs, slides)` from `course_builder.py`.
   About 500 words is a little over 3 minutes. Keep the on-screen text of a video lesson to this script and its slides.
2. Call `queue_videos(db, course, owner)` after building (Course 5 does this in `build_and_queue`).
   The worker then records the narration with the voice (Kokoro) and builds the video, captions and chapters.
3. The API, the worker and the voice must all be running. If one is down the jobs wait and retry.
4. Slides you write are marked as written by an administrator, so the AI never redrafts them. Editing the
   script or slides later in Course Studio rebuilds the video automatically.
5. Diagrams go in the readings as picture blocks (`image_block`) with alt text. Wide diagrams are too small to read
   beside the bullets in a video slide, so keep them out of the video lesson.

## A finished video made outside the platform

Course 5 also shows another way, used when a video needs more polish than the automatic one. The script and
the build-up of each slide are in `p05_video_script.py`, the drawings and the video maker are in `make_p05_video.py`.

1. Start the narration voice (see `voice/README.md`), then run `python -m courses.make_p05_video`. Use
   `--preview` to look at the slides first, and `--samples` for short voice samples. `P05_VOICE` and `KOKORO_URL` choose
   the voice. Any voice server that answers `POST {KOKORO_URL}/audio/speech` with a WAV file works.
2. It writes `lesson-1-explainer.mp4`, `.vtt` (captions) and `.chapters.json` into `courses/media/p05/`.
3. Run the course file again with `--replace`. When the MP4 is in that folder, the builder attaches it with its captions
   and chapters and a collapsed transcript, and queues no video job. The platform never rebuilds a video marked `custom`.
4. Uploading the MP4 in Course Studio also works, but an upload has no captions or chapters, and it sits above any other
   video in the lesson.

## Rules every course follows

- Reading content uses only these tags: `p, br, strong, em, ul, ol, li, blockquote, h3, h4, table, thead, tbody, tr, th, td, caption`.
- The quiz is on the final lesson (`lesson_type="assessment"`, `completion_rule="assessment"`). Option ids are `a`, `b`, `c`, `d`. True or false uses `true` and `false`.
- Mark every Minet example as illustrative. Do not invent real processes, figures, clients or incidents.
- Plain British English, short sentences, no em dashes or en dashes, a calm tone.
- Each course needs: audience and level, objectives, description and time, lessons, examples, a quiz, a template or exercise where useful, pass criteria, a named owner, a review date and a recommended next course. The last three go in a "Course information" block on the final lesson.
- Course 4 review date: 30 November 2027. Course 5 review date: 4 December 2027.
- Check figures and claims against the original source before they go in. Course 5 dropped two claims from its research pack
  that the sources did not support (a "70% fail" figure for product-only innovation, and 70-20-10 as a McKinsey rule).
