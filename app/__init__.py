import os
import secrets

from flask import Flask, abort, flash, g, redirect, request, session, url_for

from . import db as database


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-me"),
        DATABASE_URL=os.environ.get(
            "DATABASE_URL", "sqlite:///" + os.path.join(app.instance_path, "app.db")),
        STORAGE_BACKEND=os.environ.get("STORAGE_BACKEND", "local"),  # local | s3 | gcs
        UPLOAD_DIR=os.environ.get("UPLOAD_DIR", os.path.join(app.instance_path, "uploads")),
        S3_BUCKET=os.environ.get("S3_BUCKET", ""),
        GCS_BUCKET=os.environ.get("GCS_BUCKET", ""),
        AWS_REGION=os.environ.get("AWS_REGION", "ap-south-1"),
        TEACHER_CODE=os.environ.get("TEACHER_CODE", ""),
        TZ_OFFSET_MINUTES=int(os.environ.get("TZ_OFFSET_MINUTES", "330")),  # IST
        APP_VERSION=(os.environ.get("RENDER_GIT_COMMIT") or os.environ.get("APP_VERSION", "dev"))[:7],
        MAX_CONTENT_LENGTH=10 * 1024 * 1024,
    )
    if config:
        app.config.update(config)
    os.makedirs(app.instance_path, exist_ok=True)
    database.init_app(app)

    from .routes import bp, current_user
    app.register_blueprint(bp)

    @app.before_request
    def load_user_and_check_csrf():
        g.user = current_user()
        if request.method == "POST":
            token = session.get("csrf")
            if not token or not secrets.compare_digest(token, request.form.get("csrf", "")):
                abort(400, "Invalid CSRF token")

    @app.context_processor
    def inject():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return {"csrf": session["csrf"], "user": g.get("user"),
                "version": app.config["APP_VERSION"]}

    @app.template_filter("dt")
    def dt_filter(value):
        return (value or "")[:16]

    @app.errorhandler(413)
    def too_large(_e):
        flash("File is too large (max 10 MB).", "error")
        return redirect(url_for("main.dashboard"))

    return app
