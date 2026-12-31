FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=cloud \
    HOST=0.0.0.0 \
    PORT=8080 \
    DB_PATH=/var/data/ledger.db

RUN apt-get update && apt-get install -y --no-install-recommends \
      tesseract-ocr \
      tesseract-ocr-kor \
      tesseract-ocr-eng \
      curl \
      ca-certificates \
    && (curl -fsSL --max-time 60 https://github.com/tesseract-ocr/tessdata_best/raw/main/kor.traineddata -o /tmp/kor.traineddata \
        && [ -s /tmp/kor.traineddata ] \
        && mv /tmp/kor.traineddata /usr/share/tesseract-ocr/5/tessdata/kor.traineddata \
        || rm -f /tmp/kor.traineddata || true) \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir pillow "psycopg[binary]"

WORKDIR /app

COPY backend ./backend
COPY static ./static
COPY run.py ./run.py

RUN mkdir -p /var/data

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import os, urllib.request; port = os.environ.get('PORT', '8080'); urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health', timeout=3)" || exit 1

CMD ["python3", "run.py", "--host", "0.0.0.0"]
