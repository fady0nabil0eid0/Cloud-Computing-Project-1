import base64
import json
import sys
import otp
import hashlib
import os
import secrets
import socket
import time
from contextlib import closing, contextmanager
from pathlib import Path

import click
import psycopg2
from psycopg2.extras import RealDictCursor
from flask import Flask, abort, redirect, render_template, request, make_response
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 65536
HOST = os.getenv("DB_HOST", "localhost")
COOKIE = dict(httponly=True, samesite="Lax", secure=os.getenv("HTTPS_ONLY") == "1")


@contextmanager
def database():
    with closing(psycopg2.connect(
        host=HOST, port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "noticeboard"),
        user=os.getenv("DB_USER", "nb_user"),
        password=os.environ["DB_PASSWORD"], connect_timeout=5
    )) as conn:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            yield cur


def initialize():
    for attempt in range(10):
        try:
            with database() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(322012)")
                cur.execute(Path(__file__).with_name("schema.sql").read_text())
                cur.execute("SELECT id FROM announcements LIMIT 1")
                if not cur.fetchone():
                    cur.execute(Path(__file__).with_name("seed.sql").read_text())
            return
        except psycopg2.OperationalError:
            if attempt == 9:
                raise
            time.sleep(2)


initialize()


@app.cli.command("create-user")
@click.argument("role", type=click.Choice(["student", "instructor"]))
@click.argument("username")
@click.argument("name")
@click.password_option()
def create_user(role, username, name, password):
    secret = base64.b32encode(secrets.token_bytes(20)).decode()
    username = username.strip().lower()
    if not (1 <= len(username) <= 64 and 1 <= len(name.strip()) <= 80 and 12 <= len(password) <= 256):
        raise click.ClickException("Check account details. Use a password of 12-256 characters.")
    with database() as cur:
        cur.execute("""INSERT INTO users(role,username,display_name,password_hash,otp_secret)
                       VALUES (%s,%s,%s,%s,%s) ON CONFLICT(username) DO NOTHING""",
                    (role, username, name.strip(), generate_password_hash(password),secret))
        if not cur.rowcount:
            raise click.ClickException("Username already exists.")
    click.echo("Private authenticator setup key (time based): " + secret)


@app.cli.command("rotate-user")
@click.argument("username")
@click.password_option()
def rotate_user(username, password):
    """Replace an exposed password and authenticator and end the old session."""
    if not 12 <= len(password) <= 256:
        raise click.ClickException("Use 12-256 characters.")
    key = base64.b32encode(secrets.token_bytes(20)).decode()
    with database() as cur:
        cur.execute("""UPDATE users SET password_hash=%s, otp_secret=%s,
                       last_step=NULL, session_hash=NULL, expires_at=NULL,
                       failures=0, blocked_until=NULL WHERE username=%s""",
                    (generate_password_hash(password), key, username.strip().lower()))
        if not cur.rowcount:
            raise click.ClickException("Unknown user.")
    click.echo("Private authenticator setup key (time based): " + key)


@app.cli.command("record-status")
def record_status():
    """Read a limited inventory from the operator's local collector."""
    rows = json.loads(sys.stdin.read(65536))
    if not isinstance(rows, list) or len(rows) > 100 or any(
        not isinstance(row, list) or len(row) != 4 or
        any(not isinstance(v, str) or len(v) > 180 for v in row)
        for row in rows
    ):
        raise click.ClickException("Invalid inventory.")
    with database() as cur:
        cur.execute("""INSERT INTO board_inventory (id, collected, items)
                       VALUES (1, now(), %s) ON CONFLICT (id) DO UPDATE
                       SET collected=now(), items=excluded.items""", (json.dumps(rows),))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def current_user(cur):
    cur.execute("""SELECT id,role,display_name FROM users
                   WHERE session_hash=%s AND expires_at>now() FOR UPDATE""",
                (digest(request.cookies.get("sid", "")),))
    return cur.fetchone()


@app.before_request
def verify_form():
    if request.method == "POST":
        token = request.cookies.get("csrf", "")
        if not token or not secrets.compare_digest(token.encode(), request.form.get("csrf", "").encode()):
            abort(403)


@app.after_request
def headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def page(status=200, **data):
    token = request.cookies.get("csrf") or secrets.token_urlsafe(32)
    response = make_response(render_template("index.html", csrf=token, **data), status)
    response.set_cookie("csrf", token, **COOKIE)
    return response


