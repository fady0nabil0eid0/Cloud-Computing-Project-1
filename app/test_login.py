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
