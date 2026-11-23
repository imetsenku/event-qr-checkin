import base64
import json
import os
import re
import secrets
import smtplib
import socket
import sqlite3
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from functools import wraps
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

import qrcode
from dotenv import load_dotenv
from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)
DB_PATH = BASE_DIR / "event.db"
QR_DIR = BASE_DIR / "qr_codes"

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-change-me")
EVENT_NAME = os.getenv("EVENT_NAME", "Campus Event")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[\d\s+\-()]{7,20}$")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    QR_DIR.mkdir(exist_ok=True)
    conn = get_db()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS attendees (
            id TEXT PRIMARY KEY,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            organization TEXT NOT NULL,
            contact_number TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'registered',
            created_at TEXT NOT NULL,
            checked_in_at TEXT
        )
        """
    )
    if ADMIN_EMAIL:
        conn.execute(
            "DELETE FROM attendees WHERE lower(email) = ?",
            (ADMIN_EMAIL,),
        )
    conn.commit()
    conn.close()


ALLOWED_NEXT = {"/admin", "/checkin"}


def safe_next(value):
    if value in ALLOWED_NEXT:
        return value
    return url_for("admin")


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("admin"):
            if request.path.startswith("/api/"):
                return jsonify(
                    {
                        "ok": False,
                        "status": "unauthorized",
                        "message": "Staff login required.",
                    }
                ), 401
            return redirect(url_for("admin_login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def generate_qr(ticket_id: str) -> Path:
    QR_DIR.mkdir(exist_ok=True)
    path = QR_DIR / f"{ticket_id}.png"
    img = qrcode.make(ticket_id)
    img.save(path)
    return path


def send_ticket_email(attendee: dict, qr_path: Path) -> tuple[bool, str]:
    username = os.getenv("MAIL_USERNAME", "").strip()
    password = os.getenv("MAIL_PASSWORD", "").strip()
    mail_from = os.getenv("MAIL_FROM", username).strip() or username
    host = os.getenv("MAIL_SMTP_HOST", "smtp.gmail.com").strip()
    port = int(os.getenv("MAIL_SMTP_PORT", "587"))

    if (
        not username
        or not password
        or username == "youremail@gmail.com"
        or password == "your-gmail-app-password"
    ):
        return False, "Email is not configured. Add MAIL_USERNAME and MAIL_PASSWORD to .env."

    msg = MIMEMultipart("related")
    msg["Subject"] = f"Your {EVENT_NAME} ticket"
    msg["From"] = mail_from
    msg["To"] = attendee["email"]

    html = f"""
    <html>
      <body style="font-family: Arial, sans-serif; color: #1a1a1a;">
        <h2>{EVENT_NAME} confirmation</h2>
        <p>Hi {attendee["full_name"]},</p>
        <p>You are registered. Bring this QR code to check in at the event.</p>
        <p>
          <strong>Ticket ID:</strong> {attendee["id"]}<br>
          <strong>Organization:</strong> {attendee["organization"]}
        </p>
        <p><img src="cid:ticketqr" alt="QR ticket" style="width:220px;height:220px;"></p>
        <p>See you there.</p>
      </body>
    </html>
    """
    alt = MIMEMultipart("alternative")
    alt.attach(
        MIMEText(
            f"Hi {attendee['full_name']},\n\n"
            f"You are registered for {EVENT_NAME}.\n"
            f"Ticket ID: {attendee['id']}\n"
            "Your QR code is attached.\n",
            "plain",
        )
    )
    alt.attach(MIMEText(html, "html"))
    msg.attach(alt)

    with open(qr_path, "rb") as f:
        image = MIMEImage(f.read(), _subtype="png")
    image.add_header("Content-ID", "<ticketqr>")
    image.add_header("Content-Disposition", "inline", filename=f"{attendee['id']}.png")
    msg.attach(image)

    payload = msg.as_string()
    on_render = bool(os.getenv("RENDER") or os.getenv("RENDER_SERVICE_ID"))
    if on_render:
        return _send_https_ticket(attendee, mail_from, qr_path, html)
    try:
        _smtp_send(host, port, username, password, mail_from, attendee["email"], payload)
        return True, "Confirmation email sent."
    except Exception as first_error:
        if not _is_network_error(first_error):
            return False, f"Could not send email: {first_error}"
        fallback_port = 587 if port == 465 else 465
        try:
            _smtp_send(
                "smtp.gmail.com",
                fallback_port,
                username,
                password,
                mail_from,
                attendee["email"],
                payload,
            )
            return True, "Confirmation email sent."
        except Exception as second_error:
            return False, f"Could not send email: {second_error}"


def _smtp_send(host, port, username, password, mail_from, to_email, payload):
    port = int(port)
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=20) as smtp:
            smtp.login(username, password)
            smtp.sendmail(mail_from, [to_email], payload)
        return
    with smtplib.SMTP(host, port, timeout=20) as smtp:
        smtp.starttls()
        smtp.login(username, password)
        smtp.sendmail(mail_from, [to_email], payload)


def _send_https_ticket(attendee, mail_from, qr_path, html):
    if os.getenv("SENDGRID_API_KEY", "").strip():
        ok, msg = _send_sendgrid(attendee, mail_from, qr_path, html)
        if ok:
            return ok, msg
        return False, msg
    return _send_resend(attendee, mail_from, qr_path, html)


def _http_json(url, headers, body):
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.status, resp.read()[:300]


def _send_sendgrid(attendee, mail_from, qr_path, html):
    key = os.getenv("SENDGRID_API_KEY", "").strip()
    if not key:
        return False, "Add SENDGRID_API_KEY"
    from_email = mail_from or os.getenv("MAIL_USERNAME", "").strip()
    body = {
        "personalizations": [{"to": [{"email": attendee["email"]}]}],
        "from": {"email": from_email, "name": EVENT_NAME},
        "subject": f"Your {EVENT_NAME} ticket",
        "content": [{"type": "text/html", "value": html}],
        "attachments": [
            {
                "content": base64.b64encode(qr_path.read_bytes()).decode("ascii"),
                "filename": "ticket.png",
                "type": "image/png",
                "disposition": "inline",
                "content_id": "ticketqr",
            }
        ],
    }
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "User-Agent": "EventQrCheckin/1.0 (Render)",
        "Accept": "application/json",
    }
    try:
        _http_json("https://api.sendgrid.com/v3/mail/send", headers, body)
        return True, "Confirmation email sent."
    except urllib.error.HTTPError as exc:
        return False, f"Could not send email: SendGrid HTTP {exc.code}"
    except Exception as exc:
        return False, f"Could not send email: {exc}"


def _send_resend(attendee, mail_from, qr_path, html):
    key = os.getenv("RESEND_API_KEY", "").strip()
    if not key:
        return False, "Could not send email: Render blocks Gmail SMTP. Add SENDGRID_API_KEY or RESEND_API_KEY."
    resend_from = "onboarding@" + "resend." + "dev"
    body = {
        "from": f"{EVENT_NAME} <{resend_from}>",
        "to": [attendee["email"]],
        "reply_to": mail_from or None,
        "subject": f"Your {EVENT_NAME} ticket",
        "html": html,
        "attachments": [
            {
                "filename": "ticket.png",
                "content": base64.b64encode(qr_path.read_bytes()).decode("ascii"),
            }
        ],
    }
    if not body["reply_to"]:
        del body["reply_to"]
    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": "EventQrCheckin/1.0 (Render)",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            resp.read()
        return True, "Confirmation email sent."
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:200].decode("utf-8", errors="replace")
        return False, f"Could not send email: {detail[:160]}"
    except Exception as exc:
        return False, f"Could not send email: {exc}"


def _is_network_error(exc):
    if isinstance(exc, (TimeoutError, socket.timeout, socket.gaierror, ConnectionError)):
        return True
    if isinstance(exc, OSError) and getattr(exc, "errno", None) in (101, 111, 110, 113, 51, 64):
        return True
    return "Network is unreachable" in str(exc)


@app.route("/", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html", event_name=EVENT_NAME)

    full_name = request.form.get("full_name", "").strip()
    email = request.form.get("email", "").strip().lower()
    organization = request.form.get("organization", "").strip()
    contact_number = request.form.get("contact_number", "").strip()

    errors = []
    if not full_name:
        errors.append("Full name is required.")
    if not EMAIL_RE.match(email):
        errors.append("Enter a valid email address.")
    if not organization:
        errors.append("Organization is required.")
    if not PHONE_RE.match(contact_number):
        errors.append("Enter a valid contact number.")
    if ADMIN_EMAIL and email == ADMIN_EMAIL:
        errors.append("That email is reserved for staff login.")

    if errors:
        for message in errors:
            flash(message, "error")
        return render_template(
            "register.html",
            event_name=EVENT_NAME,
            form={
                "full_name": full_name,
                "email": email,
                "organization": organization,
                "contact_number": contact_number,
            },
        ), 400

    ticket_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    conn = get_db()
    try:
        conn.execute(
            """
            INSERT INTO attendees
            (id, full_name, email, organization, contact_number, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'registered', ?)
            """,
            (ticket_id, full_name, email, organization, contact_number, created_at),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        flash("That email is already registered.", "error")
        return render_template(
            "register.html",
            event_name=EVENT_NAME,
            form={
                "full_name": full_name,
                "email": email,
                "organization": organization,
                "contact_number": contact_number,
            },
        ), 400
    conn.close()

    qr_path = generate_qr(ticket_id)
    attendee = {
        "id": ticket_id,
        "full_name": full_name,
        "email": email,
        "organization": organization,
    }
    emailed, email_message = send_ticket_email(attendee, qr_path)
    flash(email_message, "ok" if emailed else "warn")
    return redirect(url_for("success", ticket_id=ticket_id))


@app.route("/success/<ticket_id>")
def success(ticket_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM attendees WHERE id = ?", (ticket_id,)).fetchone()
    conn.close()
    if row is None:
        flash("Ticket not found.", "error")
        return redirect(url_for("register"))

    attendee = dict(row)
    qr_path = QR_DIR / f"{ticket_id}.png"
    if not qr_path.exists():
        generate_qr(ticket_id)

    return render_template(
        "success.html",
        event_name=EVENT_NAME,
        attendee=attendee,
    )


@app.route("/qr/<ticket_id>")
def qr_image(ticket_id):
    path = QR_DIR / f"{ticket_id}.png"
    if not path.exists():
        conn = get_db()
        row = conn.execute("SELECT id FROM attendees WHERE id = ?", (ticket_id,)).fetchone()
        conn.close()
        if row is None:
            return "Not found", 404
        generate_qr(ticket_id)
    return send_from_directory(QR_DIR, f"{ticket_id}.png")


@app.route("/checkin")
@admin_required
def checkin_page():
    return render_template("checkin.html", event_name=EVENT_NAME)


@app.route("/api/checkin", methods=["POST"])
@admin_required
def api_checkin():
    data = request.get_json(silent=True) or {}
    ticket_id = (data.get("ticket_id") or "").strip()
    if not ticket_id:
        return jsonify({"ok": False, "status": "invalid", "message": "No ticket ID in the scan."}), 400

    conn = get_db()
    row = conn.execute("SELECT * FROM attendees WHERE id = ?", (ticket_id,)).fetchone()
    if row is None:
        conn.close()
        return jsonify({"ok": False, "status": "invalid", "message": "Unknown ticket."}), 404

    attendee = dict(row)
    if attendee["status"] == "checked_in":
        conn.close()
        return jsonify(
            {
                "ok": True,
                "status": "already_checked_in",
                "message": "Already checked in.",
                "attendee": {
                    "id": attendee["id"],
                    "full_name": attendee["full_name"],
                    "email": attendee["email"],
                    "checked_in_at": attendee["checked_in_at"],
                },
            }
        )

    checked_in_at = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "UPDATE attendees SET status = 'checked_in', checked_in_at = ? WHERE id = ?",
        (checked_in_at, ticket_id),
    )
    conn.commit()
    conn.close()
    return jsonify(
        {
            "ok": True,
            "status": "checked_in",
            "message": "Checked In",
            "attendee": {
                "id": attendee["id"],
                "full_name": attendee["full_name"],
                "email": attendee["email"],
                "checked_in_at": checked_in_at,
            },
        }
    )


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    next_path = request.values.get("next", "")
    if session.get("admin"):
        return redirect(safe_next(next_path))

    form_email = ""
    if request.method == "POST":
        form_email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        email_ok = ADMIN_EMAIL and secrets.compare_digest(form_email, ADMIN_EMAIL)
        password_ok = ADMIN_PASSWORD and secrets.compare_digest(password, ADMIN_PASSWORD)
        if email_ok and password_ok:
            session["admin"] = True
            return redirect(safe_next(next_path))
        flash("Incorrect email or password.", "error")

    return render_template(
        "login.html",
        event_name=EVENT_NAME,
        form_email=form_email,
        next_path=next_path if next_path in ALLOWED_NEXT else "",
    )


@app.route("/admin/logout", methods=["POST"])
def admin_logout():
    session.pop("admin", None)
    flash("You have been logged out.", "ok")
    return redirect(url_for("admin_login"))


@app.route("/admin/clear", methods=["POST"])
@admin_required
def admin_clear():
    conn = get_db()
    if ADMIN_EMAIL:
        conn.execute(
            "DELETE FROM attendees WHERE lower(email) != ?",
            (ADMIN_EMAIL,),
        )
    else:
        conn.execute("DELETE FROM attendees")
    conn.commit()
    conn.close()
    if QR_DIR.exists():
        for path in QR_DIR.glob("*.png"):
            path.unlink(missing_ok=True)
    flash("Attendee list cleared. Those emails can register again.", "ok")
    return redirect(url_for("admin"))


@app.route("/admin")
@admin_required
def admin():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM attendees ORDER BY created_at DESC"
    ).fetchall()
    conn.close()
    attendees = [dict(r) for r in rows]
    checked_in = sum(1 for a in attendees if a["status"] == "checked_in")
    return render_template(
        "admin.html",
        event_name=EVENT_NAME,
        attendees=attendees,
        total=len(attendees),
        checked_in=checked_in,
    )


init_db()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
