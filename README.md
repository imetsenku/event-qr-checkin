# Event Registration + QR Check-in

A simple event app: attendees register online, receive a QR ticket by email, and staff scan that QR at the door to mark them **Checked In**.

## Pages

| Who | What | Address |
| --- | --- | --- |
| Attendee | Registration form | http://127.0.0.1:5000/ |
| Attendee | Ticket + QR after signup | shown automatically after Register |
| Staff | Login, then attendee list | http://127.0.0.1:5000/admin |
| Staff | Check-in scanner (login required) | http://127.0.0.1:5000/checkin |

On another phone or laptop on the same Wi-Fi, replace `127.0.0.1` with the computer’s local IP (printed in the terminal, for example `http://192.168.1.18:5000`).

---

## First-time setup (once)

1. Install Python 3.12 if needed.
2. Open a terminal in this project folder and install packages:

```
python -m pip install -r requirements.txt
```

3. Copy `.env.example` to `.env` and fill in:

- `EVENT_NAME` — name shown on the form and in emails
- `MAIL_USERNAME` — Gmail address that sends tickets
- `MAIL_PASSWORD` — a [Gmail App Password](https://myaccount.google.com/apppasswords) (2-Step Verification must be on; do **not** use your normal Gmail password)
- `MAIL_FROM` — usually the same as `MAIL_USERNAME`
- `ADMIN_EMAIL` / `ADMIN_PASSWORD` — staff login for `/admin` (not an attendee account)
- `SENDGRID_API_KEY` — required on Render so tickets can email any attendee (verify your Gmail as sender once). Optional locally.

4. Start the app:

```
python app.py
```

Leave this terminal open. Open http://127.0.0.1:5000 in a browser.

If email is not configured, people can still register and get a QR on screen. The success page will say the email was skipped.

---

## For attendees (registration)

1. Open the registration page.
2. Fill in **Full Name**, **Email Address**, **Organization**, and **Contact Number**.
3. Click **Register**.
4. You should see **You're registered** and a QR code. Save a screenshot of that QR.
5. Check the email inbox (and Spam / Promotions) for **Your [event] ticket**. That message includes the same QR.

Each email can only register once. If you try again with the same address, the form will say that email is already registered.

---

## For staff (event-day check-in)

1. Sign in at `/admin`, then open **Check-in** (or `/checkin`). Allow the camera.
2. Point the camera at the attendee’s QR (on the success page, a screenshot, or the email).
3. The page should show **Checked In — [name]**.
4. If the camera is blocked, paste the **Ticket ID** from the ticket page and click **Mark checked in**.
5. Open `/admin` to confirm the person’s status is **Checked In**.

Scanning the same ticket again shows **Already checked in** (they are not marked twice). An unknown QR shows an error.

---

## How to simulate the full flow (demo)

Use two browser tabs on the same computer. You do not need a real event.

### 1. Start the server

```
python app.py
```

Confirm the terminal says it is running on http://127.0.0.1:5000.

### 2. Register as an attendee

1. Tab A: open http://127.0.0.1:5000/
2. Enter a real email you can open (so you can prove the message arrived).
3. Click **Register**.
4. You should see the QR and a green **Confirmation email sent.** banner.
5. Open that inbox and confirm the ticket email with a visible QR.

### 3. Confirm the database

1. Tab B: open http://127.0.0.1:5000/admin — you should see the staff login page.
2. Sign in with `ADMIN_EMAIL` and `ADMIN_PASSWORD` from `.env`.
3. Your test person should appear with status **Registered**. The admin email is not an attendee.
4. Optional: in the project folder, open `qr_codes/` and confirm a `.png` file named with that ticket ID.

### 4. Check in

1. Tab A: keep the QR visible (success page or the email).
2. Tab B: after staff login, open http://127.0.0.1:5000/checkin
3. Allow the camera and scan the QR, **or** copy the Ticket ID from the success page, paste it, and click **Mark checked in**.
4. You should see **Checked In — [your test name]**.
5. Refresh `/admin`. Status should be **Checked In**.

### 5. Extra checks (optional)

- Register the same email again → you should get an error.
- Scan the same QR again → **Already checked in**.
- Paste a fake ticket ID → **Unknown ticket**.

---

## Troubleshooting

| Problem | What to try |
| --- | --- |
| `python` is not recognized | Use `py app.py` or the full path to `python.exe` |
| Email not sent | Check `.env`, App Password, 2-Step Verification; restart `python app.py` after editing `.env` |
| Render email fails | Render blocks Gmail SMTP. Set `SENDGRID_API_KEY` (verify your Gmail as a SendGrid Single Sender once). Local `python app.py` still uses Gmail SMTP. |
| Email sent but not in Inbox | Check Spam and Promotions |
| Camera does not start | Use HTTPS is not required on localhost; allow camera in the browser, or paste the Ticket ID |
| Phone cannot open 127.0.0.1 | Use the computer’s LAN address from the Flask terminal (same Wi-Fi); Windows Firewall may need to allow Python |
| Port 5000 already in use | Close the other `python app.py` window and start again |

Do not commit `.env`, `event.db`, or `qr_codes/` (they are in `.gitignore`).

---

## Deploy on Render

This app is meant for [Render](https://render.com) (a Python process), not Vercel. Vercel cannot keep the SQLite database or QR files.

**Free-tier note:** the site may sleep when idle (first load can take ~30–60 seconds). SQLite lives on the instance disk, so data can reset after sleep or a new deploy. Fine for a class demo.

1. Push this repo to GitHub (private is fine).
2. On Render: **New → Web Service** → connect the repo.
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn app:app --bind 0.0.0.0:$PORT`
5. Add environment variables (same keys as `.env`, never commit the real values):

| Key | Notes |
| --- | --- |
| `SECRET_KEY` | New random string (not `change-me`) |
| `EVENT_NAME` | e.g. Campus Event |
| `MAIL_USERNAME` | Gmail address |
| `MAIL_PASSWORD` | Gmail App Password |
| `MAIL_FROM` | Usually the same Gmail |
| `MAIL_SMTP_HOST` | `smtp.gmail.com` |
| `MAIL_SMTP_PORT` | `587` |
| `ADMIN_EMAIL` | Staff login email |
| `ADMIN_PASSWORD` | Staff login password |

6. Deploy, then open `https://<your-service>.onrender.com/` and run the same demo as locally (`/`, `/admin`, `/checkin`).
