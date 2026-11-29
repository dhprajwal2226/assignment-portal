import csv
import hmac
import io
import time
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import (Blueprint, Response, abort, current_app, flash, g, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from . import storage
from .db import get_db

bp = Blueprint("main", __name__)
ALLOWED = {"pdf", "doc", "docx", "txt", "zip", "png", "jpg", "jpeg", "py", "java", "c", "cpp", "ipynb", "ppt", "pptx"}


def now_str():
    """Current time in the app's timezone as 'YYYY-MM-DD HH:MM:SS' (sortable text)."""
    off = timedelta(minutes=current_app.config["TZ_OFFSET_MINUTES"])
    return (datetime.now(timezone.utc) + off).strftime("%Y-%m-%d %H:%M:%S")


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    return get_db().one("SELECT id, full_name, email, role FROM users WHERE id=?", (uid,))


def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not g.user:
            return redirect(url_for("main.login"))
        return fn(*a, **kw)
    return wrapper


def role_required(role):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if not g.user:
                return redirect(url_for("main.login"))
            if g.user["role"] != role:
                abort(403)
            return fn(*a, **kw)
        return wrapper
    return deco


# ---------- auth ----------
@bp.get("/")
def index():
    return redirect(url_for("main.dashboard" if g.user else "main.login"))


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        pw = request.form.get("password", "")
        code = request.form.get("teacher_code", "").strip()
        db = get_db()
        error = None
        if not name or "@" not in email or len(pw) < 6:
            error = "Enter your name, a valid email and a password of at least 6 characters."
        elif db.one("SELECT id FROM users WHERE email=?", (email,)):
            error = "That email is already registered."
        teacher_code = current_app.config["TEACHER_CODE"]
        is_teacher = bool(code and teacher_code and hmac.compare_digest(code, teacher_code))
        if not error and code and not is_teacher:
            error = "Invalid teacher code."
        if error:
            flash(error, "error")
            return render_template("register.html"), 400
        uid = db.execute(
            "INSERT INTO users(full_name,email,password_hash,role,created_at) VALUES(?,?,?,?,?)",
            (name, email, generate_password_hash(pw), "teacher" if is_teacher else "student", now_str()))
        session.clear()
        session["user_id"] = uid
        flash("Account created.", "ok")
        return redirect(url_for("main.dashboard"))
    return render_template("register.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        row = get_db().one("SELECT id, password_hash FROM users WHERE email=?", (email,))
        if row and check_password_hash(row["password_hash"], request.form.get("password", "")):
            session.clear()
            session["user_id"] = row["id"]
            return redirect(url_for("main.dashboard"))
        flash("Wrong email or password.", "error")
        return render_template("login.html"), 401
    return render_template("login.html")


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("main.login"))


# ---------- health (used by Docker, CI and the cloud load balancer) ----------
@bp.get("/health")
def health():
    try:
        get_db().one("SELECT 1 AS ok")
        return {"status": "ok", "db": "up", "version": current_app.config["APP_VERSION"]}
    except Exception:
        return {"status": "error", "db": "down"}, 503


# ---------- dashboards ----------
@bp.get("/dashboard")
@login_required
def dashboard():
    db = get_db()
    if g.user["role"] == "teacher":
        rows = db.query(
            "SELECT a.*, (SELECT COUNT(*) FROM submissions s WHERE s.assignment_id=a.id) AS n_subs "
            "FROM assignments a ORDER BY a.due_at DESC")
        return render_template("teacher.html", assignments=rows)
    rows = db.query(
        "SELECT a.*, s.id AS sub_id, s.file_name, s.submitted_at, s.grade, s.feedback "
        "FROM assignments a LEFT JOIN submissions s ON s.assignment_id=a.id AND s.student_id=? "
        "ORDER BY a.due_at", (g.user["id"],))
    return render_template("student.html", assignments=rows, now=now_str())


# ---------- teacher actions ----------
@bp.post("/assignments")
@role_required("teacher")
def create_assignment():
    title = request.form.get("title", "").strip()
    try:
        due = datetime.strptime(request.form.get("due", ""), "%Y-%m-%dT%H:%M").strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        due = None
    if not title or not due:
        flash("Title and a valid deadline are required.", "error")
    else:
        get_db().execute(
            "INSERT INTO assignments(title,description,due_at,created_by,created_at) VALUES(?,?,?,?,?)",
            (title, request.form.get("description", "").strip(), due, g.user["id"], now_str()))
        flash("Assignment published.", "ok")
    return redirect(url_for("main.dashboard"))


@bp.get("/assignments/<int:aid>")
@role_required("teacher")
def assignment_detail(aid):
    db = get_db()
    a = db.one("SELECT * FROM assignments WHERE id=?", (aid,)) or abort(404)
    subs = db.query(
        "SELECT s.*, u.full_name, u.email FROM submissions s JOIN users u ON u.id=s.student_id "
        "WHERE s.assignment_id=? ORDER BY s.submitted_at", (aid,))
    missing = db.query(
        "SELECT full_name, email FROM users WHERE role='student' AND id NOT IN "
        "(SELECT student_id FROM submissions WHERE assignment_id=?) ORDER BY full_name", (aid,))
    return render_template("submissions.html", a=a, subs=subs, missing=missing)


@bp.post("/assignments/<int:aid>/delete")
@role_required("teacher")
def delete_assignment(aid):
    db = get_db()
    for s in db.query("SELECT file_key FROM submissions WHERE assignment_id=?", (aid,)):
        storage.delete(s["file_key"])
    db.execute("DELETE FROM assignments WHERE id=?", (aid,))  # submissions cascade
    flash("Assignment deleted.", "ok")
    return redirect(url_for("main.dashboard"))


@bp.post("/submissions/<int:sid>/grade")
@role_required("teacher")
def grade(sid):
    db = get_db()
    s = db.one("SELECT assignment_id FROM submissions WHERE id=?", (sid,)) or abort(404)
    raw = request.form.get("grade", "").strip()
    try:
        value = float(raw) if raw else None
        if value is not None and not 0 <= value <= 100:
            raise ValueError
    except ValueError:
        flash("Grade must be a number between 0 and 100.", "error")
        return redirect(url_for("main.assignment_detail", aid=s["assignment_id"]))
    db.execute("UPDATE submissions SET grade=?, feedback=? WHERE id=?",
               (value, request.form.get("feedback", "").strip(), sid))
    flash("Grade saved.", "ok")
    return redirect(url_for("main.assignment_detail", aid=s["assignment_id"]))


@bp.get("/assignments/<int:aid>/export.csv")
@role_required("teacher")
def export_csv(aid):
    db = get_db()
    a = db.one("SELECT * FROM assignments WHERE id=?", (aid,)) or abort(404)
    rows = db.query(
        "SELECT u.full_name, u.email, s.submitted_at, s.grade, s.feedback FROM submissions s "
        "JOIN users u ON u.id=s.student_id WHERE s.assignment_id=? ORDER BY u.full_name", (aid,))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Name", "Email", "Submitted at", "Late", "Grade", "Feedback"])
    for r in rows:
        w.writerow([r["full_name"], r["email"], r["submitted_at"],
                    "yes" if r["submitted_at"] > a["due_at"] else "no", r["grade"], r["feedback"]])
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=assignment_{aid}_grades.csv"})


# ---------- student actions ----------
@bp.post("/assignments/<int:aid>/submit")
@role_required("student")
def submit(aid):
    db = get_db()
    db.one("SELECT id FROM assignments WHERE id=?", (aid,)) or abort(404)
    f = request.files.get("file")
    if not f or not f.filename:
        flash("Choose a file first.", "error")
        return redirect(url_for("main.dashboard"))
    name = secure_filename(f.filename)
    if "." not in name or name.rsplit(".", 1)[1].lower() not in ALLOWED:
        flash("File type not allowed. Allowed: " + ", ".join(sorted(ALLOWED)), "error")
        return redirect(url_for("main.dashboard"))
    old = db.one("SELECT * FROM submissions WHERE assignment_id=? AND student_id=?", (aid, g.user["id"]))
    if old and old["grade"] is not None:
        flash("This submission is already graded and cannot be replaced.", "error")
        return redirect(url_for("main.dashboard"))
    key = f"{g.user['id']}/{aid}/{int(time.time())}_{name}"
    storage.save(f, key)
    if old:
        db.execute("UPDATE submissions SET file_key=?, file_name=?, submitted_at=? WHERE id=?",
                   (key, name, now_str(), old["id"]))
        storage.delete(old["file_key"])
    else:
        db.execute("INSERT INTO submissions(assignment_id,student_id,file_key,file_name,submitted_at) "
                   "VALUES(?,?,?,?,?)", (aid, g.user["id"], key, name, now_str()))
    flash("Submitted.", "ok")
    return redirect(url_for("main.dashboard"))


@bp.get("/submissions/<int:sid>/download")
@login_required
def download(sid):
    s = get_db().one("SELECT * FROM submissions WHERE id=?", (sid,)) or abort(404)
    if g.user["role"] != "teacher" and s["student_id"] != g.user["id"]:
        abort(403)  # students may only fetch their own files
    return storage.send(s["file_key"], s["file_name"])
