FROM python:3.12-slim

WORKDIR /app

# Dependencies first so this layer stays cached when only app code changes.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY seed ./seed

# SQLite lives on a mounted volume so it survives rebuilds.
ENV DATABASE_PATH=/app/data/library.db

EXPOSE 3000

# 0.0.0.0 so nginx can reach it on the Docker network; proxy headers so it sees Cloudflare's HTTPS.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "3000", "--proxy-headers", "--forwarded-allow-ips=*"]
