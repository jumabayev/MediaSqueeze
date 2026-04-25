"""İş kuyruğu — bellekte basit dict, otomatik temizleme."""
from __future__ import annotations

import asyncio
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

JobStatus = Literal["queued", "running", "done", "failed"]


@dataclass
class Job:
    id: str
    preset: str
    original_name: str
    input_path: Path
    output_path: Path
    status: JobStatus = "queued"
    progress: float = 0.0
    input_size: int = 0
    output_size: int = 0
    error: str | None = None
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "preset": self.preset,
            "originalName": self.original_name,
            "status": self.status,
            "progress": round(self.progress, 4),
            "inputSize": self.input_size,
            "outputSize": self.output_size,
            "savedPercent": (
                round((1 - self.output_size / self.input_size) * 100, 1)
                if self.input_size and self.output_size
                else None
            ),
            "error": self.error,
            "createdAt": self.created_at,
            "finishedAt": self.finished_at,
        }


class JobStore:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.uploads = base_dir / "uploads"
        self.outputs = base_dir / "outputs"
        self.uploads.mkdir(parents=True, exist_ok=True)
        self.outputs.mkdir(parents=True, exist_ok=True)
        self._jobs: dict[str, Job] = {}
        self._lock = asyncio.Lock()

    async def create(self, original_name: str, preset: str) -> Job:
        async with self._lock:
            job_id = uuid.uuid4().hex[:12]
            input_path = self.uploads / f"{job_id}-{_safe_name(original_name)}"
            output_path = self.outputs / f"{job_id}-compressed.mp4"
            job = Job(
                id=job_id,
                preset=preset,
                original_name=original_name,
                input_path=input_path,
                output_path=output_path,
            )
            self._jobs[job_id] = job
            return job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    async def remove(self, job_id: str) -> None:
        async with self._lock:
            job = self._jobs.pop(job_id, None)
        if job:
            for p in (job.input_path, job.output_path):
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass

    async def gc_loop(self, max_age_seconds: int = 3600, every: int = 300) -> None:
        """Eski (1 saatten yaşlı) işleri temizleyen arka plan görevi."""
        while True:
            await asyncio.sleep(every)
            now = time.time()
            stale = [
                jid for jid, j in list(self._jobs.items())
                if j.status in ("done", "failed")
                and j.finished_at
                and now - j.finished_at > max_age_seconds
            ]
            for jid in stale:
                await self.remove(jid)

    def reset(self) -> None:
        """Başlatmada uploads/outputs dizinlerini boşalt — eski geçici dosyalar
        container yeniden başlasa da silinmiş olsun."""
        for d in (self.uploads, self.outputs):
            for p in d.glob("*"):
                try:
                    if p.is_file():
                        p.unlink()
                    elif p.is_dir():
                        shutil.rmtree(p)
                except OSError:
                    pass


import re as _re


def _safe_name(name: str) -> str:
    """Yol enjeksiyonunu engellemek için temizle."""
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = _re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return name[:120] or "video"
