// MediaSqueeze frontend — vanilla JS, polling tabanlı.

const $ = (id) => document.getElementById(id);
const presetsEl = $('presets');
const drop = $('drop');
const fileInput = $('file');
const jobEl = $('job');
const jobName = $('job-name');
const jobStatus = $('job-status');
const jobBar = $('job-bar');
const jobPercent = $('job-percent');
const jobRate = $('job-rate');
const jobReset = $('job-reset');
const mBefore = $('m-before');
const mAfter = $('m-after');
const mSaved = $('m-saved');
const dlBtn = $('job-download');
const errBox = $('job-error');

let selectedPreset = 'balanced';
let currentJobId = null;
let pollTimer = null;
let uploadStartedAt = 0;

const STATUS_TR = {
  queued: 'Bekleniyor…',
  running: 'Sıkıştırılıyor…',
  done: 'Hazır ✓',
  failed: 'Hata',
};

function fmtBytes(b) {
  if (b == null) return '—';
  if (b < 1024) return `${b} B`;
  const u = ['KB', 'MB', 'GB'];
  let v = b / 1024;
  let i = 0;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(v >= 10 ? 0 : 1)} ${u[i]}`;
}

async function loadPresets() {
  const r = await fetch('/api/presets');
  const presets = await r.json();
  presetsEl.innerHTML = '';
  for (const p of presets) {
    const card = document.createElement('button');
    card.type = 'button';
    card.dataset.key = p.key;
    card.className = 'text-left p-3 rounded-xl border-2 transition bg-white hover:border-indigo-300';
    card.innerHTML = `
      <div class="font-semibold text-sm">${p.label}</div>
      <div class="text-xs text-slate-500 mt-1 leading-snug">${p.description}</div>
    `;
    card.addEventListener('click', () => {
      selectedPreset = p.key;
      paintPresets();
    });
    presetsEl.appendChild(card);
  }
  paintPresets();
}

function paintPresets() {
  for (const c of presetsEl.children) {
    const sel = c.dataset.key === selectedPreset;
    c.classList.toggle('border-indigo-500', sel);
    c.classList.toggle('bg-indigo-50', sel);
    c.classList.toggle('border-slate-200', !sel);
  }
}

// Drag & drop
['dragenter', 'dragover'].forEach(ev =>
  drop.addEventListener(ev, (e) => {
    e.preventDefault();
    drop.classList.add('border-indigo-500', 'bg-indigo-50/60');
  }));
['dragleave', 'drop'].forEach(ev =>
  drop.addEventListener(ev, (e) => {
    e.preventDefault();
    drop.classList.remove('border-indigo-500', 'bg-indigo-50/60');
  }));
drop.addEventListener('drop', (e) => {
  const f = e.dataTransfer?.files?.[0];
  if (f) startUpload(f);
});
fileInput.addEventListener('change', (e) => {
  const f = e.target.files?.[0];
  if (f) startUpload(f);
});

jobReset.addEventListener('click', resetUI);

function resetUI() {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = null;
  currentJobId = null;
  fileInput.value = '';
  jobEl.classList.add('hidden');
  dlBtn.classList.add('hidden');
  errBox.classList.add('hidden');
  jobBar.style.width = '0%';
}

async function startUpload(file) {
  resetUI();
  jobEl.classList.remove('hidden');
  jobName.textContent = file.name;
  jobStatus.textContent = 'Yükleniyor…';
  jobPercent.textContent = '%0';
  jobRate.textContent = '';
  mBefore.textContent = fmtBytes(file.size);
  mAfter.textContent = '—';
  mSaved.textContent = '—';
  uploadStartedAt = Date.now();

  const xhr = new XMLHttpRequest();
  xhr.open('POST', `/api/jobs?preset=${encodeURIComponent(selectedPreset)}`);
  xhr.upload.addEventListener('progress', (e) => {
    if (e.lengthComputable) {
      const pct = e.loaded / e.total;
      jobBar.style.width = `${(pct * 0.4 * 100).toFixed(0)}%`; // 0..40% upload
      jobPercent.textContent = `Yükleniyor %${(pct * 100).toFixed(0)}`;
      const elapsed = (Date.now() - uploadStartedAt) / 1000;
      if (elapsed > 0.5) {
        const rate = e.loaded / elapsed;
        jobRate.textContent = `${fmtBytes(rate)}/s`;
      }
    }
  });
  xhr.addEventListener('load', () => {
    if (xhr.status >= 200 && xhr.status < 300) {
      const data = JSON.parse(xhr.responseText);
      currentJobId = data.id;
      jobStatus.textContent = STATUS_TR.queued;
      pollTimer = setInterval(pollJob, 800);
    } else {
      showError(`Yükleme başarısız (HTTP ${xhr.status}): ${xhr.responseText}`);
    }
  });
  xhr.addEventListener('error', () => showError('Ağ hatası: yükleme tamamlanmadı'));
  const form = new FormData();
  form.append('file', file);
  xhr.send(form);
}

async function pollJob() {
  if (!currentJobId) return;
  try {
    const r = await fetch(`/api/jobs/${currentJobId}`);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const j = await r.json();
    renderJob(j);
    if (j.status === 'done' || j.status === 'failed') {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  } catch (e) {
    // Hata olursa bir sonraki tick'te tekrar dene; üst üste 5 fail olursa durdur.
    pollErrors = (pollErrors || 0) + 1;
    if (pollErrors > 5) {
      clearInterval(pollTimer);
      pollTimer = null;
      showError('Sunucuyla bağlantı kayboldu');
    }
  }
}

let pollErrors = 0;

function renderJob(j) {
  pollErrors = 0;
  jobStatus.textContent = STATUS_TR[j.status] || j.status;
  // Upload 0..40, sıkıştırma 40..100
  const percent = j.status === 'done'
    ? 100
    : 40 + j.progress * 60;
  jobBar.style.width = `${percent.toFixed(1)}%`;
  jobPercent.textContent = `%${percent.toFixed(0)}`;

  if (j.inputSize) mBefore.textContent = fmtBytes(j.inputSize);
  if (j.outputSize) mAfter.textContent = fmtBytes(j.outputSize);
  if (j.savedPercent != null) mSaved.textContent = `−%${j.savedPercent}`;

  if (j.status === 'done') {
    dlBtn.href = `/api/jobs/${j.id}/download`;
    dlBtn.classList.remove('hidden');
    jobBar.classList.replace('bg-indigo-500', 'bg-emerald-500');
  }
  if (j.status === 'failed') {
    showError(j.error || 'Bilinmeyen hata');
  }
}

function showError(msg) {
  errBox.textContent = `⚠ ${msg}`;
  errBox.classList.remove('hidden');
  jobBar.classList.replace('bg-indigo-500', 'bg-red-500');
}

loadPresets();