@app.get("/")
def index():
    with database() as cur:
        user = current_user(cur)
        if not user:
            return page()
        query = request.args.get("q", "").strip()[:100]
        cur.execute("""SELECT * FROM announcements
                       WHERE strpos(lower(course_code || ' ' || title || ' ' || body), lower(%s))>0
                       ORDER BY created_at DESC,id DESC""", (query,))
        notices = cur.fetchall()
        metrics = inventory = None
        if user["role"] == "instructor":
            cur.execute("""SELECT count(*) FILTER (WHERE role='student') AS students,
                           count(*) FILTER (WHERE role='instructor') AS instructors,
                           count(*) FILTER (WHERE expires_at>now()) AS sessions,
                           (SELECT count(*) FROM announcements) AS total,
                           (SELECT count(*) FROM announcements WHERE
                              created_at >= now()-interval '7 days') AS recent
                           FROM users""")
            metrics = cur.fetchone()
            cur.execute("""SELECT items AS rows, collected AT TIME ZONE 'UTC' AS stamp,
                           collected < now()-interval '5 minutes' AS stale
                           FROM board_inventory WHERE id=1""")
            inventory = cur.fetchone()
        return page(user=user, notices=notices, q=query, metrics=metrics,
                    inventory=inventory, instance=socket.gethostname())


@app.post("/login")
def login():
    form = request.form
    with database() as cur:
        if current_user(cur):
            return redirect("/")
        cur.execute("""SELECT *,blocked_until>now() AS blocked,expires_at>now() AS active
                       FROM users WHERE username=%s AND role=%s FOR UPDATE""",
                    (form.get("username","").strip().lower(), form.get("role")))
        user = cur.fetchone()
        error = "Check your role, username, password and authenticator code."
        if not user:
            return page(401, error=error)
        if user["blocked"]:
            return page(429, error="Too many attempts. Try again in 5 minutes.")
        step = otp.verify(user["otp_secret"], form.get("otp","").strip())
        if step is None or not check_password_hash(user["password_hash"], form.get("password","")):
            cur.execute("""UPDATE users SET failures=(failures+1)%%5,
                           blocked_until=CASE WHEN failures>=4 THEN now()+interval '5 minutes' END
                           WHERE id=%s""", (user["id"],))
            return page(401, error=error)
        if user["active"]:
            return page(409, error="Already signed in. Sign out on the first device or wait for expiry.")
        if user["last_step"] is not None and step <= user["last_step"]:
            return page(401, error="Wait for the next authenticator code.")
        sid = secrets.token_urlsafe(32)
        cur.execute("""UPDATE users SET session_hash=%s,expires_at=now()+interval '30 minutes',
                       last_step=%s, failures=0,blocked_until=NULL WHERE id=%s""",
                    (digest(sid), step, user["id"]))
    response = redirect("/")
    response.set_cookie("sid", sid, max_age=1800, **COOKIE)
    response.set_cookie("csrf", secrets.token_urlsafe(32), **COOKIE)
    return response


@app.post("/logout")
def logout():
    with database() as cur:
        cur.execute("UPDATE users SET session_hash=NULL, expires_at=NULL WHERE session_hash=%s",
                    (digest(request.cookies.get("sid","")),))
    response = redirect("/")
    response.delete_cookie("sid")
    return response


def notice_fields():
    fields = [request.form.get(key,"").strip() for key in ("course_code","title","body")]
    if not all(0 < len(v) <= n for v,n in zip(fields,(20,150,5000))):
        abort(400)
    return fields


@app.post("/post")
def publish():
    with database() as cur:
        user = current_user(cur)
        if not user or user["role"] != "instructor":
            abort(403)
        fields = notice_fields()
        cur.execute("""INSERT INTO announcements(course_code,title,body,instructor_name,author_id)
                       VALUES (%s,%s,%s,%s,%s)""", (*fields,user["display_name"],user["id"]))
    return redirect("/")


@app.post("/announcements/<int:notice_id>/edit")
@app.post("/announcements/<int:notice_id>/delete")
def manage_notice(notice_id):
    with database() as cur:
        user = current_user(cur)
        if not user or user["role"] != "instructor":
            abort(403)
        owner = (notice_id, user["id"])
        if request.path.endswith("/delete"):
            if request.form.get("confirm") != "yes":
                abort(400)
            cur.execute("DELETE FROM announcements WHERE id=%s AND author_id=%s", owner)
        else:
            cur.execute("""UPDATE announcements SET course_code=%s, title=%s, body=%s
                           WHERE id=%s AND author_id=%s""", (*notice_fields(), *owner))
        if not cur.rowcount:
            abort(404)
    return redirect("/")


@app.get("/health")
def health():
    try:
        with database() as cur:
            cur.execute("SELECT 1")
    except psycopg2.Error:
        return dict(status="unavailable"), 503
    return dict(status="ok", version="v4", host=socket.gethostname(), db_host=HOST)


@app.get("/live")
def live():
    return dict(status="ok")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
