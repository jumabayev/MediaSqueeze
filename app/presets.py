"""Sıkıştırma presetleri — FFmpeg argüman listeleri.

H.264 + AAC mp4 çıktı. CRF düştükçe kalite/dosya artar; preset hızı/sıkıştırma
verimini ayarlar. "Görsel olarak kayıpsız" eşik yaklaşık CRF 18-20.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Preset:
    key: str
    label: str
    description: str
    args: list[str]


PRESETS: dict[str, Preset] = {
    "high": Preset(
        key="high",
        label="Yüksek kalite",
        description="Görsel olarak kayıpsız (CRF 20). En az boyut tasarrufu.",
        args=[
            "-c:v", "libx264", "-preset", "slow", "-crf", "20",
            "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart",
        ],
    ),
    "balanced": Preset(
        key="balanced",
        label="Dengeli (önerilen)",
        description="Çok az farkla görünür kayıp (CRF 23). Ortalama %50-70 küçültür.",
        args=[
            "-c:v", "libx264", "-preset", "medium", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",
        ],
    ),
    "small": Preset(
        key="small",
        label="Küçük (paylaşım)",
        description="720p downscale + agresif (CRF 28). Mesajlaşma için en küçük.",
        args=[
            "-vf", "scale='if(gt(iw,1280),1280,iw)':-2",
            "-c:v", "libx264", "-preset", "medium", "-crf", "28",
            "-c:a", "aac", "-b:a", "96k",
            "-movflags", "+faststart",
        ],
    ),
}
