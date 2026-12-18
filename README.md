# Minet Innovation Hub

An innovation hub with an AI-assisted learning platform. Administrators generate a course from their
documents, review and edit what the AI wrote slide by slide, and Minet turns it into narrated lessons.
Colleagues learn from the finished videos, take quizzes and earn certificates.

React + FastAPI + PostgreSQL. Content in the hub itself (challenges, ideas, library, impact numbers) is illustrative sample data. The learning
leaderboard counts real Academy course completions.

> **Sign-in is built in.** People sign in with an email and password and get one of four roles (Employee, Innovation
> admin, IT admin, Super admin). Permissions are enforced on the server. The seeded accounts use demo passwords, so
> replace every one of them before the site is reachable by anyone you do not trust (see *Roles and sign-in* and *Hosting*).

## How the pieces fit

```
Browser ──► Minet API (FastAPI, port 8000) ──► PostgreSQL (databases: innovation_hub, openmaic)
              │  also serves the built website
              │
   Worker ────┴──► OpenMAIC (port 3000, private)  ──► PostgreSQL     writes the course (same server)
   (same code)  ├─► Voice (Kokoro, port 8880, private)               records the narration
                └─► FFmpeg                                           builds the lesson videos
              files: backend/var/storage (uploads, pictures, audio, videos)
```

The **API** answers the browser. The **worker** does the slow jobs in the background: generating courses,
recording narration, building videos, sending reminders. **Both must be running**: without the worker nothing is
generated or recorded, and videos are never updated.

| Part | Where | Required |
|---|---|---|
| Minet API and worker | `backend/` | yes |
| Website | `frontend/` | yes |
| PostgreSQL 14+ (16 recommended) | install separately; one server holds Minet's database and OpenMAIC's | yes |
| FFmpeg and FFprobe | install separately, on the PATH | for lesson videos |
| Narration voice (Kokoro) | `backend/voice/` | for narration |
| OpenMAIC | a separate project, not in this repository; it uses the same PostgreSQL server | for AI course generation |

Minet only talks to OpenMAIC over HTTP (`OPENMAIC_BASE_URL`) and to the voice over HTTP (`KOKORO_URL`). Keep both on
127.0.0.1. Courses can also be built without them: lessons can be written by hand, and an OpenMAIC export archive can be imported.

## Requirements

- Python 3.11 or newer, Node 20 or newer
- PostgreSQL running, with a login role that owns a database for Minet (`CREATE ROLE minet LOGIN PASSWORD '...'; CREATE DATABASE innovation_hub OWNER minet;`)
- FFmpeg (`ffmpeg` and `ffprobe` on the PATH, or set `FFMPEG_PATH` and `FFPROBE_PATH`)

## First run (development, Windows)

1. **Backend**
   ```
   cd backend
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   copy .env.example .env            (then put your database password in .env)
   python init_db.py                 (creates the database, tables and sample data)
   uvicorn app.main:app --reload --port 8000
   ```
2. **Worker** (second terminal, same folder, same environment): `python -m app.jobs.worker`
3. **Website** (third terminal): `cd frontend`, `npm install`, `npm run dev`
4. Open http://localhost:5173

`backend\start-backend.bat` and `frontend\start-frontend.bat` do steps 1 and 3.

## Running with Docker (what we use locally)

```
cd backend; copy .env.docker.example .env.docker      (then set DB_PASSWORD, OPENMAIC_DB_PASSWORD, ADMIN_PASSWORD and DEMO_USER_PASSWORD)
docker compose --env-file .env.docker up --build -d
```

Open http://localhost:8080. The backend image includes FFmpeg for the narrated videos.

**The narration voice runs inside Docker.** The `voice` service (Kokoro) starts with the rest. It needs the two model files
in the `backend/voice/` folder (`kokoro-v1.0.onnx` and `voices-v1.0.bin`, see `backend/voice/README.md`, step 2). Nothing else to set: the backend
and worker reach it as `http://voice:8880/v1`. Check it with `docker compose logs voice`.

