# FiLMS: Filamer Christian University AI-Featured Learning Management System

A web-based supplementary LMS. Faculty upload modules (PDF, DOCX, PPTX). The AI drafts a summary and review
questions. Faculty check and approve them. Students read the approved summary and practice with three games
(quiz, flashcards, matching) that earn points and badges.

Built with Django, PostgreSQL (or SQLite to start), HTML/CSS/JavaScript, and the Claude API.

## What each role can do

| Role | Can do |
|---|---|
| **Admin** | Create, edit, deactivate, and **delete** accounts, one at a time or **many students at once from a class list**. Reset passwords. Create, deactivate, and **delete** courses, assign faculty, enroll students. |
| **Faculty** | Upload modules to their own courses. Generate AI drafts. Compare the draft with the source text, edit, approve, or reject the summary and each question. Hide or delete modules. See class results. |
| **Student** | See only the courses they are enrolled in. Read approved summaries, download modules, play the games, see scores, points, badges, and history. |

**The rule that matters most:** nothing the AI writes is visible to students until a faculty member approves it.

## Student IDs, duplicate protection, and bulk accounts (version 2)

Only the admin can create accounts, and nobody can sign themselves up. That keeps one official account per person.

**Student ID.** Every student account needs a unique ID in this format:

```
2024-CCS1-0001
```
(4-digit year, 3 capital letters and 1 digit, 4-digit number). Lower-case input such as `2024-ccs1-0001` is accepted
and saved in capitals. The database itself refuses a second account with the same ID. To change the allowed pattern,
edit `STUDENT_ID_RE` in `accounts/validators.py`.

**Faculty ID.** Every faculty account also needs a unique ID in this format:

```
FAC-CCS-0001
```
(`FAC`, a 3-letter college code, and a 4-digit number). Lower-case input is accepted and saved in capitals. Only
faculty have a faculty ID, and only students have a student ID. Admin accounts have neither. I chose this format
because none was given, so if FCU already has an employee ID format, change `FACULTY_ID_RE` and
`FACULTY_ID_EXAMPLE` in `accounts/validators.py`. Nothing else depends on it.

**Username.** For students the student ID *is* the username, and for faculty the faculty ID is the username
unless the admin types a different one. Logging in ignores capital letters. Existing teachers keep their old
usernames and show a **No ID** tag until you open **Edit** and add their ID.

**Duplicate warning.** When the admin creates an account, FiLMS compares the name with existing accounts. Names in
any order, with or without a middle name, with accents ignored, and with small typos in long names are flagged, and
so is the same email address. A flagged account is created only after the admin ticks "this is a different person".
It is a warning, not proof: two different students with the same name are allowed, and the same person spelled in a
very different way can slip through. The unique ID is the real protection.

**Bulk create students.** Accounts → *Bulk create students*.
1. Paste a class list, or upload a `.csv` or `.txt` file. One student per line: `student ID, last name, first name`
   (an email can be added as a fourth item). A list copied from Excel or Google Sheets works too.
2. Choose a course if you want the students enrolled right away (optional).
3. Press **Check the list**. Nothing is created yet. You see which lines are ready, which already exist, which look
   like duplicates (tick the ones that are really different people), and which have problems.
4. Press **Create the accounts**. FiLMS shows each student's username and a random temporary password **once**.
   Use **Download as CSV** or **Print**, and give each student their own details privately.
5. Up to 150 students per list. Running the same list again does not create duplicates. Students who already
   exist are only enrolled.

**Temporary passwords.** Accounts created by the admin (and passwords reset by the admin) must be replaced by
the person at their first login. Until then, every page sends them to the change-password screen.

**Demo mode labels.** The yellow "Demo mode" bar is off by default. To show it to faculty and admin while
`AI_MOCK=1`, add `FILMS_SHOW_DEMO_BANNER=1` to `.env`. Regardless of that setting, each draft on the faculty review
screen keeps a small "Demo generator" tag, and students are told when a summary came from the placeholder generator
and not from AI.

## Deleting accounts and courses (version 2.1)

Deactivating hides an account or course but keeps its records. Deleting removes them for good, so the database
and the uploaded files do not keep growing. Both are admin-only.

**Delete accounts.** Accounts page → tick one or more accounts (or use the **Delete** button on a row, or
**Delete account…** when editing) → *Delete selected…*. A review page shows how many enrollments, game results,
and badges will be lost. You must tick "I understand this cannot be undone". Rules:
- You cannot delete your own account.
- A teacher who still teaches a course is skipped, and the page tells you why. Reassign the course (Courses →
  Edit) or delete the course first.
- A deleted student's scores disappear from class results. A deleted teacher's uploaded modules stay in their
  course. Summaries they approved stay approved.

