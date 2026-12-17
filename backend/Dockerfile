# CodeSync backend, packaged so submitted code runs inside a locked-down container.
FROM python:3.12-slim

# Compilers and runtimes for the languages CodeSync can run (util-linux provides prlimit / unshare)
RUN apt-get update \
 && apt-get install -y --no-install-recommends gcc g++ libc6-dev default-jdk-headless nodejs util-linux \
 && rm -rf /var/lib/apt/lists/*

# Programs run as an ordinary user with no admin rights
RUN useradd --create-home --uid 10001 runner \
 && mkdir -p /data /tmp/codesync \
 && chown runner:runner /data /tmp/codesync

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py .

ENV CODESYNC_DB_PATH=/data/codesync.db \
    CODESYNC_RUN_DIR=/tmp/codesync/runs \
    CODESYNC_PCH_DIR=/tmp/codesync/pch \
    CODESYNC_MAX_PROCESSES=512 \
    PYTHONUNBUFFERED=1

USER runner
EXPOSE 8000
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
