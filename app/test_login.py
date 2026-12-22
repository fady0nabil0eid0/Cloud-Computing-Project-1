import os
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

if os.getenv("DB_NAME") != "noticeboard_test":
    raise RuntimeError("Use a dedicated noticeboard_test database.")

import otp
from app import app, database
from werkzeug.security import generate_password_hash

KEY = "JBSWY3DPEHPK3PXP"
PASSWORD = "TestOnly-Example"
HASH = generate_password_hash(PASSWORD)


def client():
    c = app.test_client()
    assert c.get("/").status_code == 200
    return c


def submit(c, url, **data):
    return c.post(url, data=dict(data, csrf=c.get_cookie("csrf").value))


def login(c, name="student", **changes):
    data = dict(username=name, role=name, password=PASSWORD,
                otp=otp.code(KEY, int(time.time())//30))
    data.update(changes)
    return submit(c, "/login", **data).status_code


class Access(unittest.TestCase):
    def setUp(self):
        app.testing = True
        with database() as cur:
            cur.execute("TRUNCATE announcements, users")
            for role in ["student","instructor"]:
                cur.execute("""INSERT INTO users(username,display_name,role,password_hash,otp_secret)
                               VALUES (%s,%s,%s,%s,%s)""", (role,role.title(),role,HASH,KEY))
        self.c = client()

    def test_invalid(self):
        for attempt in [dict(role="instructor"),dict(password="bad"),dict(otp=""),dict(username="unknown")]:
            self.assertEqual(login(self.c, **attempt), 401)

    def test_throttle(self):
        for _ in range(5):
            self.assertEqual(login(self.c, otp="bad"),401)
        self.assertEqual(login(self.c),429)

    def test_student(self):
        self.assertEqual(submit(self.c,"/post").status_code,403)
        self.assertEqual(login(self.c),302)
        self.assertNotIn(b"New announcement",self.c.get("/").data)
        self.assertEqual(submit(self.c,"/post",role="instructor",title="x",body="b",course_code="C").status_code,403)

    def test_publish(self):
        self.assertEqual(login(self.c,"instructor"),302)
        self.assertEqual(self.c.post("/post").status_code,403)
        self.assertEqual(submit(self.c,"/post").status_code,400)
        self.assertEqual(submit(self.c,"/post",title="Exam",body="Monday",course_code="CET",instructor_name="Fake").status_code,302)
        reader = client()
        self.assertEqual(login(reader),302)
        result = reader.get("/?q=exam").data
        self.assertIn(b"Posted by Instructor",result)
        self.assertIn(b"Monday",result)
        self.assertNotIn(b"Monday",reader.get("/?q=other").data)

    def test_race(self):
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(login,[self.c,client()])),[302,409])

    def test_logout(self):
        with patch("otp.time.time",return_value=1800000000):
            self.assertEqual(login(self.c),302)
            self.assertEqual(submit(self.c,"/logout").status_code,302)
            self.assertEqual(login(self.c),401)
        with patch("otp.time.time",return_value=1800000030):
            self.assertEqual(login(client()),302)

    def test_expiry(self):
        self.assertEqual(login(self.c),302)
        with database() as cur:
            cur.execute("UPDATE users SET expires_at=now()-interval '1 minute' WHERE session_hash IS NOT NULL")
        self.assertIn(b"Sign in",self.c.get("/").data)
        with patch("otp.time.time",return_value=time.time()+60):
            self.assertEqual(login(client()),302)

    def published_notice(self):
        self.assertEqual(login(self.c, "instructor"), 302)
        submit(self.c, "/post", course_code="CET", title="Original", body="Lab")
        with database() as cur:
            cur.execute("SELECT id FROM announcements")
            return "/announcements/" + str(cur.fetchone()["id"])

    def test_owner_changes_and_removes_notice(self):
        url = self.published_notice()
        self.assertIn(b"Save changes", self.c.get("/").data)
        reader = client()
        self.assertEqual(login(reader), 302)
        self.assertEqual(submit(self.c, url+"/edit", course_code="ABC", title="Updated", body="Friday").status_code, 302)
        self.assertIn(b"Friday", reader.get("/").data)
        self.assertEqual(submit(self.c, url+"/delete", confirm="yes").status_code, 302)
        self.assertNotIn(b"Friday", reader.get("/").data)

    def test_protected_actions(self):
        url = self.published_notice()
        self.assertEqual(self.c.post(url+"/delete").status_code, 403)
        self.assertEqual(submit(self.c, url+"/delete").status_code, 400)
        self.assertEqual(submit(self.c, url+"/edit", title=" ").status_code, 400)
        visitor = client()
        self.assertEqual(submit(visitor, url+"/delete", confirm="yes").status_code, 403)
        self.assertEqual(login(visitor), 302)
        self.assertNotIn(b"Save changes", visitor.get("/").data)
        self.assertEqual(submit(visitor, url+"/edit").status_code, 403)
        self.assertEqual(submit(visitor, url+"/delete", confirm="yes").status_code, 403)
        self.assertIn(b"Original", self.c.get("/").data)

    def test_other_instructor_and_legacy(self):
        url = self.published_notice()
        with database() as cur:
            cur.execute("UPDATE users SET role='instructor' WHERE username='student'")
        other = client()
        self.assertEqual(login(other, "student", role="instructor"), 302)
        for account in [other, self.c]:
            if account is self.c:
                with database() as cur:
                    cur.execute("UPDATE announcements SET author_id=NULL")
            self.assertNotIn(b"Save changes", account.get("/").data)
            self.assertEqual(submit(account, url+"/edit", course_code="X", title="X", body="X").status_code, 404)
            self.assertEqual(submit(account, url+"/delete", confirm="yes").status_code, 404)
            self.assertIn(b"Original", account.get("/").data)

    def test_dashboard(self):
        self.published_notice()
        result = app.test_cli_runner().invoke(args=["record-status"],
            input='[["Docker","web","v4","running"]]')
        self.assertEqual(result.exit_code, 0, result.output)
        view = self.c.get("/?q=missing").data
        self.assertIn(b"All notices</dt><dd>1", view)
        self.assertIn(b"running</td>", view)
        reader = client()
        self.assertEqual(login(reader), 302)
        self.assertNotIn(b"Board KPIs", reader.get("/").data)
        self.assertNotIn(b"running</td>", reader.get("/").data)
        self.assertNotIn(b"Board KPIs", client().get("/").data)

    def test_rotation(self):
        self.assertEqual(login(self.c), 302)
        result = app.test_cli_runner().invoke(args=["rotate-user", "student"],
            input="replacement-123\nreplacement-123\n")
        self.assertEqual(result.exit_code, 0)
        self.assertIn(b"Sign in", self.c.get("/").data)
        self.assertEqual(login(client()), 401)

    def test_readiness(self):
        self.assertEqual(self.c.get("/health").json["version"], "v4")
        self.assertEqual(self.c.get("/live").status_code, 200)
