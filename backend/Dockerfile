FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY migrations migrations
COPY app app

# The storage volume takes its ownership from this directory.
RUN useradd --system --uid 10001 app && mkdir -p /data/storage && chown -R app /data
USER app

EXPOSE 8000
# Only the Nginx container can reach this port, and it overwrites X-Forwarded-For.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers", "--forwarded-allow-ips", "*"]
