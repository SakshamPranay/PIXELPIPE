FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Non-root user; the task runs with a read-only root filesystem (only /scratch is writable).
RUN groupadd --system --gid 10001 pixel && useradd --system --uid 10001 --gid pixel --no-create-home pixel \
 && mkdir /scratch && chown 10001:10001 /scratch

# Writable scratch space for the read-only container. Declared as a VOLUME so the Fargate
# bind mount inherits this directory's ownership (a bare /tmp mount would be root-owned).
VOLUME ["/scratch"]
ENV TMPDIR=/scratch HEALTH_FILE=/scratch/heartbeat

WORKDIR /srv
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY app ./app
USER 10001:10001
CMD ["python", "-m", "app.main"]
