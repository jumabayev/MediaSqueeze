"""MediaSqueeze FastAPI uygulaması.

Akış:
  POST /api/jobs?preset=balanced  (multipart file)  → {id, ...}
  Arka planda ffmpeg çalışır, ilerleme job state'ine yazılır.
  GET  /api/jobs/{id}        → job durumu (poll-able)
  GET  /api/jobs/{id}/download → bitmiş dosyayı indir
  GET  /api/presets          → preset metadata
  GET  /                     → static index.html
"""
from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import (
    FastAPI,
    File,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .ffmpeg import probe_duration_seconds, run_compress
from .jobs import JobStore
from .presets import PRESETS

DATA_DIR = Path(os.environ.get("MEDIASQUEEZE_DATA", "/data")).resolve()
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", 5 * 1024 * 1024 * 1024))  # 5 GB
# CPU çekirdek sayısına göre paralel ffmpeg sınırı.
MAX_PARALLEL = int(os.environ.get("MAX_PARALLEL_JOBS", max(1, (os.cpu_count() or 2) // 2)))

store = JobStore(DATA_DIR)
_compress_semaphore = asyncio.Semaphore(MAX_PARALLEL)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Eski geçici dosyaları temizle, GC döngüsünü başlat.
    store.reset()
    gc_task = asyncio.create_task(store.gc_loop())
    try:
        yield
    finally:
        gc_task.cancel()


app = FastAPI(title="MediaSqueeze", lifespan=lifespan)


@app.get("/api/presets")
async def get_presets():
    return [
        {
            "key": p.key,
            "label": p.label,
            "description": p.description,
        }
        for p in PRESETS.values()
    ]


@app.post("/api/jobs")
async def create_job(
    file: UploadFile = File(...),
    preset: str = Query("balanced"),
):
    if preset not in PRESETS:
        raise HTTPException(400, f"Bilinmeyen preset: {preset}")
    if not file.filename:
        raise HTTPException(400, "Dosya adı yok")

    job = await store.create(file.filename, preset)

    # Upload'ı diske yaz, boyut limitini parça parça doğrula.
    written = 0
    with job.input_path.open("wb") as fh:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            written += len(chunk)
            if written > MAX_UPLOAD_BYTES:
                fh.close()
                await store.remove(job.id)
                raise HTTPException(413, "Dosya boyut limitini aştı")
            fh.write(chunk)
    job.input_size = written

    # Bağımsız task — response gönderildikten sonra ffmpeg paralel çalışır.
    asyncio.create_task(_run_job(job.id))
    return JSONResponse(job.to_dict(), status_code=202)


async def _run_job(job_id: str) -> None:
    job = store.get(job_id)
    if job is None:
        return
    args = PRESETS[job.preset].args
    duration = await probe_duration_seconds(job.input_path)
    async with _compress_semaphore:
        job.status = "running"
        try:
            async for p in run_compress(
                job.input_path, job.output_path, args, duration
            ):
                job.progress = p
            job.output_size = job.output_path.stat().st_size
            job.status = "done"
        except Exception as e:
            job.status = "failed"
            job.error = str(e)[:500]
        finally:
            import time
            job.finished_at = time.time()
            # Kaynak kazanımı için input dosyasını sil — output'u kullanıcı indirecek.
            try:
                job.input_path.unlink(missing_ok=True)
            except OSError:
                pass


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str):
    job = store.get(job_id)
    if job is None:
        raise HTTPException(404, "İş bulunamadı")
    return job.to_dict()


@app.get("/api/jobs/{job_id}/download")
async def download_job(job_id: str):
    job = store.get(job_id)
    if job is None or job.status != "done":
        raise HTTPException(404, "Hazır dosya yok")
    if not job.output_path.exists():
        raise HTTPException(410, "Dosya artık mevcut değil")
    safe = _safe_download_name(job.original_name)
    return FileResponse(
        job.output_path,
        media_type="video/mp4",
        filename=safe,
    )


def _safe_download_name(original: str) -> str:
    base = original.rsplit(".", 1)[0] or "video"
    return f"{base}.mp4"


# Statik frontend (en altta — /api/* öncelikli olsun).
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
