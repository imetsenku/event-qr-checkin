# AGENTS.md — Event Registration + QR Check-in

Context for Cursor (and humans) working on this student project. Keep changes small, working, and easy to demo.

## Product

Campus event flow:

1. Attendee submits Full Name, Email, Organization, Contact Number.
2. App stores a row, generates a unique QR (ticket UUID), emails it via Gmail SMTP.
3. Staff log in, then scan the QR on `/checkin` (or paste the ticket ID) to mark **Checked In**.
4. `/admin` and `/checkin` require the same staff login (`ADMIN_EMAIL` / `ADMIN_PASSWORD`).

Owner: Encio (student). Prefer coding in the existing Flask files, not a rewrite.

## Stack (do not switch unless asked)

- Python 3.12, Flask, SQLite (`event.db`), `qrcode[pil]`, `python-dotenv`
- Gmail SMTP (`smtp.gmail.com:587`) using an App Password in `.env`
- Frontend: Jinja templates + `static/style.css` + `static/checkin.js` (`html5-qrcode` CDN)
- Run: `python app.py` → http://127.0.0.1:5000 (also LAN IP printed in the terminal)
- Production: Render + gunicorn (`Procfile`, `render.yaml`). Do not deploy this SQLite app to Vercel.

## Layout

| Path | Role |
| --- | --- |
| `app.py` | Routes, SQLite, QR files, SMTP |
| `templates/` | `register.html`, `success.html`, `checkin.html`, `login.html`, `admin.html` |
| `static/` | CSS and check-in scanner JS |
| `.env` | Secrets — never commit or print |
| `.env.example` | Placeholder keys only |
| `qr_codes/<uuid>.png` | Generated tickets (gitignored) |
| `README.md` | User / demo instructions |

## Data

Table `attendees`: `id` (UUID PK), `full_name`, `email` (unique, stored lowercase), `organization`, `contact_number`, `status` (`registered` \| `checked_in`), `created_at`, `checked_in_at`.

QR payload is the ticket **UUID**, not the email. Duplicate email → flash error, no new row.

## Routes

- `GET/POST /` — register; on success generate QR, send email, redirect to `/success/<id>`
- `GET /success/<ticket_id>` — QR preview; do **not** resend email on refresh
- `GET /qr/<ticket_id>` — PNG
- `GET /checkin` — camera + manual ticket ID (staff login required)
- `POST /api/checkin` JSON `{ "ticket_id": "..." }` → `checked_in` / `already_checked_in` / `invalid` (401 if not logged in)
- `GET /admin/login`, `POST /admin/login` — staff session
- `POST /admin/logout` — clear session
- `GET /admin` — attendee list (login required)
- Admin email is reserved: deleted from `attendees` on startup and rejected on register

Email missing or SMTP fail: still save registration and QR; show a warning on success.

## Conventions

- Keep it one Flask app + SQLite. Staff login is a single env-based account, not a user table.
- Load env with `load_dotenv(BASE_DIR / ".env", override=True)`.
- Validate on server; HTML `required` + light JS on the form.
- Match existing template/CSS style (cards, teal buttons, flash `ok` / `warn` / `error`).
- After UI changes, verify register → admin → check-in, not only the one page you edited.
- Do not commit `.env`, `event.db`, `qr_codes/`, `__pycache__/`, venvs.

## Adding features (where to touch)

| Idea | Likely files |
| --- | --- |
| Extra form fields | `attendees` schema + `register.html` + INSERT + `admin.html` (migrate or recreate `event.db` if schema changes) |
| Event name / copy | `.env` `EVENT_NAME`, templates |
| Email body / subject | `send_ticket_email` in `app.py` |
| Admin search, export CSV, stats | `admin` route + `admin.html` |
| Extra staff accounts | still env for now; do not invent a users table unless asked |
| Prevent double register by phone | extra UNIQUE or lookup in `register()` |
| Multiple events | new `events` table; do not overload `attendees` without a plan |
| Hosting | Render web service + env vars; never put App Password in the repo |

When adding a column, update `CREATE TABLE` **and** existing DBs (simple approach: document “delete `event.db` and restart” for a class demo, or add `ALTER TABLE` in `init_db`).

## Out of scope unless requested

Google Forms, Typeform, Apps Script, SendGrid, FastAPI rewrite, public internet deploy, native mobile apps.
