FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Non-root user; the task runs with a read-only root filesystem (only /tmp is writable).
RUN groupadd --system --gid 10001 pixel && useradd --system --uid 10001 --gid pixel --no-create-home pixel

WORKDIR /srv
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY app ./app
USER 10001:10001
CMD ["python", "-m", "app.main"]
