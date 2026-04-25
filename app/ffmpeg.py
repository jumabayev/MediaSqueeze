"""FFmpeg subprocess sarmalayıcısı + ilerleme takibi.

`ffmpeg -progress pipe:1` çıktısını parse ederek mikro saniye cinsinden
geçen süreyi alıp toplam süreye böler → 0..1 ilerleme.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import AsyncIterator


async def probe_duration_seconds(path: Path) -> float | None:
    """ffprobe ile videonun toplam süresini saniye cinsinden bul."""
    proc = await asyncio.create_subprocess_exec(
        "ffprobe",
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        str(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, _ = await proc.communicate()
    if proc.returncode != 0:
        return None
    try:
        data = json.loads(out)
        return float(data["format"]["duration"])
    except (KeyError, ValueError, json.JSONDecodeError):
        return None


async def run_compress(
    input_path: Path,
    output_path: Path,
    args: list[str],
    duration_seconds: float | None,
) -> AsyncIterator[float]:
    """FFmpeg'i çalıştır, her ilerleme bloğunda 0..1 yield et.

    Sonunda son değer (1.0) gönderilir. Hata olursa exception fırlatılır.
    """
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel", "error",
        "-i", str(input_path),
        *args,
        "-progress", "pipe:1",
        "-nostats",
        str(output_path),
    ]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    assert proc.stdout is not None
    out_time_us_re = re.compile(rb"^out_time_us=(\d+)\s*$")

    last_progress = 0.0
    async for raw_line in proc.stdout:
        line = raw_line.strip()
        m = out_time_us_re.match(line)
        if m and duration_seconds and duration_seconds > 0:
            elapsed = int(m.group(1)) / 1_000_000  # us → s
            p = min(elapsed / duration_seconds, 0.999)
            if p > last_progress + 0.005:
                last_progress = p
                yield p
        elif line == b"progress=end":
            yield 1.0

    rc = await proc.wait()
    if rc != 0:
        err = await proc.stderr.read() if proc.stderr else b""
        raise RuntimeError(
            f"ffmpeg çıkış {rc}: {err.decode(errors='replace')[:500]}"
        )
    if last_progress < 1.0:
        yield 1.0
