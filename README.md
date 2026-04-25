# MediaSqueeze

**Yerel ağda video sıkıştırma servisi.** Docker ile çalışır, ofisteki herkes tarayıcıdan dosyasını yükler, sunucuda native FFmpeg ile sıkıştırılır, indirir.

> Python · FastAPI · FFmpeg · Docker · Tek HTML frontend

## Özellikler

- 📤 **Sürükle-bırak yükleme** — desktop ve mobil tarayıcı
- 🎚 **3 hazır preset** — Yüksek kalite (CRF 20), Dengeli (CRF 23), Küçük (720p + CRF 28)
- 📊 **Canlı ilerleme** — yükleme + sıkıştırma yüzdesi, anlık dosya boyutu karşılaştırması
- ⚡ **Native FFmpeg** — WASM yerine cihazlı binary, 10-50× daha hızlı
- 🔁 **Paralel işler** — birden fazla kullanıcı eşzamanlı kullanabilir (CPU çekirdek sayısı kadar paralel ffmpeg)
- 🧹 **Otomatik temizlik** — bitmiş işler 1 saat sonra silinir
- 🔒 **Sunucu lokal** — yüklenen dosya container'ın geçici diskinde durur, asla 3. partilere gitmez

## Hızlı başlangıç (Docker Desktop)

```bash
docker compose up -d --build
```

Container başlar, `http://localhost:8000` üzerinden açın.

### Ofis ağındaki diğer cihazlardan erişmek için

Docker Desktop varsayılan olarak host'un tüm interface'lerine bağlanır (0.0.0.0:8000). Yerel IP'nizi öğrenin:

```bash
# Windows
ipconfig | findstr IPv4
# macOS / Linux
ifconfig | grep "inet "
```

Diyelim ki IP `192.168.1.42` çıktı. Ofisteki herkes:

```
http://192.168.1.42:8000
```

linkini tarayıcıda açar. Aynı LAN'da olmaları yeterli.

> **Windows güvenlik duvarı** ilk seferde "izin ver" diyebilir — onayla.

## Mimari

```
┌─────────────┐    POST /api/jobs    ┌──────────────┐
│  Tarayıcı   │ ───── multipart ───► │   FastAPI    │
│ (vanilla JS │                      │              │
│  + Tailwind)│ ◄─── poll  GET ───── │  + asyncio   │
│             │      JSON state      │  + semaphore │
└─────────────┘                      └──────┬───────┘
                                            │ subprocess
                                     ┌──────▼───────┐
                                     │   ffmpeg     │
                                     │ -progress    │
                                     │  pipe:1      │
                                     └──────┬───────┘
                                            │
                                     /data/outputs/<id>.mp4
                                            ▲
                  GET /api/jobs/{id}/download│
```

- **Job yaşam döngüsü:** `queued → running → done | failed`
- **İlerleme:** ffmpeg'in `-progress pipe:1` çıktısından `out_time_us` parse edilip toplam süreye bölünür → 0..1
- **Paralellik:** `asyncio.Semaphore(MAX_PARALLEL_JOBS)` ile sınırlı; varsayılan = `CPU/2`

## Dosya yapısı

```
MediaSqueeze/
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── app/
│   ├── main.py        # FastAPI: routes, lifespan, semaphore
│   ├── jobs.py        # JobStore, Job dataclass, GC döngüsü
│   ├── ffmpeg.py      # ffprobe + ffmpeg subprocess + progress parse
│   └── presets.py     # 3 hazır preset
└── static/
    ├── index.html     # tek sayfa, Tailwind CDN
    └── app.js         # XHR upload + polling
```

## API uçları

| metot | yol                          | açıklama                                                  |
|------:|------------------------------|-----------------------------------------------------------|
| GET   | `/`                          | tek sayfa frontend                                        |
| GET   | `/api/presets`               | preset listesi                                            |
| POST  | `/api/jobs?preset=balanced`  | multipart `file=` → `{id, status: queued, ...}`           |
| GET   | `/api/jobs/{id}`             | `{status, progress, inputSize, outputSize, savedPercent}` |
| GET   | `/api/jobs/{id}/download`    | tamamlanmış mp4 dosyasını indir                            |

## Sazlamalar (env)

| değişken            | varsayılan          | anlamı                                       |
|---------------------|---------------------|----------------------------------------------|
| `MEDIASQUEEZE_DATA` | `/data`             | geçici upload + output kök dizini            |
| `MAX_UPLOAD_BYTES`  | `5368709120` (5 GB) | yükleme boyut limiti                         |
| `MAX_PARALLEL_JOBS` | `CPU/2`             | aynı anda çalışan ffmpeg sayısı              |

## Yerel geliştirme (Docker'sız)

```bash
# ffmpeg yüklü olmalı: Windows için choco install ffmpeg, macOS brew install ffmpeg
python -m venv .venv
.venv\Scripts\activate     # Windows
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

`http://localhost:8000`

## Mümkün geliştirmeler

- Server-Sent Events (SSE) ile poll yerine push ilerleme
- HEVC (H.265) preset'i — daha küçük ama tarayıcı oynatma desteği daha sınırlı
- AV1 (libaom-av1 / libsvtav1) preset'i — yarı boyut, çok yavaş encode
- İş kuyruğunu Redis'e taşı (multi-worker / multi-host destekli)
- HTTP basic auth — ofis dışından erişim izolasyonu
- Toplu yükleme (drag-drop birden fazla dosya)
