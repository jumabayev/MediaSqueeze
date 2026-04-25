# MediaSqueeze — FastAPI + native FFmpeg
FROM python:3.12-slim

# ffmpeg + ffprobe, tek apt ile.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY static ./static

# Geçici upload/output kök dizini
ENV MEDIASQUEEZE_DATA=/data
RUN mkdir -p /data

EXPOSE 8000

# Tek worker — birden fazla worker olunca in-memory job state paylaşılmaz.
# Paralel iş sayısı asyncio semaphore ile kontrol ediliyor (MAX_PARALLEL_JOBS).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
