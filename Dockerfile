FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# build info shown in the page footer and /health (set by CI: --build-arg APP_VERSION=<git sha>)
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION UPLOAD_DIR=/data/uploads

# run as a non-root user (security best practice)
RUN useradd -m appuser && mkdir -p /data/uploads /app/instance && chown -R appuser /data /app/instance
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://localhost:%s/health' % os.environ.get('PORT','8000'))"

CMD ["sh", "-c", "gunicorn -b 0.0.0.0:${PORT:-8000} -w 2 wsgi:app"]