**Delete a course.** Courses page → **Delete** (or **Delete course…** when editing). The review page counts the
modules, summaries, questions, game results, and enrollments that go with it. The uploaded files are removed from
the disk too. The students' and teacher's accounts, and badges already earned, are kept.

**Good habits.** There is no recycle bin. Before a big clean-up, copy `db.sqlite3` and the `media` folder (or run
`pg_dump` for PostgreSQL). Each deletion is also written to the terminal where the server runs, for example
`account 2024-CCS1-0007 (id 12) deleted by admin`.

## Upgrading from an earlier version (keep your data)

1. Unzip the new version into a new folder. Do not overwrite the old one yet.
2. Copy `db.sqlite3` and the `media` folder, and your `.env` file, from the old folder into the new folder.
   (If you use PostgreSQL, just copy `.env`.)
3. In the new folder, with your virtual environment active, run `pip install -r requirements.txt`, then
   `python manage.py migrate`, then `python manage.py runserver`.

Both the new student ID and the delete features arrive through `python manage.py migrate`. Existing students keep working. They have no student ID yet and show a **No ID** tag on the Accounts page. Click
**Edit** to add the ID.

## Quick start (about 10 minutes)

You need Python 3.12 or newer. These commands work in PowerShell, Terminal, or a Linux shell.

```bash
# 1. Go into the project folder, then create a private Python environment
python -m venv .venv
# Windows PowerShell:   .venv\Scripts\Activate.ps1
# Mac / Linux:          source .venv/bin/activate

# 2. Install the packages
pip install -r requirements.txt

# 3. Create your settings file
copy .env.example .env        # Mac/Linux: cp .env.example .env

# 4. Create the database, add demo data, start the site
python manage.py migrate
python manage.py seed_demo --with-ai
python manage.py runserver
```

Open <http://127.0.0.1:8000>. The demo accounts all use the password **FiLMS-demo-2026**:

| Username | Role |
|---|---|
| `admin` | Admin |
| `prof.santos` | Faculty, ID `FAC-CCS-0001` (teaches IT 201 A, Database Systems) |
| `student1` … `student5` | Students (enrolled in IT 201 A), IDs `2024-CCS1-0001` to `2024-CCS1-0005` |

By default `.env` has `AI_MOCK=1`, which uses a simple **offline demo generator, not Claude**. It lets you try
every screen without an API key. Drafts made this way are labelled "Demo generator" on the review page.

### Try the whole flow
1. Log in as `prof.santos`, open **IT 201**, then **Introduction to Databases**, and press **Generate again**.
2. Compare the draft with the source text. Edit something. Press **Approve summary** and **Approve all waiting questions**.
3. Log out, log in as `student1`, open the module, read the summary, and play the three games.
4. Check **My progress** for points and badges. Log back in as `prof.santos` and open **Class results**.

## Use the real Claude AI

1. Create an API key at <https://console.anthropic.com> (it needs credit on the account).
2. Edit `.env`:
   ```
   ANTHROPIC_API_KEY=your-key-here
   AI_MOCK=0
   CLAUDE_MODEL=claude-sonnet-5-5
   ```
3. Restart the server. Generate drafts again.

Notes:
- Each module costs a few API calls. Long modules are split into parts (see `AI_CHUNK_CHARS`, `AI_MAX_CHUNKS`).
- **Privacy:** the text of an uploaded module is sent to Anthropic's servers. Use only modules you are allowed to
  share. This is also mentioned in Section 3.5 of your manuscript (Data Privacy Act of 2012).
- Never put the key in the code, a screenshot, or a message. `.env` is in `.gitignore`.
- If the model name is rejected, check the current name at <https://docs.claude.com> and update `CLAUDE_MODEL`.

## Use PostgreSQL (as in the manuscript)

1. Install PostgreSQL and create an empty database: `CREATE DATABASE films;`
2. In `.env` set `DB_ENGINE=postgres`, and fill in `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`.
3. Run `python manage.py migrate` and `python manage.py seed_demo --with-ai` again.

## Real accounts instead of demo accounts

```bash
python manage.py createsuperuser     # becomes an Admin automatically
```
Log in, create faculty and student accounts under **Accounts**, create courses, and enroll students.
**Deactivate or delete the demo accounts** (their password is public).

## Let evaluators use it from their own devices (same Wi-Fi)

1. Find your laptop's IP address (for example `192.168.1.20`).
2. In `.env` set `DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,192.168.1.20`, `DJANGO_DEBUG=0`, and a long random `DJANGO_SECRET_KEY`.
3. Run:
   ```bash
   python manage.py collectstatic --noinput
   python -m waitress --host=0.0.0.0 --port=8000 config.wsgi:application
   ```