**OpenMAIC: bundled or outside.** It is a separate project, so it is off by default. To run it in Docker too, put its folder
(with Minet's `.env.local` and `openmaic.yml`, see `backend/deploy/OPENMAIC.md`) next to this one (or set `OPENMAIC_DIR`), set
`OPENMAIC_URL_DOCKER=http://openmaic:3000` in `.env`, and start with `docker compose --profile openmaic up --build -d`.
It then uses the same PostgreSQL server (database `openmaic`, created on the first start of an empty `db_data` volume;
on an existing volume create it by hand: `CREATE ROLE openmaic LOGIN PASSWORD '...'; CREATE DATABASE openmaic OWNER openmaic;`).
To keep it outside Docker instead, leave it running on your computer or another server and keep its address in `.env`
(`OPENMAIC_BASE_URL=http://127.0.0.1:3000`); the backend and worker change `127.0.0.1` and `localhost` to
`host.docker.internal` (`RUNNING_IN_DOCKER` is set in `docker-compose.yml`). On Docker Desktop this reaches services
listening on 127.0.0.1. On Linux the service must listen on an address the Docker bridge can reach, because one bound
only to 127.0.0.1 cannot be reached from a container. After pulling new code run
`docker compose --env-file .env.docker up --build -d` again; the backend applies pending migrations on start. To run the tests, create the
test database once and then run pytest in the container:

```
docker compose exec backend sh -c "DB_NAME=innovation_hub_test python init_db.py"
docker compose exec backend python -m pytest -q
```

## Roles and sign-in

People sign in with an email and password. A Super admin creates accounts and shares a temporary password that must be
changed at first sign-in. There are four roles, enforced on the server (`backend/app/security.py`); the website only
hides what a role cannot use.

| Role | Can do | Cannot do |
|---|---|---|
| **Employee** | Submit ideas, take courses and assessments, earn certificates, join the community | Anything administrative |
| **Innovation admin** | Create, edit and publish Academy content; propose challenges; promote people to the next level; see all ideas, learning analytics and engagement | Manage users or roles, approve their own challenges, see the security log, approve paid AI generation |
| **IT admin** | See sign-ins, failed attempts, lockouts and password changes; export the security log; unlock accounts, issue temporary passwords and sign employees out | See ideas or course content, change roles, act on Super admin or IT admin accounts |
| **Super admin** | Everything: users and roles, approving challenges, approving paid AI generation, all content and logs | Remove or demote the last Super admin, or change their own role |

Demo accounts (seeded on a new database; change the passwords with `ADMIN_PASSWORD` and `DEMO_USER_PASSWORD` in `.env`):

| Role | Email |
|---|---|
| Super admin | `admin@example.com` (must set a new password at first sign-in) |
| Innovation admin | `peter.mutua@example.com`, `amina.hassan@example.com` |
| IT admin | `it.admin@example.com` |
| Employee | `alex.mwangi@example.com` and the other seeded colleagues |

**Challenges.** An Innovation admin proposes a challenge on Explore challenges. It stays hidden, except to its author and
Super admins, until a Super admin approves it (or rejects it with a reason, after which the author can fix and resend it).
A Super admin's own challenges go live straight away.

**Levels.** Everyone starts at Explorer, then Associate, Practitioner and Champion. An Innovation admin promotes one level at
a time, with a reason; moving down or skipping needs a Super admin. Every change is kept in a history and the person is
notified of a promotion. Course completions are shown as evidence, but nobody is promoted automatically.

**Sign-in safety.**
- Every failed sign-in gets the same answer, so it never reveals whether an email exists or is locked. Five wrong passwords
  lock an account for 15 minutes; 20 failures from one address in 15 minutes block that address for a while.
- Passwords need 10 or more characters with a letter and a number, not on a list of common passwords, and not containing the
  person's email name. They are stored with PBKDF2 (600,000 rounds).
- Sessions are an HttpOnly cookie held in the database. They last 12 hours, but 2 hours for Super admin and IT admin
  (`PRIVILEGED_SESSION_HOURS`). Changing a role, resetting a password or deactivating an account signs the person out.
- A change of data from another website is refused (the request's origin must be ours), and responses carry
  `nosniff`, `frame deny` and `no-store` headers. Set `COOKIE_SECURE=true` once the site is served over HTTPS.
- Every sign-in, failure, lockout, password change, role change, level change and approval is written to the activity log,
  which never records passwords. A test fails if a new route is left open to signed-out visitors.

## Idea review pipeline

Submitted ideas go through a review path that Innovation admins and above work from Admin > Ideas. The stages are defined
in `IDEA_PIPELINE` (`backend/app/constants.py`): **Submitted, Validate, Incubate, Build, Pilot, Launch, Scale**.

- **Move forward.** A reviewer moves an idea one stage at a time, with an optional note. The owner gets an in-app
  notification. After the last stage the reviewer marks the idea Completed.
- **Send back to owner.** If an idea does not pass a stage, the reviewer sends it back with a note of at least 10
  characters. It stays at that stage with the status *Needs clarification*; the owner gets an in-app notification and an
  email, sees the feedback on the idea and in Submit idea, edits it and resubmits. It then returns to the same stage as *In review*.
- **Archive.** An owner can archive a returned idea, or a reviewer can. Ideas left unanswered for `IDEA_RETURN_ARCHIVE_DAYS`
  days (default 30, 0 turns it off) are archived automatically by the engagement job. A reviewer can restore an archived
  idea, which sends it back to the owner again.
- **History.** Every step is kept in `idea_stage_events` and shown as an activity timeline.
- Reviewing needs the `idea:review` permission; employees get a 403. Migration: `c3d4e5f6a7b8_idea_pipeline`.

## Pasted text and links as course material

On a course's *Material & AI* tab, administrators can paste text and links instead of uploading a file. The API reads
up to 15 of the linked public pages (web pages, PDFs and text files) and saves them, with the pasted text, as one
source document. It refuses private and local network addresses, including through redirects
(`backend/app/integrations/web_material.py`). Pages that need a sign-in or only work with scripts cannot be read. Some
sites, Wikipedia among them, answer only if `WEB_READER_CONTACT` is set in `backend/.env`. OpenMAIC reads about 150,000
characters of source material (see `backend/deploy/OPENMAIC.md`), so very long pages are shortened to fit.

## Quiz answer order

AI-written questions have their answer options mixed when they are imported, and letters in the explanations are
rewritten to match. Set `SHUFFLE_QUIZ_OPTIONS=false` in `backend/.env` to keep the AI's own order.

## Slides in AI courses

The video of an AI course has one slide per topic, with the topic's table (if any) on a screen of its own. A topic
whose narration is longer than `SLIDE_PASSAGE_CHARS` (default 3500) gets more slides; `0` gives one slide per narration
paragraph.

## Animated lesson videos

In narrated lesson videos, headings, bullets and table rows arrive as the narrator reaches them, screens fade into one
another and a bar along the bottom shows progress (`backend/app/media/animate.py`). Videos made earlier change only when
they are rebuilt. Set `VIDEO_ANIMATION=false` in `backend/.env` for still slides.

## Slide diagrams

The model that writes AI-course slides may add a diagram: nested circles, a flowchart, two side-by-side panels or a
bar chart, drawn in code (`backend/app/media/visuals.py`) on a screen of its own. A chart is dropped if one of its
figures is not in the narration or lesson text. The slide editor shows an outline and can remove a diagram.

## Prompts for AI courses

The generator (OpenMAIC) writes the first narration. Before review, the review model rewrites it by
`backend/app/media/prompts/narration.md`: no named presenter, no talk about the course or about a layout, and fitted to
the course's planned minutes. A rewrite that adds anything is rejected and the original kept
(`AI_NARRATION_EDIT=false` turns this off). Slides are written by `backend/app/media/prompts/slides.md`. Restart the
worker after editing either file.

## Optional services

**Narration voice.** Follow `backend/voice/README.md` (a few commands and a 350 MB model download). Then
`KOKORO_URL=http://127.0.0.1:8880/v1` in `.env` (already the default). `KOKORO_VOICE` sets the default narrator;
administrators can pick another voice per course on the course's *Details* tab.

**AI course generation (OpenMAIC).** A separate project, installed next to this one with its own PostgreSQL. The full
steps, configuration templates and the exact version are in [`backend/deploy/OPENMAIC.md`](backend/deploy/OPENMAIC.md). Then set
`OPENMAIC_BASE_URL=http://127.0.0.1:3000` in `.env`. Course generation shows as unavailable in the studio until this is set.

## Configuration

All settings live in `backend/.env` (copy `backend/.env.example`, which documents every one). Never commit `.env`
and never share it: it holds passwords and API keys. The main groups:

| Group | Settings |
|---|---|
| Database | `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` |
| Site address | `APP_BASE_URL` (used in emails and allowed to call the API), `CORS_ORIGINS`, `SERVE_FRONTEND` |
| Files | `STORAGE_ROOT`, `MAX_UPLOAD_BYTES` |
| AI generation | `OPENMAIC_*`, `XENOVA_ENABLED`, `GEMINI_ENABLED` |
| Videos and voice | `FFMPEG_PATH`, `FFPROBE_PATH`, `KOKORO_URL`, `KOKORO_VOICE`, `AUTO_ASSEMBLE_VIDEOS`, `AUTO_REBUILD_VIDEOS`, `AI_OUTPUT_REVIEW` |
| Review model and pictures | `REVIEW_AI_*`, `GEMINI_IMAGE_*` (paid image generation is off until enabled) |
| Idea review | `IDEA_RETURN_ARCHIVE_DAYS` (days before an unanswered returned idea is archived; 0 = never) |
| Email | `EMAIL_PROVIDER`, `SMTP_*`, `EMAIL_FROM`, `EMAIL_REDIRECT_TO` |

## Database and migrations

- **A new database:** `python init_db.py` creates it, adds the sample data and marks it as up to date.
  `python init_db.py --reset` wipes it and starts again.
- **An existing database after an update:** `alembic upgrade head` (in `backend`), or just run `python init_db.py`, which now applies
  pending migrations first. The role change (old Course author and Learning admin become Innovation admin; the old Innovation
  admin becomes Super admin) happens once, in migration `f0a2roles0002`.

## Hosting

1. Install the requirements above and start PostgreSQL (one server for Minet and OpenMAIC).
2. `backend`: create the environment, `pip install -r requirements.txt`, create `.env`, run `python init_db.py` once.
3. Build the website: `cd frontend`, `npm ci`, `npm run build`. This creates `frontend/dist`.
4. Set up the voice (`backend/voice/README.md`) and OpenMAIC (`backend/deploy/OPENMAIC.md`) if you use them.
5. Start everything: `powershell -ExecutionPolicy Bypass -File backend\deploy\start-stack.ps1 -OpenMaicDir <folder> -PostgresHome <folder>`.
   It starts PostgreSQL, voice, OpenMAIC, the API and the worker, skipping anything already running
   (details at the top of the script). The API runs without `--reload` and also serves the built website, so no separate
   web server is needed for the pages.
6. Put an HTTPS reverse proxy (IIS, nginx, Apache) in front of port 8000 and set `APP_BASE_URL` to the public address.
7. Make step 5 run when the machine starts (a Task Scheduler task, described at the top of the script), so the API and the
   worker are always up.

Before real use:

- **Sign-in.** Built in (see Roles and sign-in). Replace every demo password, use HTTPS and set `COOKIE_SECURE=true`.
- **Secrets.** Create new keys for the server; do not reuse development ones. Never share a filled-in `.env`.
- **Backups.** `python backup.py` (in `backend`) saves the database and every uploaded or generated file into one folder.
  Run it on a schedule and copy the folder off the machine. The git repository contains neither.
- **Sample data.** `init_db.py` adds illustrative challenges, ideas and the demo accounts; remove or replace them for real use.

### Moving from the old MySQL/MariaDB database

Earlier versions kept Minet's data in MySQL/MariaDB. To copy it into PostgreSQL (the old database is only read):
`python tools/mysql_to_postgres.py --yes` in `backend`, with `.env` pointing at the empty PostgreSQL database
(`init_db.py` creates the tables; the script also does). Row counts and every foreign key can then be compared.
The loader needs `pymysql` and, because courses and their files refer to each other, a PostgreSQL administrator
URL in `MINET_PG_ADMIN_URL` so it can load with the checks deferred. Files in `backend/var/storage` are not affected.

### Backups and restores in Docker

Uploads, pictures, audio and videos live in the `storage` volume and the data in `db_data`, not in the images.
Back both up with one command; the folder lands in the `backups` volume:
`docker compose exec backend python backup.py --out /data/backups`
(copy it out with `docker compose cp backend:/data/backups ./backups`). To restore, copy a backup folder into the
container (`docker compose cp ./minet-<date> backend:/data/backups/`), stop the worker (`docker compose stop worker`) and run
`docker compose exec backend python restore.py /data/backups/minet-<date> --yes`. It refuses if the database already holds
courses unless you add `--replace-existing`. Then `docker compose start worker`.

### Moving existing courses to the server

The courses, videos and uploads live in the database and in `backend/var/storage`, not in git.

1. On the old machine: `python backup.py` and copy the whole `minet-<date>` folder it creates.
2. On the new machine, after the setup above but with the API and worker stopped:
   `python restore.py <that folder> --yes` (this replaces the data there, then updates the database to the latest version).
3. Start the API and the worker.

Or skip this and regenerate the courses on the server.

## Lesson videos

Each narrated lesson is built from its slides and narration with FFmpeg: one slide per narration passage, timed to
the audio, with captions and chapters. Slides use the Inter font bundled in `backend/app/media/fonts/`, so a video
looks the same on any operating system. Videos update themselves when the lesson's text, slides, pictures or
narration change, and failed updates are retried in the background.

## Tests

```
cd backend
pytest -q
```

The tests use their own database (`innovation_hub_test`, created with `DB_NAME=innovation_hub_test python init_db.py`),
never call paid services and never reach a real voice or AI server.

## Sharing the project safely

`.env` files hold passwords and API keys, and the project folder can also hold a Windows `.venv`, `node_modules` and
caches that make it very large. To send the project to someone, build a clean zip instead of zipping the folder:

```
powershell -File backend/deploy/make-share-zip.ps1      (Windows)
sh backend/deploy/make-share-zip.sh                      (Mac, Linux, Git Bash)
```

Both leave out every `.env` file (the `.env.example` files stay in), `.venv`, `node_modules`, `__pycache__`, `var/`,
`dist/` and `.git`. If a zip that included a real `.env` has already been shared, treat the keys in it as exposed
and replace them (fal, Gemini image, SMTP, the AI endpoints and the OpenMAIC cookie).

## Folders

| Folder | What is in it |
|---|---|
| `backend/app` | API, importer, video and narration code, background worker |
| `backend/migrations` | database migrations (Alembic) |
| `backend/backup.py`, `backend/restore.py` | back up and restore the database and files |
| `backend/tests` | automated tests |
| `frontend/src` | the website |
| `backend/voice/` | the narration voice server |
| `backend/deploy/` | start-up script and OpenMAIC setup (guide and configuration templates) |
| `backend/docker-compose.yml` | Docker setup (run `docker compose` from `backend/`; settings in `backend/.env.docker`) |
| `backend/reference`, `backend/Instructions` | design references and course-writing notes |
