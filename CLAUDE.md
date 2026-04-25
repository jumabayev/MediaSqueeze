# CLAUDE.md

Claude Code ile MediaSqueeze repo'sunda çalışırken bu dosyayı önce okuyun.

## Tek satırda

Docker ile çalışan yerel-ağ video sıkıştırma servisi. Tarayıcıdan dosya yüklenir, sunucuda native FFmpeg sıkıştırır, kullanıcı indirir.

## Esas kararlar ve neden

- **Sunucu-tabanlı (browser FFmpeg.wasm değil)** — kullanıcı "ofis ağında paylaşacağım, Docker Desktop'tan" dedi. Native FFmpeg WASM'den 10-50× hızlı, 5 GB dosyayı kaldırır. Browser tarafı sadece UI.
- **FastAPI + asyncio + tek worker** — in-memory `JobStore` paylaşılsın diye `--workers 1`. Birden fazla worker olsa job state paylaşılmazdı (Redis gerekirdi). Tek worker üzerinde `asyncio.create_task` ile paralel ffmpeg subprocess'leri.
- **`asyncio.Semaphore(MAX_PARALLEL_JOBS)`** — eşzamanlı ffmpeg sayısını CPU çekirdek sayısı/2'ye sınırlar. 100 kullanıcı aynı anda upload etse bile sunucu çakılmaz; sıraya girer.
- **Üç preset, daha fazla değil** — kullanıcı kafa karışıklığı yaşamasın. CRF 20/23/28 + 720p downscale küçük preset'inde.
- **Polling, SSE değil** — sadelik. 800 ms interval; ofis ağında bu yük önemsiz.
- **In-memory job state, kalıcı değil** — container restart = işler unutulur. Volume sadece `/data` (uploads/outputs) için, restart'ta `JobStore.reset()` o dizinleri de boşaltır. Ofis-içi geçici servis için doğru tradeoff.
- **`ffmpeg -progress pipe:1`** — stderr'i parse etmek yerine. Daha temiz, satır satır KEY=VALUE çıktı verir.
- **Upload streaming** — `python-multipart` zaten SpooledTemporaryFile kullanır, biz kendi 1 MB chunk loop'umuzla diske yazıyoruz ki boyut limitini parça parça doğrulayalım.
- **Tek HTML + vanilla JS, Tailwind CDN** — build adımı yok, npm yok. Düzenleyip refresh.
- **`-movflags +faststart`** — moov atom dosyanın başına alınır → indirilen mp4 anında oynamaya başlar (web/mobile preview'lar için).

## Akış (request lifecycle)

```
Browser dosya seçer
  ↓ XHR multipart POST /api/jobs?preset=X
  ↓ FastAPI input streamini /data/uploads/<id>-<name> 'e yazar
  ↓ MAX_UPLOAD_BYTES geçilirse 413 + dosya silinir
  ↓ asyncio.create_task(_run_job(id)) — background, response 202 döner
Browser polling /api/jobs/<id> (800 ms)
  ↓ Server: ffprobe ile süre alır → semaphore acquire → ffmpeg subprocess
  ↓        out_time_us çıktısı parse → job.progress = 0..1
  ↓        bitince job.status = "done", input dosyası silinir
Browser status === "done" → GET /api/jobs/<id>/download → FileResponse
GC döngüsü her 5 dk: 1 saatten yaşlı done/failed işleri siler
```

## Dosya yapısı

| yol                    | borjy                                                     |
|------------------------|-----------------------------------------------------------|
| `app/main.py`          | FastAPI rotalar, lifespan, semaphore, _run_job            |
| `app/jobs.py`          | `Job` dataclass + `JobStore` (in-memory dict + GC)        |
| `app/ffmpeg.py`        | `probe_duration_seconds`, `run_compress` (async iterator) |
| `app/presets.py`       | 3 preset, FFmpeg arg listeleri                            |
| `static/index.html`    | tek sayfa, Tailwind CDN                                   |
| `static/app.js`        | drag-drop, XHR upload, polling, render                    |
| `Dockerfile`           | python:3.12-slim + apt ffmpeg + uvicorn                   |
| `docker-compose.yml`   | tek servis, named volume, env vars                        |

## Komutlar

```bash
docker compose up -d --build      # ofis dağıtımı
docker compose logs -f             # log takip
docker compose down                # durdur
docker compose down -v             # durdur + geçici dosyaları sil

# Yerel geliştirme (Docker'sız, ffmpeg yüklü olmalı)
uvicorn app.main:app --reload --port 8000
```

## Seresap edilmesi gereken yerler

- **`--workers 1` zorunlu** — JobStore in-memory; multi-worker olursa POST'u alan worker ile poll'u alan worker farklı olabilir, "iş bulunamadı" döner. Çoklu worker isteniyorsa Redis'e taşı.
- **5 GB upload limiti** — `MAX_UPLOAD_BYTES` env'iyle değiştirilir. Dikkat: çok artırırsan OOM riski (input geçici diske yazılır, ama disk doluluğu).
- **`asyncio.create_task` referansı tutulmuyor** — task biter bitmez GC'lenir; `_run_job` kendi try/except ile job state'i yazıyor, sızıntı yok. Test ortamında pytest-asyncio uyarı verebilir.
- **iOS Safari upload progress** — XMLHttpRequest upload progress event iOS'ta kısmi destek; %0'da takılı kalabilir, görsel yanıltıcı olabilir. Backend doğru çalışır.
- **Disk doluluğu** — 1 saatlik GC süresi içinde paralel 100 büyük dosya gelirse `/data` dolar. Volume kullanılırsa host'taki disk dolar. CLI ile manuel `docker exec mediasqueeze rm -rf /data/uploads/* /data/outputs/*` ile temizlenebilir.
- **Subprocess FFmpeg sürümü** — Debian slim'in apt ffmpeg sürümü (~6.x) kullanılır. AV1 (`libsvtav1`) preset'i istenirse Dockerfile'da custom build veya `linuxserver/ffmpeg` base'e geç.
- **`-progress` çıktı satır sonu** — Linux LF; Windows CRLF olsaydı regex'i kıracaktı. `\s*$` ile ayraç esnek.
- **`_compress_semaphore` upload sırasında değil, sadece ffmpeg adımında acquire** — kullanıcının yüklemesi sıraya girmesin diye. 50 kişi yükleyebilir, ama sadece N tanesi aynı anda encode olur.

## Stil

- Türkçe yorumlar, Türkçe UI metinleri.
- `flutter analyze` benzeri otomatik kontrol burada `python -c "import ast"` ile sintaks-kontrol; PR'dan önce hızlı çalıştırma.
- Yeni preset eklerken `app/presets.py`'ye dataclass ekle, frontend otomatik alır (presets endpoint'inden çekiyor).
- Yeni route ekleneceği zaman, `/api/...` prefix'iyle ekle ki StaticFiles mount catch-all'u yememesi.

## Yayın akışı

1. Kod değişikliği commit + `git push`
2. Sunucuda `git pull && docker compose up -d --build`
3. Browser'da hard-refresh (Ctrl+Shift+R) — cache'lenen index.html/app.js yenilensin

Bu proje APK üretmiyor — web servisi olarak çalışıyor, "release" kavramı git tag + sunucuda pull cycle'a indirgenir.

## Açık iyileştirmeler

- SSE ile push progress (poll yerine)
- HEVC / AV1 preset'leri
- Toplu yükleme (drag birden fazla dosya)
- Basit auth (HTTP basic) — ofis dışına açılmak istenirse
- Job geçmişi (browser localStorage) — kullanıcı önceki indirmelerini görsün
- Resim/audio sıkıştırma desteği (genişlet, sadece video değil)