4. Evaluators open `http://192.168.1.20:8000`. Allow Python through your firewall if asked.

## Run the tests

```bash
python manage.py test
```
205 automated tests cover logins and roles, student IDs and duplicate warnings, bulk account creation,
temporary passwords, who can see what, file upload and text extraction, the AI step (with a fake Claude), the
approval workflow, grading, points, badges, and cheating attempts.

## Where things are

| Folder | What it does | Manuscript module |
|---|---|---|
| `accounts/` | Custom user with a role and student ID, login, password change, duplicate-name check, bulk creation | User Management |
| `courses/views_admin.py` | Accounts, courses, enrollment pages | Admin |
| `courses/views_faculty.py`, `views_student.py` | Upload, review, approve, student pages, file download | Module Management |
| `courses/services/extract.py` | Reads text from PDF, DOCX, PPTX | Module Management |
| `courses/services/ai.py` | Prompts, Claude calls, validation, demo generator | AI Summarization and Approval |
| `courses/services/workflow.py` | Saves AI output as *pending* drafts | AI Summarization and Approval |
| `games/` | Quiz, flashcards, matching, grading, badges | Review Questions and Games, Progress Tracking |
| `templates/`, `static/` | Pages, styles, game scripts | User Interface |

Database tables: `accounts_user`, `courses_course`, `courses_enrollment`, `courses_module`, `courses_summary`,
`courses_question`, `games_gameattempt`, `games_badge`, `games_studentbadge`. The user table now also has `student_id` and `must_change_password`.

## Rules the system enforces

- Role checks on every page. Students cannot open faculty or admin pages, and faculty cannot open other faculty's courses (404).
- Students see only published modules of courses they are enrolled in, and only **approved** summaries and questions.
- Uploaded files are checked by extension, real file signature, size (20 MB), and whether they contain readable text.
- The AI never sees anything but the module text. The module text is wrapped as data, and the prompts tell the model to ignore instructions inside it.
- AI output is validated (four different choices, a valid answer, no duplicates) before it is saved. If the AI fails, the previous drafts are kept.
- The quiz page does not contain the answers. The server grades every game, so a student cannot send themselves a better score.
- All forms and game requests are CSRF-protected. Passwords are hashed. Output is HTML-escaped.

## Known limitations (these match Section 1.7 of your manuscript)

- Scanned or image-only files cannot be read (no OCR). The upload is refused with a clear message.
- Very long modules: only the first 6 parts (about 72,000 characters) are used, and faculty are warned.
- The AI request runs while the page waits (up to about a minute).
- Faculty can edit and delete questions, but cannot add a brand-new question from scratch.
- Passwords are reset by the admin. There is no email-based reset.
- Duplicate detection is a name-based warning. It cannot know that two very different spellings are the same person.
- Deleting is permanent and there is no undo.
- Bulk creation is for students only (faculty accounts, which need a faculty ID, are created one at a time), up to 150 per list.
- Practice results are not grades. After a student answers a quiz question, the server tells them the right answer,
  so a determined student could look answers up by repeating requests. Do not use the scores for marking.
- Needs an internet connection for the AI and (optionally) the web fonts. Everything else works offline.

## What was and was not tested

Tested: the 205 automated tests pass on SQLite and on PostgreSQL 16, and an old version-1 database upgrades cleanly; a real Chrome browser walked through login,
the three games, the faculty review screen, the admin pages, bulk student creation with the CSV download, a new
student's first login and forced password change, the duplicate warning, and a phone-sized screen, with no
JavaScript errors;
the site runs with `DJANGO_DEBUG=0` under waitress.

**Not tested: real calls to the Claude API** (no API key was available when this was built). The Claude code is
tested with a fake client. Your first real test should be generating drafts for one module with a real key.
Also not tested: Windows, and real phones.

## Troubleshooting

| Problem | Fix |
|---|---|
| "No Anthropic API key is set" | Add `ANTHROPIC_API_KEY` to `.env`, or set `AI_MOCK=1` for the demo generator. Restart the server. |
| "The model ... was not found" | Update `CLAUDE_MODEL` in `.env` to a current name from docs.claude.com. |
| "No readable text was found" | The file is scanned or image-only. Upload a version with selectable text. |
| Page looks unstyled when `DJANGO_DEBUG=0` | Run `python manage.py collectstatic --noinput`. |
| "Bad Request (400)" from another device | Add the laptop's IP to `DJANGO_ALLOWED_HOSTS`. |
| `psycopg` errors | Run `pip install "psycopg[binary]"`, and check the `DB_*` values in `.env`. |
