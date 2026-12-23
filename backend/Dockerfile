FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

COPY requirements.txt constraints.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt -c constraints.txt

# Playwright runs on its own bundled Node, which needs libatomic.so.1. The slim image does not
# have it, and without it every playwright command stops with exit code 127.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/*

RUN python -m playwright install-deps chromium \
    && rm -rf /var/lib/apt/lists/*

RUN python -m playwright install --only-shell chromium

COPY . .

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /data/audit_reports \
    && chown -R app:app /data
USER app

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

# One worker on purpose: the report scheduler and payment reminders run inside this process.
# The API is only reachable through the frontend container, so its proxy headers can be trusted.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
