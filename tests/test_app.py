"""Automated tests - run by GitHub Actions / Jenkins on every push.
Run locally:  python -m unittest -v"""
import io
import os
import shutil
import tempfile
import unittest

from app import create_app


class AppTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.app = create_app({
            "TESTING": True,
            "DATABASE_URL": "sqlite:///" + os.path.join(self.tmp, "t.db"),
            "UPLOAD_DIR": os.path.join(self.tmp, "up"),
            "TEACHER_CODE": "T-SECRET",
            "SECRET_KEY": "test",
        })

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # helpers ---------------------------------------------------------------
    def client(self):
        return self.app.test_client()

    def post(self, c, url, data=None, **kw):
        with c.session_transaction() as s:
            token = s.get("csrf")
        if not token:  # logging in/out resets the session; a page view issues a fresh token
            c.get("/login")
            with c.session_transaction() as s:
                token = s["csrf"]
        return c.post(url, data=dict(data or {}, csrf=token), **kw)

    def signup(self, name, email, code=""):
        c = self.client()
        r = self.post(c, "/register", {"full_name": name, "email": email, "password": "secret1", "teacher_code": code})
        self.assertEqual(r.status_code, 302)
        return c

    def make_assignment(self, teacher, due="2099-12-31T23:59", title="Lab 1"):
        self.post(teacher, "/assignments", {"title": title, "description": "do it", "due": due})

    def upload(self, c, aid, name="work.pdf", content=b"hello"):
        return self.post(c, f"/assignments/{aid}/submit", {"file": (io.BytesIO(content), name)},
                         content_type="multipart/form-data")

    # tests -----------------------------------------------------------------
    def test_health(self):
        r = self.app.test_client().get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["db"], "up")

    def test_login_required(self):
        r = self.app.test_client().get("/dashboard")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login", r.headers["Location"])

    def test_csrf_blocks_post_without_token(self):
        r = self.app.test_client().post("/login", data={"email": "a@b.c", "password": "x"})
        self.assertEqual(r.status_code, 400)

    def test_signup_is_student_unless_valid_teacher_code(self):
        self.assertIn(b"(student)", self.signup("Stu", "s@x.com").get("/dashboard").data)
        self.assertIn(b"(teacher)", self.signup("Tea", "t@x.com", "T-SECRET").get("/dashboard").data)
        c = self.client()
        r = self.post(c, "/register", {"full_name": "Bad", "email": "b@x.com", "password": "secret1", "teacher_code": "nope"})
        self.assertEqual(r.status_code, 400)

    def test_wrong_password_rejected(self):
        self.signup("Stu", "s@x.com")
        c = self.client()
        r = self.post(c, "/login", {"email": "s@x.com", "password": "wrong"})
        self.assertEqual(r.status_code, 401)

    def test_student_cannot_create_assignment(self):
        s = self.signup("Stu", "s@x.com")
        r = self.post(s, "/assignments", {"title": "x", "due": "2099-01-01T10:00"})
        self.assertEqual(r.status_code, 403)

    def test_full_flow_submit_late_flag_grade_download(self):
        t = self.signup("Tea", "t@x.com", "T-SECRET")
        s = self.signup("Stu", "s@x.com")
        self.make_assignment(t, due="2000-01-01T10:00", title="Old one")  # deadline already passed
        self.assertIn(b"Overdue", s.get("/dashboard").data)
        self.assertEqual(self.upload(s, 1).status_code, 302)  # still accepted
        page = s.get("/dashboard").data
        self.assertIn(b"(late)", page)
        # teacher sees the late flag and grades it
        self.assertIn(b"(late)", t.get("/assignments/1").data)
        self.post(t, "/submissions/1/grade", {"grade": "85", "feedback": "Good work"})
        page = s.get("/dashboard").data
        self.assertIn(b"Grade: 85/100", page)
        self.assertIn(b"Good work", page)
        # file download works for owner and teacher
        self.assertEqual(s.get("/submissions/1/download").data, b"hello")
        self.assertEqual(t.get("/submissions/1/download").data, b"hello")
        # graded work can no longer be replaced
        self.upload(s, 1, content=b"new")
        self.assertEqual(s.get("/submissions/1/download").data, b"hello")

    def test_replace_before_grading_deletes_old_file(self):
        t = self.signup("Tea", "t@x.com", "T-SECRET")
        s = self.signup("Stu", "s@x.com")
        self.make_assignment(t)
        self.upload(s, 1, content=b"v1")
        self.upload(s, 1, name="work2.pdf", content=b"v2")
        self.assertEqual(s.get("/submissions/1/download").data, b"v2")
        files = [f for _, _, fs in os.walk(os.path.join(self.tmp, "up")) for f in fs]
        self.assertEqual(len(files), 1)

    def test_students_cannot_read_each_others_files(self):
        t = self.signup("Tea", "t@x.com", "T-SECRET")
        a = self.signup("A", "a@x.com")
        b = self.signup("B", "b@x.com")
        self.make_assignment(t)
        self.upload(a, 1)
        self.assertEqual(b.get("/submissions/1/download").status_code, 403)

    def test_bad_file_type_rejected(self):
        t = self.signup("Tea", "t@x.com", "T-SECRET")
        s = self.signup("Stu", "s@x.com")
        self.make_assignment(t)
        self.upload(s, 1, name="virus.exe")
        self.assertNotIn(b"virus.exe", s.get("/dashboard").data)

    def test_path_traversal_filename_is_sanitised(self):
        t = self.signup("Tea", "t@x.com", "T-SECRET")
        s = self.signup("Stu", "s@x.com")
        self.make_assignment(t)
        self.upload(s, 1, name="../../evil.pdf")
        for root, _, files in os.walk(self.tmp):
            for f in files:
                if f.endswith("evil.pdf"):
                    self.assertTrue(root.startswith(os.path.join(self.tmp, "up")))

    def test_csv_export_and_delete(self):
        t = self.signup("Tea", "t@x.com", "T-SECRET")
        s = self.signup("Stu", "s@x.com")
        self.make_assignment(t)
        self.upload(s, 1)
        self.post(t, "/submissions/1/grade", {"grade": "70", "feedback": "ok"})
        csv_text = t.get("/assignments/1/export.csv").data.decode()
        self.assertIn("Stu,s@x.com", csv_text)
        self.assertIn(",70.0,ok", csv_text)
        self.post(t, "/assignments/1/delete")
        self.assertEqual(t.get("/assignments/1").status_code, 404)

    def test_invalid_grade_rejected(self):
        t = self.signup("Tea", "t@x.com", "T-SECRET")
        s = self.signup("Stu", "s@x.com")
        self.make_assignment(t)
        self.upload(s, 1)
        self.post(t, "/submissions/1/grade", {"grade": "500"})
        self.assertNotIn(b"Grade: 500", s.get("/dashboard").data)


if __name__ == "__main__":
    unittest.main()
