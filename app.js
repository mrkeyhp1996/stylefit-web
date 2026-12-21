/**
 * STYLEFIT MUSIC SYNC - APP CONTROLLER
 * Orchestrates UI, Web Audio Preview, Waveform Canvas, and Export Pipeline
 */

// Application State
const state = {
  fileGoc: null,
  fileNhay: null,
  urlGocAudio: null,
  urlNhayVideo: null,
  bufferGoc: null,
  bufferNhay: null,
  autoOffsetMs: 0,
  currentOffsetMs: 0,
  confidence: 0,
  gocWave: null,
  nhayWave: null,
  isPlaying: false,
  audioSourceNode: null,
  audioGainGoc: null,
  audioGainNhay: null,
  syncEngine: new StyleFitSyncEngine(),
  exportBlob: null,
  sessionId: null,
  danceDuration: 0,
  originalDuration: 0,
  trimStartSec: 0,
  trimEndSec: 0,
  resolutionMode: 'tiktok_1080p',
  manualOrientationMode: 'auto',
  zoomEnabled: false,
  zoomSpeed: 20,
  zoomRange: 20,
  trimPreviewTimer: null,
  previewAudioTimeout: null,
  backgroundUploadPromise: null,
  hasSynced: false,
  isAnalyzing: false,
  isExporting: false,
  isHeadphonesMode: false,
  analysisGeneration: 0,
  backgroundUploadDone: false
};

// DOM Elements
const el = {
  inAppBanner: document.getElementById('inAppBanner'),
  step1: document.getElementById('step1'),
  step2: document.getElementById('step2'),
  step3: document.getElementById('step3'),
  stepNav1: document.getElementById('stepNavItem1'),
  stepNav2: document.getElementById('stepNavItem2'),
  stepNav3: document.getElementById('stepNavItem3'),
  
  dropGoc: document.getElementById('dropGoc'),
  dropNhay: document.getElementById('dropNhay'),
  inputGoc: document.getElementById('inputGoc'),
  inputNhay: document.getElementById('inputNhay'),
  inputNhayFile: document.getElementById('inputNhayFile'),
  fileErrorGoc: document.getElementById('fileErrorGoc'),
  fileErrorNhay: document.getElementById('fileErrorNhay'),
  dropContentGoc: document.getElementById('dropContentGoc'),
  dropContentNhay: document.getElementById('dropContentNhay'),
  previewGoc: document.getElementById('previewGoc'),
  previewNhay: document.getElementById('previewNhay'),
  fileNameGoc: document.getElementById('fileNameGoc'),
  fileNameNhay: document.getElementById('fileNameNhay'),
  fileMetaGoc: document.getElementById('fileMetaGoc'),
  fileMetaNhay: document.getElementById('fileMetaNhay'),
  btnStartAnalysis: document.getElementById('btnStartAnalysis'),

  statusIcon: document.getElementById('statusIcon'),
  statusTitle: document.getElementById('statusTitle'),
  statusDesc: document.getElementById('statusDesc'),
  confidenceBadge: document.getElementById('confidenceBadge'),
  uploadProgressWrap: document.getElementById('uploadProgressWrap'),
  uploadProgressBar: document.getElementById('uploadProgressBar'),

  waveformCanvas: document.getElementById('waveformCanvas'),
  playhead: document.getElementById('playhead'),
  offsetInput: document.getElementById('offsetInput'),

  previewVideo: document.getElementById('previewVideo'),
  previewAudioGoc: document.getElementById('previewAudioGoc'),
  btnOverlayPlay: document.getElementById('btnOverlayPlay'),
  btnPlayPause: document.getElementById('btnPlayPause'),
  playIcon: document.getElementById('playIcon'),
  playText: document.getElementById('playText'),
  currentTimeText: document.getElementById('currentTimeText'),
  durationTimeText: document.getElementById('durationTimeText'),
  musicVolume: document.getElementById('musicVolume'),
  roomVolume: document.getElementById('roomVolume'),
  musicVolText: document.getElementById('musicVolText'),
  roomVolText: document.getElementById('roomVolText'),

  // Headphones Mode & Visual Beat 1 elements
  headphonesBanner: document.getElementById('headphonesBanner'),
  videoScrubber: document.getElementById('videoScrubber'),
  scrubberTimeText: document.getElementById('scrubberTimeText'),
  btnSetBeat1: document.getElementById('btnSetBeat1'),

  // Trimming Card elements
  trimCard: document.getElementById('trimCard'),
  trimStartToggle: document.getElementById('trimStartToggle'),
  trimStartHint: document.getElementById('trimStartHint'),
  trimStartControls: document.getElementById('trimStartControls'),
  trimStartInput: document.getElementById('trimStartInput'),
  trimEndToggle: document.getElementById('trimEndToggle'),
  trimEndHint: document.getElementById('trimEndHint'),
  trimEndControls: document.getElementById('trimEndControls'),
  trimEndInput: document.getElementById('trimEndInput'),
  trimSummaryTitle: document.getElementById('trimSummaryTitle'),
  trimSummaryDur: document.getElementById('trimSummaryDur'),
  trimSummaryBadges: document.getElementById('trimSummaryBadges'),

  // Camera Dynamic Zoom elements (CapCut Pro 💎 Style)
  zoomCard: document.getElementById('zoomCard'),
  zoomToggle: document.getElementById('zoomToggle'),
  zoomBody: document.getElementById('zoomBody'),
  zoomSpeedInput: document.getElementById('zoomSpeedInput'),
  zoomRangeInput: document.getElementById('zoomRangeInput'),
  zoomSpeedVal: document.getElementById('zoomSpeedVal'),
  zoomRangeVal: document.getElementById('zoomRangeVal'),

  // Resolution mode elements
  resCardTiktok: document.getElementById('resCardTiktok'),
  resCardOriginal: document.getElementById('resCardOriginal'),
  detectedVideoBadge: document.getElementById('detectedVideoBadge'),
  resTitleOriginal: document.getElementById('resTitleOriginal'),
  resDescOriginal: document.getElementById('resDescOriginal'),
  badgeOriginalMaster: document.getElementById('badgeOriginalMaster'),

  // Step 3 Export elements
  exportProgressBox: document.getElementById('exportProgressBox'),
  exportResultBox: document.getElementById('exportResultBox'),
  exportStatusTitle: document.getElementById('exportStatusTitle'),
  exportStatusDesc: document.getElementById('exportStatusDesc'),
  exportSpinner: document.getElementById('exportSpinner'),
  exportRetry: document.getElementById('exportRetry'),
  progressBarFill: document.getElementById('progressBarFill'),
  progressPctText: document.getElementById('progressPctText'),
  finalVideo: document.getElementById('finalVideo'),
  btnDownload: document.getElementById('btnDownload'),
  downloadBtnText: document.getElementById('downloadBtnText'),
  linkDirectDownload: document.getElementById('linkDirectDownload'),
  btnShare: document.getElementById('btnShare'),

  // Live upload stats elements
  uploadStatsRow: document.getElementById('uploadStatsRow'),
  uploadSpeedText: document.getElementById('uploadSpeedText'),
  uploadMbText: document.getElementById('uploadMbText'),
  uploadEtaText: document.getElementById('uploadEtaText'),
  bgSyncBadge: document.getElementById('bgSyncBadge'),
  bgSyncText: document.getElementById('bgSyncText')
};

// ==========================================
// 1. INITIALIZATION & IN-APP DETECTION
// ==========================================
document.addEventListener('DOMContentLoaded', () => {
  checkInAppBrowser();
  setupDragAndDrop();
  setupFileInputs();
  initCanvasResize();
});

function isInAppBrowser() {
  const ua = (typeof navigator !== 'undefined' && (navigator.userAgent || navigator.vendor)) || (typeof window !== 'undefined' && window.opera) || '';
  const search = (typeof window !== 'undefined' && window.location && window.location.search) || '';
  return /TikTok|musical_ly|FBAN|FBAV|Instagram|Zalo|Line|ZaloTheme/i.test(ua) || /[?&](zarsrc|utm_source=zalo)/i.test(search);
}

function checkInAppBrowser() {
  if (isInAppBrowser() && el.inAppBanner) {
    el.inAppBanner.classList.remove('hidden');
  }
}

async function copyCurrentUrlForBrowser(btn) {
  const url = (window.location && window.location.origin ? window.location.origin : 'https://stylefit.vn') + '/#ghep-nhac';
  let copied = false;
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(url);
      copied = true;
    }
  } catch (e) {}
  if (!copied) {
    try {
      const ta = document.createElement('textarea');
      ta.value = url;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      copied = document.execCommand('copy');
      document.body.removeChild(ta);
    } catch (e) {}
  }
  if (btn) {
    const orig = btn.textContent;
    btn.textContent = copied ? '✅ Đã copy! Dán vào Chrome/Safari' : url;
    setTimeout(() => { btn.textContent = orig; }, 3500);
  }
}

function closeInAppBanner() {
  const b = el.inAppBanner || document.getElementById('inAppBanner');
  if (b) b.classList.add('hidden');
}

// ==========================================
// 2. FILE HANDLING & DRAG-AND-DROP
// ==========================================
function setupDragAndDrop() {
  ['Goc', 'Nhay'].forEach(type => {
    const dropZone = el['drop' + type];
    const fileInput = el['input' + type];

    ['dragenter', 'dragover'].forEach(name => {
      dropZone.addEventListener(name, (e) => {
        e.preventDefault();
        dropZone.classList.add('dragover');
      });
    });

    ['dragleave', 'drop'].forEach(name => {
      dropZone.addEventListener(name, (e) => {
        e.preventDefault();
        dropZone.classList.remove('dragover');
      });
    });

    dropZone.addEventListener('drop', (e) => {
      const files = e.dataTransfer.files;
      if (files && files.length > 0) {
        handleFileSelect(type, files[0]);
      }
    });
  });
}

function bindFileInput(inputEl, type) {
  if (!inputEl) return;
  inputEl.addEventListener('change', (e) => {
    const file = e.target.files && e.target.files[0];
    e.target.value = '';
    if (file) handleFileSelect(type, file);
  });
}

function setupFileInputs() {
  bindFileInput(el.inputGoc, 'Goc');
  bindFileInput(el.inputNhay, 'Nhay');
  bindFileInput(el.inputNhayFile, 'Nhay');
}

function showCardFileError(type, msg) {
  const errEl = el['fileError' + type];
  if (!errEl) {
    alert(msg);
    return;
  }
  errEl.textContent = msg;
  errEl.classList.remove('hidden');
}

function clearCardFileError(type) {
  const errEl = el['fileError' + type];
  if (errEl) {
    errEl.textContent = '';
    errEl.classList.add('hidden');
  }
}

function changeFile(type, event) {
  event.stopPropagation();
  el['input' + type].click();
}

function formatBytes(bytes) {
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
}

function formatSeconds(secs) {
  const m = Math.floor(secs / 60);
  const s = Math.floor(secs % 60);
  return `${m < 10 ? '0' : ''}${m}:${s < 10 ? '0' : ''}${s}`;
}

async function handleFileSelect(type, file) {
  clearCardFileError(type);
  if (!file) return;
  if (state.isAnalyzing || state.isExporting) {
    alert('Đang xử lý tệp. Hãy chờ hoàn tất trước khi đổi tệp.');
    return;
  }
  if (file.size === 0) {
    showCardFileError(type, '⚠️ Không đọc được dữ liệu video (0 bytes). Video có thể đang nằm trên iCloud / Google Photos hoặc bị trình duyệt trong Zalo chặn. Hãy lưu video về bộ nhớ máy, hoặc mở stylefit.vn bằng Chrome / Safari rồi thử lại!');
    return;
  }
  if (type === 'Nhay') {
    const ftype = (file.type || '').toLowerCase();
    const fname = (file.name || '').toLowerCase();
    const isImage = /^image\//i.test(ftype) || /\.(jpe?g|png|gif|webp|heic|heif|bmp)$/i.test(fname);
    const isPureAudio = /^audio\//i.test(ftype) || (/\.(mp3|wav|m4a|aac|flac|ogg)$/i.test(fname) && !ftype.startsWith('video/'));
    if (isImage || isPureAudio) {
      showCardFileError('Nhay', '⚠️ Vui lòng chọn tệp VIDEO quay bài nhảy (MP4, MOV...), không chọn ảnh hoặc file nhạc MP3.');
      return;
    }
  }
  stopPreview();
  state.analysisGeneration++;
  state.sessionId = null;
  state.backgroundUploadDone = false;
  state.hasSynced = false;
  state.isHeadphonesMode = false;
  state.autoOffsetMs = state.currentOffsetMs = 0;
  state.gocWave = state.nhayWave = null;
  if (type === 'Goc') { state.bufferGoc = null; state.originalDuration = 0; }
  else { state.danceDuration = 0; state.videoMeta = null; }
  state['file' + type] = file;
  
  el['fileName' + type].textContent = file.name;
  el['dropContent' + type].classList.add('hidden');
  el['preview' + type].classList.remove('hidden');

  if (type === 'Nhay') {
    // Dance video: Use native HTML5 video element with hardware GPU acceleration.
    // NEVER decode giant video files via Web Audio API in browser to prevent memory freeze/hang.
    if (state.urlNhayVideo) URL.revokeObjectURL(state.urlNhayVideo);
    state.urlNhayVideo = null;
    try {
      state.urlNhayVideo = URL.createObjectURL(file);
    } catch (e) {
      console.warn('URL.createObjectURL(Nhay) warning:', e);
    }
    const mb = (file.size / (1024 * 1024)).toFixed(1);
    el.fileMetaNhay.textContent = `Video sẵn sàng · ${mb} MB`;

    if (el.previewVideo && state.urlNhayVideo) {
      el.previewVideo.preload = 'metadata';
      const skipEagerPreview = isInAppBrowser() && file.size > 120 * 1024 * 1024;
      if (!skipEagerPreview) {
        el.previewVideo.src = state.urlNhayVideo;
        el.previewVideo.onloadedmetadata = () => {
          state.danceDuration = el.previewVideo.duration;
          el.fileMetaNhay.textContent = `${formatSeconds(el.previewVideo.duration)} · ${formatBytes(file.size)}`;
          applyVideoOrientation();
        };
        el.previewVideo.onerror = () => {
          console.warn('previewVideo metadata load warning in browser; server-side FFprobe will still process upload.');
        };
      }
    }
  } else {
    // Original music source
    if (state.urlGocAudio) URL.revokeObjectURL(state.urlGocAudio);
    state.urlGocAudio = null;
    try {
      state.urlGocAudio = URL.createObjectURL(file);
    } catch (e) {
      console.warn('URL.createObjectURL(Goc) warning:', e);
    }
    if (el.previewAudioGoc && state.urlGocAudio) el.previewAudioGoc.src = state.urlGocAudio;
    el.fileMetaGoc.textContent = `Âm thanh sẵn sàng · ${formatBytes(file.size)}`;

    // Try background decode only for small music files (< 35MB) to enable precise WebAudio preview
    if (file.size <= 35 * 1024 * 1024) {
      state.syncEngine.decodeFile(file).then(buffer => {
        if (state.fileGoc !== file) return;
        state.bufferGoc = buffer;
        state.originalDuration = buffer.duration;
        el.fileMetaGoc.textContent = `${formatSeconds(buffer.duration)} · ${formatBytes(file.size)}`;
      }).catch(err => {
        console.warn('WebAudio decode goc warning (HTML5 audio fallback will be used):', err);
      });
    }
  }

  // Check if both files ready -> Auto start analysis
  if (state.fileGoc && state.fileNhay) {
    el.btnStartAnalysis.disabled = false;
    el.btnStartAnalysis.innerHTML = '<span class="btn-icon">⚡</span><span>Đang Tự Động Phân Tích...</span>';
    const generation = state.analysisGeneration;
    setTimeout(() => {
      if (generation === state.analysisGeneration) startAnalysis();
    }, 400);
  }
}
window.handleFileSelect = handleFileSelect;

// ==========================================
// 2.5. ROBUST RESUMABLE CHUNKED UPLOAD (3MB)
// ==========================================
// 3MB chunks: Hoàn toàn miễn nhiễm với rớt mạng 4G, không bao giờ bị Cloudflare timeout!
const CHUNK_SIZE = 3 * 1024 * 1024; 

async function getUploadedChunks(sessionId, fileType) {
  try {
    const res = await fetch(`/api/upload_status?sessionId=${sessionId}&fileType=${fileType}`);
    if (res.ok) {
      const data = await res.json();
      return data;
    }
  } catch (e) {}
  return { completed: false, uploadedChunks: [] };
}

async function uploadFileInChunks(file, fileType, sessionId, onProgress, targetIndices = null) {
  const totalSize = file.size;
  const totalChunks = Math.max(1, Math.ceil(totalSize / CHUNK_SIZE));

  let chunksToUpload = [];
  if (Array.isArray(targetIndices)) {
    chunksToUpload = [...new Set(targetIndices.filter(i => i >= 0 && i < totalChunks))];
  } else if (typeof targetIndices === 'number' && targetIndices > 0) {
    for (let i = 0; i < Math.min(targetIndices, totalChunks); i++) chunksToUpload.push(i);
  } else {
    for (let i = 0; i < totalChunks; i++) chunksToUpload.push(i);
  }
  const targetChunksCount = chunksToUpload.length;

  // Check already uploaded chunks on server to support instant resume
  const status = await getUploadedChunks(sessionId, fileType);
  if (status.completed && (targetIndices === null || targetChunksCount === totalChunks)) {
    if (onProgress) onProgress(100, totalSize, totalSize, 0, 0);
    return;
  }
  const uploadedSet = new Set(status.uploadedChunks || []);
  const startTime = Date.now();
  
  // Calculate initial uploaded bytes
  let uploadedBytesCount = 0;
  for (let idx of uploadedSet) {
    if (chunksToUpload.includes(idx)) {
      const s = idx * CHUNK_SIZE;
      const e = Math.min(totalSize, s + CHUNK_SIZE);
      uploadedBytesCount += (e - s);
    }
  }

  // Build queue of chunks to upload
  const queue = [];
  for (let idx of chunksToUpload) {
    if (!uploadedSet.has(idx)) {
      queue.push(idx);
    }
  }

  if (queue.length === 0) {
    if (onProgress) onProgress(100, uploadedBytesCount, totalSize, 0, 0);
    return;
  }

  let completedChunks = 0;
  for (let idx of chunksToUpload) {
    if (uploadedSet.has(idx)) completedChunks++;
  }
  let activeError = null;

  async function uploadChunkWorker(chunkIndex) {
    const start = chunkIndex * CHUNK_SIZE;
    const end = Math.min(totalSize, start + CHUNK_SIZE);

    let attempts = 0;
    let success = false;

    while (!success && attempts < 5) {
      if (activeError) throw activeError;
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 120000);
      try { // 120s timeout per 3MB chunk
        const chunkBlob = file.slice(start, end);
        if (!chunkBlob || chunkBlob.size === 0) {
          throw Object.assign(new Error('Trình duyệt không đọc được dữ liệu từ tệp video này (có thể file nằm trên iCloud/Google Photos hoặc Zalo chặn đọc file lớn). Hãy mở stylefit.vn bằng Chrome/Safari hoặc lưu video về máy rồi thử lại!'), { terminal: true });
        }

        const formData = new FormData();
        formData.append('sessionId', sessionId);
        formData.append('fileType', fileType);
        formData.append('fileName', file.name);
        formData.append('chunkIndex', chunkIndex.toString());
        formData.append('totalChunks', totalChunks.toString());
        formData.append('chunk', chunkBlob, file.name);

        const resp = await fetch('/api/upload_chunk', {
          method: 'POST',
          body: formData,
          signal: controller.signal
        });
        clearTimeout(timeoutId);

        if (!resp.ok) {
          let errDetail = resp.statusText;
          try { errDetail = (await resp.json()).detail || errDetail; } catch (e) {}
          const httpErr = new Error(errDetail || `HTTP ${resp.status}`);
          if (resp.status >= 400 && resp.status < 500 && resp.status !== 408 && resp.status !== 429) {
            httpErr.terminal = true;
          }
          throw httpErr;
        }
        const data = await resp.json();
        if (!data.ok) throw new Error(data.detail || 'Lỗi lưu dữ liệu chunk');
        success = true;
      } catch (err) {
        if (err && err.name === 'NotReadableError') {
          activeError = new Error('Không đọc được tệp video trên máy (NotReadableError). Video có thể đang đồng bộ iCloud/Drive hoặc bị hạn chế trong app Zalo. Hãy mở bằng Safari/Chrome và chọn từ Tệp!');
          throw activeError;
        }
        if (err && err.terminal) {
          activeError = err;
          throw activeError;
        }
        attempts++;
        console.warn(`Lỗi lát cắt ${chunkIndex + 1}/${totalChunks} (thử lại lần ${attempts}/5):`, err);
        if (attempts >= 5) {
          activeError = new Error(`Đường truyền mạng bị ngắt quãng khi tải lát cắt ${chunkIndex + 1}/${totalChunks}. Vui lòng thử lại!`);
          throw activeError;
        }
        await new Promise(r => setTimeout(r, 1000 * Math.min(attempts, 3)));
      } finally {
        clearTimeout(timeoutId);
      }
    }

    uploadedBytesCount += (end - start);
    completedChunks++;

    if (onProgress) {
      const pct = Math.min(100, Math.round((completedChunks / targetChunksCount) * 100));
      const elapsedSec = Math.max(0.1, (Date.now() - startTime) / 1000);
      const speedMB = (uploadedBytesCount / (1024 * 1024)) / elapsedSec;
      const remainingBytes = Math.max(0, totalSize - uploadedBytesCount);
      const etaSec = speedMB > 0 ? Math.round((remainingBytes / (1024 * 1024)) / speedMB) : 0;
      onProgress(pct, uploadedBytesCount, totalSize, speedMB, etaSec);
    }
  }

  // Giới hạn 2 luồng trên điện thoại để tránh nghẽn WebView/4G, 3 luồng trên máy tính
  const isMobile = typeof navigator !== 'undefined' && /Android|iPhone|iPad|iPod/i.test(navigator.userAgent || '');
  const CONCURRENCY = Math.min(isMobile ? 2 : 3, queue.length);
  async function worker() {
    while (queue.length > 0) {
      if (activeError) throw activeError;
      const nextIdx = queue.shift();
      if (nextIdx !== undefined) {
        await uploadChunkWorker(nextIdx);
      }
    }
  }

  const workers = [];
  for (let c = 0; c < CONCURRENCY; c++) {
    workers.push(worker());
  }
  const settled = await Promise.allSettled(workers);
  const failed = settled.find(r => r.status === 'rejected');
  if (failed) throw failed.reason;
  if (activeError) throw activeError;
}

async function uploadRemainingChunks(file, fileType, sessionId, onProgress) {
  return uploadFileInChunks(file, fileType, sessionId, onProgress, null);
}

// ==========================================
// 3. STEP TRANSITION & ANALYSIS
// ==========================================
function applyAnalysisResult(r) {
  stopPreview();
  state.isHeadphonesMode = false;
  el.confidenceBadge.style.borderColor = '';
  el.confidenceBadge.style.color = '';
  if (r.previewAudioUrl && el.previewAudioGoc) {
    state.urlGocAudio = r.previewAudioUrl;
    el.previewAudioGoc.src = r.previewAudioUrl;
  }
  state.hasSynced = true;
  state.sessionId = r.sessionId;
  state.autoOffsetMs = Math.round(r.offsetMs);
  state.currentOffsetMs = state.autoOffsetMs;
  state.confidence = r.confidenceLevel;
  state.danceDuration = Number(r.danceDuration) || (el.previewVideo.duration || 60);
  state.originalDuration = Number(r.originalDuration) || 60;
  el.offsetInput.value = state.currentOffsetMs;

  // Receive visual peaks computed by server (instant, 0% RAM usage on client)
  state.nhayWave = r.dancePeaks || null;
  state.gocWave = r.originalPeaks || null;

  // Initialize smart auto trimming for lead-in and outro
  initTrimControls();
  resetZoomDefaults();

  // Handle detected video resolution & fps from phone camera
  if (r.videoMeta) {
    state.videoMeta = r.videoMeta;
    applyVideoOrientation();
    if (r.videoMeta.is4k) {
      if (el.resTitleOriginal) el.resTitleOriginal.textContent = `Giữ Trọn 4K Ultra HD (${r.videoMeta.fps}fps) Gốc`;
      if (el.resDescOriginal) {
        el.resDescOriginal.textContent = `Giữ trọn vẹn 100% độ phân giải 4K đỉnh cao của iPhone (${r.videoMeta.width}x${r.videoMeta.height} · ${r.videoMeta.fps}fps). Không bị hạ bất kỳ pixel nào.`;
      }
      selectResolutionMode('original');
    } else if (r.videoMeta.is1080p) {
      if (el.resTitleOriginal) {
        const isLandscape = (r.videoMeta.width > r.videoMeta.height);
        el.resTitleOriginal.textContent = isLandscape
          ? `Giữ Trọn Khung Ngang 1080p (${r.videoMeta.fps}fps)`
          : `Giữ Nguyên Full HD 1080p (${r.videoMeta.fps}fps)`;
      }
      selectResolutionMode('original');
    }
  } else {
    applyVideoOrientation();
  }

  const secs = (Math.abs(state.currentOffsetMs) / 1000).toFixed(2);
  const where = state.currentOffsetMs >= 0
    ? `Nhạc bắt đầu ở giây thứ ${secs} của video bạn quay`
    : `Video gốc có ${secs}s đầu mà video của bạn không có`;

  if (r.isHeadphones || r.confidenceLevel === 'headphones') {
    state.isHeadphonesMode = true;
    if (el.headphonesBanner) el.headphonesBanner.classList.remove('hidden');
    el.statusIcon.textContent = '🎧';
    el.statusTitle.textContent = 'Phát hiện quay khi đeo tai nghe (Không có tiếng loa ngoài)';
    el.statusDesc.textContent = 'Video không thu được tiếng nhạc do bạn đeo tai nghe. Hãy kéo thanh tua video đến lúc bạn bắt đầu bước chân nhịp 1, rồi bấm nút "🎯 Đặt Nhịp 1 Bắt Đầu Tại Đây"!';
    el.confidenceBadge.textContent = 'Chế độ Tai Nghe';
    el.confidenceBadge.className = 'status-badge';
    el.confidenceBadge.style.borderColor = '#FE7409';
    el.confidenceBadge.style.color = '#FE7409';
  } else if (r.confidenceLevel === 'high') {
    if (el.headphonesBanner) el.headphonesBanner.classList.add('hidden');
    el.statusIcon.textContent = '🟢';
    el.statusTitle.textContent = `Đã tự động khớp nhạc: ${where}`;
    el.statusDesc.textContent = 'Bấm "▶️ Nghe Thử Đồng Bộ" để kiểm tra bằng tai. Có thể tinh chỉnh ±10ms nếu cần.';
    el.confidenceBadge.textContent = 'Độ tin cậy: Cao';
    el.confidenceBadge.className = 'status-badge success';
  } else if (r.confidenceLevel === 'medium') {
    if (el.headphonesBanner) el.headphonesBanner.classList.add('hidden');
    el.statusIcon.textContent = '🟡';
    el.statusTitle.textContent = `Đã khớp nhịp phòng tập: ${where}`;
    el.statusDesc.textContent = 'Độ tin cậy tốt. Bấm "▶️ Nghe Thử Đồng Bộ" để kiểm tra.';
    el.confidenceBadge.textContent = 'Độ tin cậy: Tốt';
    el.confidenceBadge.className = 'status-badge';
  } else {
    if (el.headphonesBanner) el.headphonesBanner.classList.add('hidden');
    el.statusIcon.textContent = '🎯';
    el.statusTitle.textContent = `Đã tìm điểm khớp nhịp: ${where}`;
    el.statusDesc.textContent = 'Bấm "▶️ Nghe Thử Đồng Bộ" để nghe thử. Bạn có thể bấm nút "🎯 Đặt Nhịp 1" hoặc nút ± để tinh chỉnh.';
    el.confidenceBadge.textContent = 'Khớp ước tính';
    el.confidenceBadge.className = 'status-badge';
  }
  if (r.driftMs !== null && Math.abs(r.driftMs) > 120 && Math.abs(r.driftMs) <= 500 && !r.isHeadphones) {
    el.statusDesc.textContent += ` (Lưu ý: Tốc độ bài nhảy và nhạc gốc có thể lệch nhẹ ${Math.round(Math.abs(r.driftMs))}ms).`;
  }

  renderWaveforms();
  setupPreviewDurations();

  // Tự động tua video xem thử đến đúng điểm bắt đầu vào bài nhảy (Triệt tiêu 100% thời gian chờ im lặng)
  const cuePoint = getCuePoint();
  if (cuePoint > 0.05 && el.previewVideo) {
    const targetSeek = Math.min(el.previewVideo.duration || state.danceDuration || 60, cuePoint);
    el.previewVideo.currentTime = targetSeek;
    updateScrubberTimeDisplay(targetSeek);
    updatePlayheadPosition();
    if (el.previewAudioGoc) {
      el.previewAudioGoc.currentTime = Math.max(0, videoToAudioTime(targetSeek));
    }
  }

  // UNLOCK Preview Player - now safe to play synced video!
  el.btnPlayPause.disabled = false;
  el.btnPlayPause.style.opacity = '1';
  el.btnPlayPause.style.cursor = 'pointer';
  el.playIcon.textContent = '▶';
  el.playText.textContent = 'Nghe Thử Đồng Bộ';
  el.btnOverlayPlay.style.display = 'flex';
}


// Long analysis/exports use short polling requests so Cloudflare does not time them out.
async function awaitMediaJob(data, onProgress = null) {
  if (!data.jobId) return data;
  const deadline = Date.now() + 35 * 60 * 1000;
  let failures = 0;
  while (Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 900));
    try {
      const res = await fetch(`/api/jobs/${encodeURIComponent(data.jobId)}`, {
        cache: 'no-store',
        signal: AbortSignal.timeout(20000)
      });
      if (!res.ok) {
        if (res.status === 404) throw new Error('Tác vụ đã hết hạn hoặc máy chủ vừa khởi động lại. Hãy thử lại.');
        throw new Error(`HTTP ${res.status}`);
      }
      const job = await res.json();
      failures = 0;
      if (typeof onProgress === 'function') {
        try { onProgress(job); } catch (e) { console.warn('Progress callback error:', e); }
      }
      if (job.status === 'error') throw Object.assign(new Error(job.detail), {terminal: true});
      if (job.status === 'done') return job.result;
    } catch (error) {
      if (error.terminal || ++failures >= 8) throw error;
    }
  }
  throw new Error('Tác vụ quá lâu. Hãy thử lại với video ngắn hơn.');
}

function showAnalysisRetry() {
  let button = document.getElementById('btnRetryAnalysis');
  if (!button) {
    button = document.createElement('button');
    button.id = 'btnRetryAnalysis';
    button.type = 'button';
    button.className = 'btn btn-secondary';
    button.textContent = '↻ Thử lại phân tích (không tải lại phần đã có)';
    button.onclick = startAnalysis;
    el.statusDesc.parentElement.appendChild(button);
  }
  button.hidden = false;
}

async function startAnalysis() {
  if (!state.fileGoc || !state.fileNhay || state.isAnalyzing || state.isExporting) return;
  state.isAnalyzing = true;
  document.body.classList.add('sync-studio-active');
  const retry = document.getElementById('btnRetryAnalysis');
  if (retry) retry.hidden = true;

  // Switch to Step 2
  el.step1.classList.add('hidden');
  el.step2.classList.remove('hidden');
  el.stepNav1.classList.remove('active');
  el.stepNav1.classList.add('completed');
  el.stepNav2.classList.add('active');

  // Cuộn mượt màn hình lên đầu Studio căn nhịp Step 2
  const step2Target = document.getElementById('stepNavWrap') || el.step2;
  if (step2Target) {
    const headerOffset = 70;
    const targetY = step2Target.getBoundingClientRect().top + window.pageYOffset - headerOffset;
    window.scrollTo({
      top: Math.max(0, targetY),
      behavior: 'smooth'
    });
  }

  // MỞ KHÓA PREVIEW PLAYER NGAY LẬP TỨC: Cho phép HLV xem và nghe video ngay trong lúc đồng bộ nền!
  setupPreviewDurations();
  el.btnPlayPause.disabled = false;
  el.btnPlayPause.style.opacity = '1';
  el.btnPlayPause.style.cursor = 'pointer';
  el.playIcon.textContent = '▶';
  el.playText.textContent = 'Phát Xem Video';
  el.btnOverlayPlay.style.display = 'flex';

  el.statusIcon.textContent = '⚡';
  el.statusTitle.textContent = 'Đang đồng bộ nhịp tự động...';
  el.statusDesc.textContent = 'Hệ thống đang quét nhịp âm thanh. Bạn có thể bấm Phát để xem và chỉnh video ngay bên dưới!';
  el.confidenceBadge.textContent = 'Đang đồng bộ';
  el.confidenceBadge.className = 'status-badge';

  if (el.uploadProgressWrap) el.uploadProgressWrap.classList.remove('hidden');
  if (el.uploadProgressBar) el.uploadProgressBar.style.width = '0%';
  if (el.bgSyncBadge) el.bgSyncBadge.classList.add('hidden');

  try {
    if (!state.sessionId) {
      state.sessionId = 'sf' + Date.now().toString(36) + Math.random().toString(36).substring(2, 8);
    }
    const sessionId = state.sessionId;

    // 1. Tải file Nhạc Gốc (nhẹ, hoàn tất chỉ trong 1-2 giây)
    el.statusTitle.textContent = 'Đang chuẩn bị file nhạc gốc...';
    await uploadFileInChunks(state.fileGoc, 'goc', sessionId, (pct, up, tot, speed, eta) => {
      const mbUp = (up / (1024 * 1024)).toFixed(1);
      const mbTot = (tot / (1024 * 1024)).toFixed(1);
      el.statusDesc.textContent = `Tải file nhạc: ${pct}% (${mbUp} / ${mbTot} MB)...`;
      if (el.uploadProgressBar) el.uploadProgressBar.style.width = Math.round(pct * 0.15) + '%';
      if (el.uploadSpeedText) el.uploadSpeedText.textContent = `⚡ ${(speed || 0).toFixed(1)} MB/s`;
      if (el.uploadMbText) el.uploadMbText.textContent = `📦 ${mbUp} / ${mbTot} MB (nhạc)`;
      if (el.uploadEtaText) el.uploadEtaText.textContent = eta > 0 ? `⏱️ Còn ~${eta}s` : '⏱️ Hoàn tất...';
    });

    // 2. Tải toàn bộ video bài nhảy (3 luồng song song siêu tốc)
    el.statusTitle.textContent = 'Đang tải video nhảy lên máy chủ...';
    await uploadFileInChunks(state.fileNhay, 'nhay', sessionId, (pct, up, tot, speed, eta) => {
      const mbUp = (up / (1024 * 1024)).toFixed(1);
      const mbTot = (tot / (1024 * 1024)).toFixed(1);
      const speedStr = speed > 0 ? ` · ${speed.toFixed(1)} MB/s` : '';
      const etaStr = eta > 0 ? ` · Còn ~${eta}s` : '';
      el.statusDesc.textContent = `Tải video nhảy: ${pct}% (${mbUp} / ${mbTot} MB)${speedStr}${etaStr}...`;
      if (el.uploadProgressBar) el.uploadProgressBar.style.width = Math.round(15 + pct * 0.80) + '%';
      if (el.uploadSpeedText) el.uploadSpeedText.textContent = `⚡ ${(speed || 0).toFixed(1)} MB/s`;
      if (el.uploadMbText) el.uploadMbText.textContent = `📦 ${mbUp} / ${mbTot} MB`;
      if (el.uploadEtaText) el.uploadEtaText.textContent = eta > 0 ? `⏱️ Còn ~${eta}s` : '⏱️ Đang ghép...';
    });

    if (el.uploadProgressBar) el.uploadProgressBar.style.width = '96%';
    el.statusTitle.textContent = 'Đang phân tích bước sóng & nhịp điệu toàn bài...';
    el.statusDesc.textContent = 'Đang đối chiếu âm thanh toàn bài. Độ chính xác phụ thuộc tiếng nhạc thu trong video.';
    el.confidenceBadge.textContent = 'Đang dò nhịp';

    const fd = new FormData();
    fd.append('sessionId', sessionId);
    state.backgroundUploadDone = true;
    fd.append('background', 'true');
    const resp = await fetch('/api/analyze', { method: 'POST', body: fd });
    if (!resp.ok) {
      let msg = resp.statusText;
      try { msg = (await resp.json()).detail || msg; } catch (e) {}
      throw new Error(msg);
    }
    const r = await awaitMediaJob(await resp.json());
    state.backgroundUploadDone = true;

    if (el.uploadProgressBar) el.uploadProgressBar.style.width = '100%';
    setTimeout(() => {
      if (el.uploadProgressWrap) el.uploadProgressWrap.classList.add('hidden');
    }, 400);

    applyAnalysisResult(r);

  } catch (err) {
    console.error('Lỗi phân tích sync:', err);
    if (el.uploadProgressWrap) el.uploadProgressWrap.classList.add('hidden');
    state.hasSynced = false;
    state.autoOffsetMs = 0;
    state.currentOffsetMs = 0;
    el.offsetInput.value = 0;
    el.statusIcon.textContent = '🔴';
    el.statusTitle.textContent = 'Không phân tích được tự động';
    el.statusDesc.textContent = String(err.message || err) + ' — Bấm Thử lại; các phần đã tải lên được giữ nguyên.';
    showAnalysisRetry();
    el.confidenceBadge.textContent = 'Lỗi';
    el.confidenceBadge.className = 'status-badge';
    renderWaveforms();
    setupPreviewDurations();

    // UNLOCK in fallback state
    el.btnPlayPause.disabled = false;
    el.btnPlayPause.style.opacity = '1';
    el.btnPlayPause.style.cursor = 'pointer';
    el.playIcon.textContent = '▶';
    el.playText.textContent = 'Nghe Thử';
    el.btnOverlayPlay.style.display = 'flex';
  } finally {
    state.isAnalyzing = false;
  }
}

// ==========================================
// 4. WAVEFORM CANVAS RENDERING
// ==========================================
function initCanvasResize() {
  window.addEventListener('resize', () => {
    if (state.gocWave && !el.step2.classList.contains('hidden')) {
      renderWaveforms();
    }
  });
}

function renderWaveforms() {
  const canvas = el.waveformCanvas;
  if (!canvas) return;
  const wrap = canvas.parentElement;
  canvas.width = wrap.clientWidth * window.devicePixelRatio;
  canvas.height = wrap.clientHeight * window.devicePixelRatio;

  const ctx = canvas.getContext('2d');
  ctx.scale(window.devicePixelRatio, window.devicePixelRatio);
  const w = wrap.clientWidth;
  const h = wrap.clientHeight;

  ctx.clearRect(0, 0, w, h);

  // Background grid lines
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.05)';
  ctx.lineWidth = 1;
  for (let x = 0; x < w; x += 50) {
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, h);
    ctx.stroke();
  }
  ctx.beginPath();
  ctx.moveTo(0, h / 2);
  ctx.lineTo(w, h / 2);
  ctx.stroke();

  // Shared timeline: dance video starts at t=0, original music starts at t=offset.
  const nhayDur = state.danceDuration || (el.previewVideo && el.previewVideo.duration ? el.previewVideo.duration : 60);
  const gocDur = state.originalDuration || (state.bufferGoc ? state.bufferGoc.duration : 60);
  const offSec = state.currentOffsetMs / 1000;
  const t0 = Math.min(0, offSec);
  const t1 = Math.max(nhayDur, offSec + gocDur);
  state.timeline = { t0, t1 };
  const px = (t) => ((t - t0) / (t1 - t0)) * w;

  // Wave 1: Original Music (Orange) - Top half, starts at t = offset
  if (state.gocWave && state.gocWave.length > 0) {
    ctx.fillStyle = '#FE7409';
    const bins = state.gocWave.length;
    const barWidth = Math.max(1, (gocDur / (t1 - t0)) * w / bins);
    for (let i = 0; i < bins; i++) {
      const barH = state.gocWave[i] * (h * 0.42);
      ctx.fillRect(px(offSec + (i / bins) * gocDur), (h / 2) - barH, Math.max(1, barWidth - 0.5), barH);
    }
  }

  // Wave 2: Dance video audio (Cyan) - Bottom half, starts at t = 0
  if (state.nhayWave && state.nhayWave.length > 0) {
    ctx.fillStyle = '#00E5FF';
    const bins = state.nhayWave.length;
    const barWidth = Math.max(1, (nhayDur / (t1 - t0)) * w / bins);
    for (let i = 0; i < bins; i++) {
      const barH = state.nhayWave[i] * (h * 0.42);
      ctx.fillRect(px((i / bins) * nhayDur), h / 2, Math.max(1, barWidth - 0.5), barH);
    }
  }
}

// ==========================================
// 5. NUDGE & OFFSET ADJUSTMENTS
// ==========================================
function adjustOffset(deltaMs) {
  state.currentOffsetMs += deltaMs;
  el.offsetInput.value = state.currentOffsetMs;
  onOffsetChanged();
}

function adjustOffsetBar(direction) {
  // 1 Bar in Step Dance / Vinahouse EDM (150 BPM) is ~1600ms (1.6s)
  adjustOffset(direction * 1600);
}

window.adjustOffset = adjustOffset;
window.adjustOffsetBar = adjustOffsetBar;
window.onOffsetInputChange = onOffsetInputChange;
window.resetToAutoOffset = resetToAutoOffset;

function onOffsetInputChange() {
  const val = parseInt(el.offsetInput.value, 10);
  if (!isNaN(val)) {
    state.currentOffsetMs = val;
    onOffsetChanged();
  }
}

function resetToAutoOffset() {
  state.currentOffsetMs = state.autoOffsetMs;
  el.offsetInput.value = state.currentOffsetMs;
  onOffsetChanged();
}

function onOffsetChanged() {
  renderWaveforms();
  if (typeof updateTrimSummary === 'function') {
    updateTrimSummary();
  }
  if (state.isPlaying) {
    syncAudioWithVideo(true);
  } else if (el.previewAudioGoc && el.previewVideo) {
    const targetAudio = videoToAudioTime(el.previewVideo.currentTime);
    el.previewAudioGoc.currentTime = Math.max(0, targetAudio);
  }
}

// ==========================================
// 6. ADAPTIVE VIDEO ORIENTATION (LANDSCAPE & PORTRAIT)
// ==========================================
function setVideoOrientationMode(mode) {
  state.manualOrientationMode = mode;
  ['Auto', 'Landscape', 'Portrait'].forEach(m => {
    const btn = document.getElementById('btnOrient' + m);
    if (btn) btn.classList.toggle('active', m.toLowerCase() === mode);
  });
  applyVideoOrientation();
}

function applyVideoOrientation() {
  const vid = el.previewVideo;
  if (!vid) return;

  const w = vid.videoWidth || (state.videoMeta ? state.videoMeta.width : 0);
  const h = vid.videoHeight || (state.videoMeta ? state.videoMeta.height : 0);

  let isLandscape;
  if (state.manualOrientationMode === 'landscape') {
    isLandscape = true;
  } else if (state.manualOrientationMode === 'portrait') {
    isLandscape = false;
  } else {
    // Tự động nhận diện từ kích thước pixel của video
    isLandscape = (w > 0 && h > 0) ? (w > h) : false;
  }
  state.isLandscape = isLandscape;

  const container = document.querySelector('.video-container');
  const playerGrid = document.querySelector('.player-grid');
  const badge = document.getElementById('detectedVideoBadge') || el.detectedVideoBadge;

  if (isLandscape) {
    if (container) {
      container.classList.add('is-landscape');
      container.style.aspectRatio = (w && h && w > h) ? `${w} / ${h}` : '16 / 9';
    }
    if (playerGrid) {
      playerGrid.classList.add('is-landscape');
    }
    if (badge) {
      const fps = (state.videoMeta && state.videoMeta.fps) ? ` · ${state.videoMeta.fps}fps` : '';
      const dim = (w && h) ? `${w}x${h}` : '16:9';
      badge.textContent = `📺 Khung Ngang: ${dim}${fps}`;
      badge.style.display = 'inline-flex';
    }
    if (el.resTitleOriginal) {
      el.resTitleOriginal.textContent = `Giữ Trọn Khung Ngang Gốc (${w && h ? `${w}x${h}` : '16:9'})`;
    }
    if (el.resDescOriginal) {
      el.resDescOriginal.textContent = `Giữ trọn 100% góc rộng sân khấu và độ nét camera. Không bị cắt mép 2 bên, xem trên màn hình lớn hoặc TV tuyệt đẹp.`;
    }
  } else {
    if (container) {
      container.classList.remove('is-landscape');
      container.style.aspectRatio = '9 / 16';
    }
    if (playerGrid) {
      playerGrid.classList.remove('is-landscape');
    }
    if (badge) {
      const fps = (state.videoMeta && state.videoMeta.fps) ? ` · ${state.videoMeta.fps}fps` : '';
      const dim = (w && h) ? `${w}x${h}` : '9:16';
      badge.textContent = `📱 Khung Dọc: ${dim}${fps}`;
      badge.style.display = 'inline-flex';
    }
    if (el.resTitleOriginal) {
      el.resTitleOriginal.textContent = `Giữ Trọn Khung Dọc Gốc (${w && h ? `${w}x${h}` : '9:16'})`;
    }
    if (el.resDescOriginal) {
      el.resDescOriginal.textContent = `Giữ trọn 100% độ nét đỉnh cao từ camera. Chuẩn khung hình dọc TikTok/Reels sắc nét.`;
    }
  }
}

function applyFinalVideoOrientation() {
  const vid = el.finalVideo;
  if (!vid) return;

  const w = vid.videoWidth || (state.videoMeta ? state.videoMeta.width : 0);
  const h = vid.videoHeight || (state.videoMeta ? state.videoMeta.height : 0);
  const isLandscape = (w > h);

  const resultWrap = document.querySelector('.result-video-wrap');
  if (resultWrap) {
    if (isLandscape) {
      resultWrap.classList.add('is-landscape');
      if (w && h) vid.style.aspectRatio = `${w} / ${h}`;
      else vid.style.aspectRatio = '16 / 9';
    } else {
      resultWrap.classList.remove('is-landscape');
      vid.style.aspectRatio = '9 / 16';
    }
  }
}

// ==========================================
// 6.1. SYNCHRONIZED PREVIEW PLAYER
// ==========================================
// ==========================================
// 6.1. SYNCHRONIZED PREVIEW PLAYER (MASTER/SLAVE SYNC ENGINE)
// ==========================================
let syncRafId = null;

function getCuePoint() {
  const offSec = (state.currentOffsetMs || 0) / 1000;
  const isTrimStartActive = el.trimStartToggle && el.trimStartToggle.checked;
  if (isTrimStartActive && state.trimStartSec > 0.05) {
    return state.trimStartSec;
  }
  if (offSec > 0.05) {
    return offSec;
  }
  return 0.0;
}
window.getCuePoint = getCuePoint;

function videoToAudioTime(vTime) {
  const offSec = (state.currentOffsetMs || 0) / 1000;
  return vTime - offSec;
}

function syncAudioWithVideo(forceSnap = false) {
  if (!el.previewVideo || !el.previewAudioGoc) return;
  if (!state.isPlaying || el.previewVideo.paused) {
    if (!el.previewAudioGoc.paused) el.previewAudioGoc.pause();
    return;
  }

  const vTime = el.previewVideo.currentTime;
  const targetAudioTime = videoToAudioTime(vTime);
  const musicVol = el.musicVolume ? (parseInt(el.musicVolume.value, 10) / 100) : 1.0;
  const roomVol = el.roomVolume ? (parseInt(el.roomVolume.value, 10) / 100) : 0;

  if (!state.hasSynced) {
    el.previewAudioGoc.pause();
    el.previewVideo.muted = false;
    el.previewVideo.volume = 1;
    return;
  }

  // 1. Đoạn lead-in trước khi vào nhạc: giữ âm thanh camera để nghe đếm nhịp/tiếng phòng
  if (targetAudioTime < -0.05) {
    el.previewVideo.muted = roomVol === 0;
    el.previewVideo.volume = roomVol;
    if (!el.previewAudioGoc.paused) el.previewAudioGoc.pause();
    return;
  }

  // 2. Đoạn đã có nhạc: chuyển volume video về roomVol, mở volume nhạc gốc
  el.previewVideo.muted = (roomVol === 0);
  el.previewVideo.volume = roomVol;
  el.previewAudioGoc.volume = musicVol;

  // Đảm bảo audio element có src
  if (!el.previewAudioGoc.src && state.urlGocAudio) {
    el.previewAudioGoc.src = state.urlGocAudio;
  }

  // 3. Nếu audio đang dừng mà video đang phát, bật audio
  if (el.previewAudioGoc.paused) {
    try {
      el.previewAudioGoc.currentTime = Math.max(0, targetAudioTime);
      el.previewAudioGoc.playbackRate = 1.0;
      const p = el.previewAudioGoc.play();
      if (p) p.catch(() => {});
    } catch (e) {}
    return;
  }

  // 4. Đo độ lệch frame (Drift Detection & Micro-Correction)
  const aTime = el.previewAudioGoc.currentTime;
  const drift = aTime - targetAudioTime;
  const absDrift = Math.abs(drift);

  if (forceSnap || absDrift > 0.08) {
    // Lệch lớn hơn 80ms (~2 frame): giật chính xác về frame của video
    try {
      el.previewAudioGoc.currentTime = Math.max(0, targetAudioTime);
      el.previewAudioGoc.playbackRate = 1.0;
    } catch (e) {}
  } else if (absDrift > 0.02) {
    // Lệch nhỏ (20ms - 80ms): tinh chỉnh nhẹ playbackRate 2% để kéo về mà tai người không nhận ra
    el.previewAudioGoc.playbackRate = drift > 0 ? 0.98 : 1.02;
  } else {
    if (el.previewAudioGoc.playbackRate !== 1.0) {
      el.previewAudioGoc.playbackRate = 1.0;
    }
  }
}

function startSyncLoop() {
  stopSyncLoop();
  function loop() {
    if (state.isPlaying && el.previewVideo && !el.previewVideo.paused) {
      syncAudioWithVideo(false);
      syncRafId = requestAnimationFrame(loop);
    }
  }
  syncRafId = requestAnimationFrame(loop);
}

function stopSyncLoop() {
  if (syncRafId) {
    cancelAnimationFrame(syncRafId);
    syncRafId = null;
  }
}

function setupPreviewDurations() {
  if (!el.previewVideo) return;
  if (!el.previewVideo.src && state.urlNhayVideo) {
    el.previewVideo.src = state.urlNhayVideo;
  }
  if (el.previewAudioGoc && !el.previewAudioGoc.src && state.urlGocAudio) {
    el.previewAudioGoc.src = state.urlGocAudio;
  }

  const updateTimes = () => {
    if (el.previewVideo.duration && !isNaN(el.previewVideo.duration) && isFinite(el.previewVideo.duration)) {
      state.danceDuration = el.previewVideo.duration;
      if (el.durationTimeText) el.durationTimeText.textContent = formatSeconds(el.previewVideo.duration);
      applyVideoOrientation();

      // Nếu video đang ở 0s và đã có cue point vào bài nhảy, tự động đặt trước vào điểm bắt đầu bài nhảy
      const cue = getCuePoint();
      if (cue > 0.05 && el.previewVideo.currentTime < 0.05) {
        el.previewVideo.currentTime = cue;
        updateScrubberTimeDisplay(cue);
        updatePlayheadPosition();
        if (el.previewAudioGoc) {
          el.previewAudioGoc.currentTime = Math.max(0, videoToAudioTime(cue));
        }
      } else {
        updateScrubberTimeDisplay(el.previewVideo.currentTime);
      }
    }
  };

  updateTimes();
  el.previewVideo.removeEventListener('loadedmetadata', updateTimes);
  el.previewVideo.addEventListener('loadedmetadata', updateTimes);
  el.previewVideo.removeEventListener('durationchange', updateTimes);
  el.previewVideo.addEventListener('durationchange', updateTimes);
  el.previewVideo.removeEventListener('canplay', updateTimes);
  el.previewVideo.addEventListener('canplay', updateTimes);

  // Precision playback event listeners
  el.previewVideo.ontimeupdate = () => {
    if (el.currentTimeText) el.currentTimeText.textContent = formatSeconds(el.previewVideo.currentTime);
    if (el.videoScrubber && el.previewVideo.duration && !isNaN(el.previewVideo.duration)) {
      el.videoScrubber.value = (el.previewVideo.currentTime / el.previewVideo.duration) * 100;
    }
    updateScrubberTimeDisplay(el.previewVideo.currentTime);
    updatePlayheadPosition();
    updatePreviewZoom();

    if (state.isPlaying) {
      syncAudioWithVideo(false);
    }
  };

  el.previewVideo.onwaiting = () => {
    if (el.previewAudioGoc && !el.previewAudioGoc.paused) {
      el.previewAudioGoc.pause();
    }
  };

  el.previewVideo.onseeking = () => {
    if (el.previewAudioGoc && !el.previewAudioGoc.paused) {
      el.previewAudioGoc.pause();
    }
  };

  el.previewVideo.onseeked = () => {
    const targetAudio = videoToAudioTime(el.previewVideo.currentTime);
    if (el.previewAudioGoc) {
      el.previewAudioGoc.currentTime = Math.max(0, targetAudio);
    }
    if (state.isPlaying) {
      syncAudioWithVideo(true);
    }
  };

  el.previewVideo.onplaying = () => {
    if (state.isPlaying) {
      syncAudioWithVideo(true);
      startSyncLoop();
    }
  };

  el.previewVideo.onpause = () => {
    if (state.isPlaying) {
      stopPreview();
    }
  };

  el.previewVideo.onended = () => {
    stopPreview();
  };
}

function onVideoScrubberInput(val) {
  if (!el.previewVideo || !el.previewVideo.duration) return;
  const targetTime = (parseFloat(val) / 100) * el.previewVideo.duration;
  seekPreview(targetTime);
}

function updateScrubberTimeDisplay(sec) {
  if (el.scrubberTimeText) {
    const s = Math.max(0, sec || 0);
    const m = Math.floor(s / 60);
    const remS = (s % 60).toFixed(1);
    el.scrubberTimeText.textContent = `${m < 10 ? '0' : ''}${m}:${remS < 10 ? '0' : ''}${remS}`;
  }
}

function stepFrame(deltaSec) {
  if (!el.previewVideo || !el.previewVideo.duration) return;
  const newTime = Math.max(0, Math.min(el.previewVideo.duration, el.previewVideo.currentTime + deltaSec));
  seekPreview(newTime);
}

function setBeat1AtCurrentFrame() {
  if (!el.previewVideo) return;
  state.hasSynced = true; // Mark as synced!
  const curTime = el.previewVideo.currentTime;
  const newOffsetMs = Math.round(curTime * 1000);

  state.currentOffsetMs = newOffsetMs;
  if (el.offsetInput) el.offsetInput.value = state.currentOffsetMs;

  // Auto set trim start to cut the lead-in waiting time
  state.trimStartSec = Math.max(0, parseFloat(curTime.toFixed(2)));
  if (el.trimStartInput) el.trimStartInput.value = state.trimStartSec;
  if (el.trimStartToggle) el.trimStartToggle.checked = true;

  onOffsetChanged();
  if (typeof updateTrimSummary === 'function') updateTrimSummary();

  // Show positive visual notification
  if (el.statusIcon) el.statusIcon.textContent = '🎯';
  if (el.statusTitle) el.statusTitle.textContent = `Đã gán Nhịp 1 tại giây ${curTime.toFixed(2)}s!`;
  if (el.statusDesc) el.statusDesc.textContent = 'Bài nhạc gốc sẽ bắt đầu vang lên đúng khoảnh khắc này. Đang tự động phát thử...';
  if (el.confidenceBadge) {
    el.confidenceBadge.textContent = 'Khớp bằng mắt: Chuẩn';
    el.confidenceBadge.className = 'status-badge success';
  }

  // Auto seek to 0.8s before beat 1 and play preview so user immediately hears the sync
  const seekTarget = Math.max(0, curTime - 0.8);
  seekPreview(seekTarget);
  if (!state.isPlaying) {
    startPreview();
  }
}

window.onVideoScrubberInput = onVideoScrubberInput;
window.stepFrame = stepFrame;
window.setBeat1AtCurrentFrame = setBeat1AtCurrentFrame;

function updatePlayheadPosition() {
  if (!el.previewVideo || !el.previewVideo.duration || !state.timeline) return;
  const { t0, t1 } = state.timeline;
  const pct = ((el.previewVideo.currentTime - t0) / (t1 - t0)) * 100;
  el.playhead.style.display = 'block';
  el.playhead.style.left = Math.max(0, Math.min(100, pct)) + '%';
}

function togglePlayPreview() {
  if (state.isPlaying) {
    stopPreview();
  } else {
    startPreview();
  }
}

async function startPreview() {
  if (state.isPlaying) return;
  const v = el.previewVideo;
  if (!v) return;

  // Đảm bảo audio element có src
  if (el.previewAudioGoc && state.urlGocAudio && !el.previewAudioGoc.src) {
    el.previewAudioGoc.src = state.urlGocAudio;
  }

  // Nếu đang ở trước cue point hoặc đã chạy hết clip, tự động đưa về đúng điểm bắt đầu bài nhảy
  const cue = getCuePoint();
  if (v.ended || v.currentTime < cue - 0.05) {
    v.currentTime = cue;
    updateScrubberTimeDisplay(cue);
    updatePlayheadPosition();
    if (el.previewAudioGoc) {
      el.previewAudioGoc.currentTime = Math.max(0, videoToAudioTime(cue));
    }
  }

  state.isPlaying = true;
  if (el.playIcon) el.playIcon.textContent = '⏸';
  if (el.playText) el.playText.textContent = 'Tạm Dừng';
  if (el.btnOverlayPlay) el.btnOverlayPlay.style.display = 'none';

  try {
    await v.play();
  } catch (e) {
    console.warn('Video play warning:', e);
    v.muted = true;
    try {
      await v.play();
    } catch (err) {
      state.isPlaying = false;
      return;
    }
  }

  syncAudioWithVideo(true);
  startSyncLoop();
}

function stopPreview() {
  state.isPlaying = false;
  if (el.playIcon) el.playIcon.textContent = '▶';
  if (el.playText) el.playText.textContent = 'Nghe Thử Đồng Bộ';
  if (el.btnOverlayPlay) el.btnOverlayPlay.style.display = 'flex';

  stopSyncLoop();
  if (el.previewVideo && !el.previewVideo.paused) {
    el.previewVideo.pause();
  }
  if (el.previewAudioGoc && !el.previewAudioGoc.paused) {
    el.previewAudioGoc.pause();
  }
}

function seekPreview(time) {
  if (!el.previewVideo) return;
  const t = Math.max(0, Math.min(el.previewVideo.duration || 60, time));
  el.previewVideo.currentTime = t;
  if (el.videoScrubber && el.previewVideo.duration) {
    el.videoScrubber.value = (t / el.previewVideo.duration) * 100;
  }
  updateScrubberTimeDisplay(t);
  updatePlayheadPosition();
  updatePreviewZoom();

  const targetAudio = videoToAudioTime(t);
  if (el.previewAudioGoc) {
    el.previewAudioGoc.currentTime = Math.max(0, targetAudio);
  }

  if (state.isPlaying) {
    syncAudioWithVideo(true);
  }
}

function seekToStart() {
  const cue = getCuePoint();
  seekPreview(cue);
  if (state.isPlaying) {
    syncAudioWithVideo(true);
  }
}
window.seekToStart = seekToStart;
window.seekPreview = seekPreview;
window.togglePlayPreview = togglePlayPreview;
window.startPreview = startPreview;
window.stopPreview = stopPreview;

function updateAudioVolumes() {
  const musicVol = parseInt(el.musicVolume.value, 10);
  const roomVol = parseInt(el.roomVolume.value, 10);

  el.musicVolText.textContent = musicVol + '%';
  el.roomVolText.textContent = roomVol + '%';

  if (el.previewAudioGoc) {
    el.previewAudioGoc.volume = musicVol / 100;
  }
  // Video element volume handles room audio
  el.previewVideo.muted = (roomVol === 0);
  el.previewVideo.volume = roomVol / 100;
}

// ==========================================
// 6.5. TRIMMING & RESOLUTION CONTROLS
// ==========================================
function initTrimControls() {
  const danceDur = state.danceDuration || (el.previewVideo && el.previewVideo.duration ? el.previewVideo.duration : 60);
  const origDur = state.originalDuration || (state.bufferGoc ? state.bufferGoc.duration : 60);
  const offSec = state.currentOffsetMs / 1000;

  // 1. Auto Start: Mặc định luôn CHỌN SẴN (BẬT) khi vào chỉnh sửa
  if (el.trimStartToggle) el.trimStartToggle.checked = true;
  if (offSec > 0.05) {
    state.trimStartSec = Math.round(offSec * 10) / 10;
    if (el.trimStartHint) el.trimStartHint.textContent = `Bỏ ${state.trimStartSec.toFixed(1)}s đứng chờ trước khi nhạc vào`;
  } else {
    // Nếu nhạc vào ngay từ 0s hoặc lệch âm, mặc định cắt 1.0s đoạn chuẩn bị ban đầu
    state.trimStartSec = Math.min(1.0, Math.max(0.5, Math.round(danceDur * 0.05 * 10) / 10));
    if (el.trimStartHint) el.trimStartHint.textContent = `Bỏ ${state.trimStartSec.toFixed(1)}s chuẩn bị đầu video`;
  }
  if (el.trimStartInput) el.trimStartInput.value = state.trimStartSec.toFixed(1);

  // 2. Auto End: Mặc định luôn CHỌN SẴN (BẬT) khi vào chỉnh sửa
  if (el.trimEndToggle) el.trimEndToggle.checked = true;
  const musicEndInDance = offSec + origDur;
  if (musicEndInDance < danceDur - 0.3 && musicEndInDance > 2.0) {
    state.trimEndSec = Math.min(danceDur, Math.round(musicEndInDance * 10) / 10);
    const extraTail = (danceDur - state.trimEndSec).toFixed(1);
    if (el.trimEndHint) el.trimEndHint.textContent = `Bỏ ${extraTail}s đoạn thừa sau khi hết nhạc`;
  } else {
    // Nếu hết nhạc sát cuối video, cắt 1.5s đoạn với tay tắt máy quay
    const defaultTailCut = Math.min(2.0, Math.max(1.0, Math.round(danceDur * 0.05 * 10) / 10));
    state.trimEndSec = Math.max(state.trimStartSec + 2.0, Math.round((danceDur - defaultTailCut) * 10) / 10);
    const extraTail = (danceDur - state.trimEndSec).toFixed(1);
    if (el.trimEndHint) el.trimEndHint.textContent = `Bỏ ${extraTail}s đoạn với tay tắt máy cuối video`;
  }
  if (el.trimEndInput) el.trimEndInput.value = state.trimEndSec.toFixed(1);

  updateTrimUIState();
  updateTrimSummary();
}

function updateTrimUIState() {
  const startActive = el.trimStartToggle && el.trimStartToggle.checked;
  const endActive = el.trimEndToggle && el.trimEndToggle.checked;

  if (el.trimStartControls) {
    el.trimStartControls.style.opacity = startActive ? '1' : '0.4';
    el.trimStartControls.style.pointerEvents = startActive ? 'auto' : 'none';
  }
  if (el.trimEndControls) {
    el.trimEndControls.style.opacity = endActive ? '1' : '0.4';
    el.trimEndControls.style.pointerEvents = endActive ? 'auto' : 'none';
  }
}

function onTrimToggleChange() {
  updateTrimUIState();
  updateTrimSummary();
}

function onTrimInputChange() {
  const danceDur = state.danceDuration || (el.previewVideo && el.previewVideo.duration ? el.previewVideo.duration : 60);
  let s = parseFloat(el.trimStartInput ? el.trimStartInput.value : 0) || 0;
  let e = parseFloat(el.trimEndInput ? el.trimEndInput.value : danceDur) || danceDur;

  s = Math.max(0, Math.min(danceDur - 1, s));
  e = Math.max(s + 1, Math.min(danceDur, e));

  state.trimStartSec = Math.round(s * 10) / 10;
  state.trimEndSec = Math.round(e * 10) / 10;

  if (el.trimStartInput) el.trimStartInput.value = state.trimStartSec.toFixed(1);
  if (el.trimEndInput) el.trimEndInput.value = state.trimEndSec.toFixed(1);

  updateTrimSummary();
}

function adjustTrimStart(delta) {
  const danceDur = state.danceDuration || (el.previewVideo && el.previewVideo.duration ? el.previewVideo.duration : 60);
  let s = state.trimStartSec + delta;
  s = Math.max(0, Math.min(state.trimEndSec - 0.5, s));
  state.trimStartSec = Math.round(s * 10) / 10;
  if (el.trimStartInput) el.trimStartInput.value = state.trimStartSec.toFixed(1);
  if (el.trimStartToggle) el.trimStartToggle.checked = true;
  updateTrimUIState();
  updateTrimSummary();
}

function adjustTrimEnd(delta) {
  const danceDur = state.danceDuration || (el.previewVideo && el.previewVideo.duration ? el.previewVideo.duration : 60);
  let e = state.trimEndSec + delta;
  e = Math.max(state.trimStartSec + 0.5, Math.min(danceDur, e));
  state.trimEndSec = Math.round(e * 10) / 10;
  if (el.trimEndInput) el.trimEndInput.value = state.trimEndSec.toFixed(1);
  if (el.trimEndToggle) el.trimEndToggle.checked = true;
  updateTrimUIState();
  updateTrimSummary();
}

function setTrimStartPreset(type) {
  const offSec = Math.max(0, state.currentOffsetMs / 1000);
  if (type === 'auto') {
    state.trimStartSec = Math.round(offSec * 10) / 10;
    if (el.trimStartToggle) el.trimStartToggle.checked = true;
  } else if (type === 'zero') {
    state.trimStartSec = 0.0;
    if (el.trimStartToggle) el.trimStartToggle.checked = false;
  }
  if (el.trimStartInput) el.trimStartInput.value = state.trimStartSec.toFixed(1);
  updateTrimUIState();
  updateTrimSummary();
}

function setTrimEndPreset(type) {
  const danceDur = state.danceDuration || (el.previewVideo && el.previewVideo.duration ? el.previewVideo.duration : 60);
  const origDur = state.originalDuration || (state.bufferGoc ? state.bufferGoc.duration : 60);
  const offSec = state.currentOffsetMs / 1000;
  if (type === 'auto') {
    const musicEnd = Math.min(danceDur, Math.max(1, offSec + origDur));
    state.trimEndSec = Math.round(musicEnd * 10) / 10;
    if (el.trimEndToggle) el.trimEndToggle.checked = true;
  } else if (type === 'full') {
    state.trimEndSec = Math.round(danceDur * 10) / 10;
    if (el.trimEndToggle) el.trimEndToggle.checked = false;
  }
  if (el.trimEndInput) el.trimEndInput.value = state.trimEndSec.toFixed(1);
  updateTrimUIState();
  updateTrimSummary();
}

function resetTrimToAuto() {
  initTrimControls();
}

function updateTrimSummary() {
  const danceDur = state.danceDuration || (el.previewVideo && el.previewVideo.duration ? el.previewVideo.duration : 60);
  const startActive = el.trimStartToggle && el.trimStartToggle.checked;
  const endActive = el.trimEndToggle && el.trimEndToggle.checked;

  const actualStart = startActive ? state.trimStartSec : 0;
  const actualEnd = endActive ? state.trimEndSec : danceDur;
  const netDuration = Math.max(0, actualEnd - actualStart);

  if (el.trimSummaryDur) {
    el.trimSummaryDur.textContent = `${netDuration.toFixed(1)}s (từ ${actualStart.toFixed(1)}s ➔ ${actualEnd.toFixed(1)}s)`;
  }

  if (el.trimSummaryBadges) {
    let badges = [];
    if (startActive && actualStart > 0.1) {
      badges.push(`<span class="trim-badge">✂️ Đã cắt ${actualStart.toFixed(1)}s chờ đầu</span>`);
    } else {
      badges.push(`<span class="trim-badge" style="color:var(--text-dim);border-color:var(--border-subtle)">🎬 Giữ từ 0s</span>`);
    }

    const cutTail = danceDur - actualEnd;
    if (endActive && cutTail > 0.1) {
      badges.push(`<span class="trim-badge">✂️ Đã cắt ${cutTail.toFixed(1)}s đuôi</span>`);
    } else {
      badges.push(`<span class="trim-badge" style="color:var(--text-dim);border-color:var(--border-subtle)">🎬 Giữ đến hết video</span>`);
    }
    el.trimSummaryBadges.innerHTML = badges.join(' ');
  }
}

function previewTrimmedRange() {
  const danceDur = state.danceDuration || (el.previewVideo && el.previewVideo.duration ? el.previewVideo.duration : 60);
  const startActive = el.trimStartToggle && el.trimStartToggle.checked;
  const endActive = el.trimEndToggle && el.trimEndToggle.checked;

  const actualStart = startActive ? state.trimStartSec : 0;
  const actualEnd = endActive ? state.trimEndSec : danceDur;

  seekPreview(actualStart);
  if (!state.isPlaying) startPreview();

  if (state.trimPreviewTimer) clearTimeout(state.trimPreviewTimer);
  const durMs = (actualEnd - actualStart) * 1000;
  state.trimPreviewTimer = setTimeout(() => {
    if (state.isPlaying) stopPreview();
  }, Math.max(500, durMs));
}

// ==========================================
// 6.6. CAMERA DYNAMIC ZOOM CONTROLS (CAPCUT PRO 💎 STYLE)
// ==========================================
function onZoomToggleChange() {
  const active = el.zoomToggle && el.zoomToggle.checked;
  state.zoomEnabled = active;
  if (el.zoomBody) {
    el.zoomBody.style.opacity = active ? '1' : '0.35';
    el.zoomBody.style.pointerEvents = active ? 'auto' : 'none';
  }
  updatePreviewZoom();
}

let zoomPreviewPulseTimer = null;

function onZoomParamChange() {
  if (el.zoomSpeedInput) state.zoomSpeed = parseInt(el.zoomSpeedInput.value, 10) || 20;
  if (el.zoomRangeInput) state.zoomRange = parseInt(el.zoomRangeInput.value, 10) || 20;

  if (el.zoomSpeedVal) el.zoomSpeedVal.textContent = state.zoomSpeed;
  if (el.zoomRangeVal) el.zoomRangeVal.textContent = state.zoomRange;

  if (el.previewVideo && el.previewVideo.paused) {
    // If paused, pulse the preview to peak zoom so the user immediately sees the visual impact
    const maxZoom = 1.0 + ((state.zoomRange || 20) / 100.0);
    el.previewVideo.style.transition = 'transform 0.15s ease-out';
    el.previewVideo.style.transform = `scale(${maxZoom.toFixed(4)})`;
    clearTimeout(zoomPreviewPulseTimer);
    zoomPreviewPulseTimer = setTimeout(() => {
      if (el.previewVideo) {
        el.previewVideo.style.transition = '';
        updatePreviewZoom();
      }
    }, 450);
  } else {
    updatePreviewZoom();
  }
}

function resetZoomDefaults() {
  state.zoomSpeed = 20;
  state.zoomRange = 20;
  state.zoomEnabled = false;

  if (el.zoomToggle) el.zoomToggle.checked = false;
  if (el.zoomSpeedInput) el.zoomSpeedInput.value = 20;
  if (el.zoomRangeInput) el.zoomRangeInput.value = 20;
  if (el.zoomSpeedVal) el.zoomSpeedVal.textContent = '20';
  if (el.zoomRangeVal) el.zoomRangeVal.textContent = '20';

  if (el.zoomBody) {
    el.zoomBody.style.opacity = '0.35';
    el.zoomBody.style.pointerEvents = 'none';
  }
  updatePreviewZoom();
}

function updatePreviewZoom() {
  if (!el.previewVideo) return;
  if (!state.zoomEnabled) {
    el.previewVideo.style.transform = 'scale(1.0)';
    return;
  }
  const cur = el.previewVideo.currentTime || 0;
  const spd = Math.max(5, Math.min(100, state.zoomSpeed || 20));
  const rng = Math.max(5, Math.min(40, state.zoomRange || 20));

  // Dynamic Rhythmic Beat Zoom (CapCut Pro 💎 Style)
  // Cycle duration in seconds: at spd=20 -> ~3.3s, at spd=50 -> ~2.25s, at spd=80 -> ~1.2s
  const cycleSec = Math.max(0.7, 4.0 - (spd * 0.035));
  const freq = 1.0 / cycleSec;

  // Smooth sinusoidal pulse oscillating between 0.0 and 1.0
  const wave = 0.5 * (1.0 - Math.cos(2.0 * Math.PI * freq * cur));
  const maxZoomDelta = rng / 100.0;
  const currentScale = 1.0 + (maxZoomDelta * wave);

  el.previewVideo.style.transform = `scale(${currentScale.toFixed(4)})`;
  el.previewVideo.style.transformOrigin = 'center center';
}

function selectResolutionMode(mode) {
  state.resolutionMode = mode;
  if (el.resCardTiktok) el.resCardTiktok.classList.toggle('active', mode === 'tiktok_1080p');
  if (el.resCardOriginal) el.resCardOriginal.classList.toggle('active', mode === 'original');
  const radio = document.querySelector(`input[name="resMode"][value="${mode}"]`);
  if (radio) radio.checked = true;
}

// ==========================================
// 7. STEP 3: EXPORT PIPELINE
// ==========================================
function goToStep3(e) {
  if (state.isAnalyzing || !state.backgroundUploadDone || !state.hasSynced) {
    if (e && e.preventDefault) e.preventDefault();
    alert('Hãy chờ tải/phân tích hoàn tất, hoặc đặt Nhịp 1 thủ công trước khi xuất.');
    return;
  }
  if (e && e.preventDefault) e.preventDefault();
  stopPreview();

  el.step2.classList.add('hidden');
  el.step3.classList.remove('hidden');
  el.stepNav2.classList.remove('active');
  el.stepNav2.classList.add('completed');
  el.stepNav3.classList.add('active');

  // Đảm bảo màn hình tập trung ngay vào hộp tiến trình xuất video
  const scrollToExport = () => {
    const target = el.exportProgressBox || el.step3 || document.getElementById('stepNavWrap');
    if (target) {
      target.scrollIntoView({ behavior: 'auto', block: 'start' });
      window.scrollBy(0, -65);
    }
  };

  scrollToExport();
  requestAnimationFrame(scrollToExport);
  setTimeout(scrollToExport, 40);
  setTimeout(scrollToExport, 150);

  runExportPipeline();
}

async function runExportPipeline() {
  if (state.isExporting) return;
  state.isExporting = true;
  if (el.exportProgressBox) el.exportProgressBox.classList.remove('hidden');
  if (el.exportResultBox) el.exportResultBox.classList.add('hidden');
  if (el.exportRetry) el.exportRetry.classList.add('hidden');

  const sign = state.currentOffsetMs > 0 ? '+' : '';
  const isTiktokMode = (state.resolutionMode === 'tiktok_1080p');
  
  if (el.exportStatusTitle) {
    el.exportStatusTitle.textContent = isTiktokMode 
      ? 'Đang ghép nhạc & nâng nét 1080p TikTok Ready...' 
      : 'Đang ghép âm thanh chất lượng cao vào video...';
  }
  if (el.exportStatusDesc) {
    el.exportStatusDesc.textContent = `Độ lệch: ${sign}${state.currentOffsetMs} ms. Tiến độ hiển thị là ước tính.`;
  }

  let pct = 5;
  if (el.progressBarFill) el.progressBarFill.style.width = pct + '%';
  if (el.progressPctText) el.progressPctText.textContent = pct + '%';

  // Screen Wake Lock API to prevent mobile phone screen from sleeping during export
  let wakeLockSentinel = null;
  const acquireWakeLock = async () => {
    if ('wakeLock' in navigator) {
      try {
        wakeLockSentinel = await navigator.wakeLock.request('screen');
      } catch (err) {
        console.warn('[wakeLock] request error:', err);
      }
    }
  };
  const releaseWakeLock = () => {
    if (wakeLockSentinel) {
      try { wakeLockSentinel.release(); } catch (e) {}
      wakeLockSentinel = null;
    }
  };

  await acquireWakeLock();

  let serverProgressActive = false;
  const exportStartTime = Date.now();
  const timer = setInterval(() => {
    if (serverProgressActive) return; // Real server FFmpeg progress drives the UI!
    const elapsed = (Date.now() - exportStartTime) / 1000;
    // Gentle visual heartbeat 5% to 15% only while server job initializes
    pct = Math.min(15, Math.round(5 + 10 * (1 - Math.exp(-elapsed / 5))));
    if (el.progressBarFill) el.progressBarFill.style.width = pct + '%';
    if (el.progressPctText) el.progressPctText.textContent = pct + '%';
    if (el.exportStatusDesc) el.exportStatusDesc.textContent = 'Đang khởi động tiến trình kết xuất FFmpeg...';
  }, 300);

  try {
    if (!state.sessionId) throw new Error('Chưa có phiên làm việc. Hãy quay lại bước 1 và chọn lại video.');
    
    // Đảm bảo dữ liệu nền video đã tải xong nếu người dùng bấm xuất ngay
    if (state.backgroundUploadPromise && !state.backgroundUploadDone) {
      if (el.exportStatusDesc) {
        el.exportStatusDesc.textContent = 'Đang đồng bộ nốt dữ liệu video chất lượng cao...';
      }
      try {
        await state.backgroundUploadPromise;
      } catch (e) {
        console.warn('Lỗi đồng bộ nền video:', e);
      }
    }

    const startActive = el.trimStartToggle && el.trimStartToggle.checked;
    const endActive = el.trimEndToggle && el.trimEndToggle.checked;
    const trimStartVal = startActive ? state.trimStartSec : 0.0;

    const formData = new FormData();
    formData.append('sessionId', state.sessionId);
    formData.append('offsetMs', state.currentOffsetMs);
    formData.append('musicVol', el.musicVolume ? el.musicVolume.value : 100);
    formData.append('roomVol', el.roomVolume ? el.roomVolume.value : 0);
    formData.append('trimLeadIn', startActive ? '1' : '0');
    formData.append('trimStart', trimStartVal);
    if (endActive) {
      formData.append('trimEnd', state.trimEndSec);
    }
    formData.append('resolutionMode', state.resolutionMode || 'tiktok_1080p');
    formData.append('zoomEnabled', state.zoomEnabled ? '1' : '0');
    formData.append('zoomSpeed', state.zoomSpeed || 20);
    formData.append('zoomRange', state.zoomRange || 20);

    formData.append('background', 'true');
    const response = await fetch('/api/render', { method: 'POST', body: formData });

    if (!response.ok) {
      let msg = response.statusText;
      try { msg = (await response.json()).detail || msg; } catch (e) {}
      throw new Error(msg);
    }

    // Monitor with REAL server progress from FFmpeg
    const onJobProgress = (job) => {
      if (typeof job.progress === 'number' && job.progress > 0) {
        serverProgressActive = true;
        const p = Math.min(99, Math.max(1, job.progress));
        if (el.progressBarFill) el.progressBarFill.style.width = p + '%';
        if (el.progressPctText) el.progressPctText.textContent = p + '%';
        if (el.exportStatusDesc) {
          if (typeof job.etaSec === 'number' && job.etaSec > 0) {
            const m = Math.floor(job.etaSec / 60);
            const s = job.etaSec % 60;
            const etaStr = m > 0 ? `${m}p${String(s).padStart(2, '0')}s` : `${s}s`;
            el.exportStatusDesc.textContent = `Đang kết xuất video: ${p}% (còn khoảng ~${etaStr})...`;
          } else {
            el.exportStatusDesc.textContent = `Đang kết xuất video: ${p}%...`;
          }
        }
      }
    };

    const data = await awaitMediaJob(await response.json(), onJobProgress);
    clearInterval(timer);
    if (el.progressBarFill) el.progressBarFill.style.width = '100%';
    if (el.progressPctText) el.progressPctText.textContent = '100%';
    if (el.exportStatusDesc) el.exportStatusDesc.textContent = 'Xuất video hoàn tất thành công 100%!';
    setTimeout(() => onExportComplete(data.downloadUrl, data.filename, data.fileSize), 400);

  } catch (err) {
    clearInterval(timer);
    console.error('Lỗi xuất video:', err);
    if (el.exportStatusTitle) el.exportStatusTitle.textContent = '⚠️ Không xuất được video';
    if (el.exportStatusDesc) el.exportStatusDesc.textContent = String(err.message || err) + ' — Bấm nút bên dưới để thử lại.';
    if (el.exportResultBox) el.exportResultBox.classList.add('hidden');
    if (el.progressBarFill) el.progressBarFill.style.width = '0%';
    if (el.progressPctText) el.progressPctText.textContent = '';
    if (el.exportRetry) el.exportRetry.classList.remove('hidden');
  } finally {
    clearInterval(timer);
    releaseWakeLock();
    state.isExporting = false;
  }
}

const currentDownloadInfo = {
  url: null,
  filename: null,
  blob: null
};

function onExportComplete(downloadUrl, filename, fileSize = 0) {
  currentDownloadInfo.fileSize = fileSize;
  el.exportProgressBox.classList.add('hidden');
  el.exportResultBox.classList.remove('hidden');

  currentDownloadInfo.url = downloadUrl;
  currentDownloadInfo.filename = filename || `StyleFit_Synced_${Date.now()}.mp4`;
  currentDownloadInfo.blob = null;

  // Pre-fetch blob in background for instant 1-tap sharing to CapCut / Share Sheet (iOS Safari requirement)
  if (fileSize > 0 && fileSize <= 64 * 1024 * 1024) fetch(downloadUrl)
    .then(r => r.blob())
    .then(b => { currentDownloadInfo.blob = b; })
    .catch(e => console.warn('Pre-fetch background blob:', e));

  // Stream preview video with Range support
  el.finalVideo.src = downloadUrl;
  el.finalVideo.onloadedmetadata = () => {
    applyFinalVideoOrientation();
  };
  applyFinalVideoOrientation();

  // Cuộn êm đến kết quả video để người dùng xem lại hoặc bấm tải về ngay
  const resultTarget = el.exportResultBox || el.step3 || document.getElementById('stepNavWrap');
  if (resultTarget) {
    resultTarget.scrollIntoView({ behavior: 'smooth', block: 'start' });
    window.scrollBy(0, -65);
  }

  // Prepare direct download link for fallback
  const directUrl = `${downloadUrl}?download=1`;
  if (el.linkDirectDownload) {
    el.linkDirectDownload.href = directUrl;
    el.linkDirectDownload.setAttribute('download', currentDownloadInfo.filename);
  }

  if (el.downloadBtnText) {
    el.downloadBtnText.textContent = 'Tải Video Về Máy (MP4)';
  }
}

async function downloadSyncedVideo() {
  if (!currentDownloadInfo.url) return;

  const btn = el.btnDownload;
  const btnText = el.downloadBtnText || btn;
  const filename = currentDownloadInfo.filename;
  const directUrl = `${currentDownloadInfo.url}?download=1`;
  if (currentDownloadInfo.fileSize > 64 * 1024 * 1024) {
    const link = document.createElement('a');
    link.href = directUrl;
    link.download = filename;
    link.click();
    return;
  }

  // If already fetched and cached as blob, download instantly
  if (currentDownloadInfo.blob) {
    const blobUrl = URL.createObjectURL(currentDownloadInfo.blob);
    const a = document.createElement('a');
    a.href = blobUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(blobUrl), 10000);
    return;
  }

  btn.classList.add('loading');
  btn.disabled = true;
  btnText.textContent = 'Đang tải về máy: 0%...';

  try {
    const response = await fetch(currentDownloadInfo.url);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);

    const contentLength = response.headers.get('content-length');
    const totalBytes = contentLength ? parseInt(contentLength, 10) : 0;

    let receivedBytes = 0;
    const reader = response.body.getReader();
    const chunks = [];

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(value);
      receivedBytes += value.length;
      if (totalBytes > 0) {
        const pct = Math.min(99, Math.round((receivedBytes / totalBytes) * 100));
        btnText.textContent = `Đang tải về: ${pct}%...`;
      } else {
        const mb = (receivedBytes / (1024 * 1024)).toFixed(1);
        btnText.textContent = `Đang tải: ${mb} MB...`;
      }
    }

    const blob = new Blob(chunks, { type: 'video/mp4' });
    currentDownloadInfo.blob = blob;

    btnText.textContent = '💾 Đang lưu file...';

    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = blobUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(blobUrl), 10000);

    btnText.textContent = '✅ Đã Tải Xong!';
    setTimeout(() => {
      btnText.textContent = 'Tải Lại Video (MP4)';
      btn.disabled = false;
      btn.classList.remove('loading');
    }, 2500);

  } catch (err) {
    console.warn('Lỗi tải video bằng Blob, mở link tải trực tiếp:', err);
    btnText.textContent = 'Tải Video Về Máy (MP4)';
    btn.disabled = false;
    btn.classList.remove('loading');

    // Fallback: trigger direct link navigation
    const a = document.createElement('a');
    a.href = directUrl;
    a.download = filename;
    a.target = '_blank';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }
}

async function shareVideo() {
  if (!currentDownloadInfo.url) return;
  const filename = currentDownloadInfo.filename || 'StyleFit_Synced.mp4';

  // Check if Web Share API with files is supported (iOS Safari / Android Chrome)
  if (navigator.canShare) {
    try {
      let fileToShare = null;
      if (currentDownloadInfo.blob) {
        fileToShare = new File([currentDownloadInfo.blob], filename, { type: 'video/mp4' });
      } else {
        if (el.btnShare) el.btnShare.textContent = '⏳ Đang chuẩn bị file...';
        const res = await fetch(currentDownloadInfo.url);
        const blob = await res.blob();
        currentDownloadInfo.blob = blob;
        fileToShare = new File([blob], filename, { type: 'video/mp4' });
        if (el.btnShare) el.btnShare.innerHTML = '<span class="btn-icon">📱</span><span>Lưu Vào Thư Viện / Đăng TikTok</span>';
      }

      if (fileToShare && navigator.canShare({ files: [fileToShare] })) {
        await navigator.share({
          files: [fileToShare],
          title: 'Video StyleFit Step Dance',
          text: 'Video nhảy ghép nhạc chuẩn StyleFit'
        });
        return;
      }
    } catch (err) {
      if (err.name !== 'AbortError') {
        console.warn('Native share failed:', err);
      } else {
        return;
      }
    }
  }

  // Fallback to regular download
  downloadSyncedVideo();
}

async function openInCapCut() {
  if (!currentDownloadInfo.url) return;
  const btn = document.getElementById('btnCapCut');
  const btnText = document.getElementById('capcutBtnText');
  const origText = btnText ? btnText.textContent : 'Mở Sửa Tiếp Bằng CapCut 📱';
  const filename = currentDownloadInfo.filename || `StyleFit_${Date.now()}.mp4`;

  // Check if Web Share API with files is supported (mobile phones)
  if (navigator.canShare) {
    try {
      let fileToShare = null;
      if (currentDownloadInfo.blob) {
        fileToShare = new File([currentDownloadInfo.blob], filename, { type: 'video/mp4' });
      } else {
        if (btnText) btnText.textContent = '⏳ Đang nạp video...';
        const res = await fetch(currentDownloadInfo.url);
        const blob = await res.blob();
        currentDownloadInfo.blob = blob;
        fileToShare = new File([blob], filename, { type: 'video/mp4' });
        if (btnText) btnText.textContent = origText;
      }

      if (fileToShare && navigator.canShare({ files: [fileToShare] })) {
        await navigator.share({
          files: [fileToShare],
          title: 'StyleFit - Mở Bằng CapCut',
          text: 'Chuyển video vào CapCut mở dự án mới sửa tiếp'
        });
        return;
      }
    } catch (err) {
      if (err.name !== 'AbortError') {
        console.warn('CapCut share failed:', err);
      } else {
        return;
      }
    }
  }

  // Fallback for Desktop / non-share browsers
  showCapCutDesktopGuide();
}

function showCapCutDesktopGuide() {
  // Download video if not already downloaded
  downloadSyncedVideo();

  // Create friendly guide modal
  const existingModal = document.getElementById('capcutGuideModal');
  if (existingModal) existingModal.remove();

  const modal = document.createElement('div');
  modal.id = 'capcutGuideModal';
  modal.style.cssText = `
    position: fixed;
    inset: 0;
    z-index: 99999;
    display: flex;
    align-items: center;
    justify-content: center;
    background: rgba(0,0,0,0.75);
    backdrop-filter: blur(6px);
    padding: 16px;
  `;

  modal.innerHTML = `
    <div style="background: #141721; border: 1px solid rgba(0,229,255,0.4); border-radius: 18px; max-width: 460px; width: 100%; padding: 24px; box-shadow: 0 15px 40px rgba(0,0,0,0.6); color: #fff; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom: 16px;">
        <h3 style="margin:0; font-size: 1.15rem; color: #00E5FF; display:flex; align-items:center; gap:8px;">
          <span>🎬</span> Mở Chỉnh Sửa Trong CapCut
        </h3>
        <button type="button" onclick="document.getElementById('capcutGuideModal').remove()" style="background:transparent; border:none; color:#888; font-size:1.4rem; cursor:pointer; line-height:1;">✕</button>
      </div>

      <div style="font-size: 0.92rem; line-height: 1.6; color: #d0d7de; margin-bottom: 20px;">
        <div style="background: rgba(0,229,255,0.08); border-left: 3px solid #00E5FF; padding: 10px 14px; border-radius: 6px; margin-bottom: 14px;">
          <strong style="color:#fff;">📱 Trên điện thoại (iPhone / Android):</strong><br>
          Mở website <strong>stylefit.vn</strong> trên Safari hoặc Chrome điện thoại, bấm nút <em>"Mở Sửa Tiếp Bằng CapCut"</em> ➔ Menu chia sẻ điện thoại sẽ hiện ra ➔ Chạm vào <strong>CapCut</strong> để mở dự án mới sửa tiếp ngay!
        </div>

        <div style="background: rgba(254,116,9,0.08); border-left: 3px solid #FE7409; padding: 10px 14px; border-radius: 6px;">
          <strong style="color:#fff;">💻 Trên Máy Tính / Laptop:</strong><br>
          Video đang được tải về thư mục <em>Downloads</em> của bạn. Hãy mở <strong>CapCut PC</strong>, bấm <strong>Dự án mới</strong> rồi kéo thả video vào để thêm chữ & hiệu ứng nhé!
        </div>
      </div>

      <div style="display:flex; justify-content:flex-end;">
        <button type="button" onclick="document.getElementById('capcutGuideModal').remove()" style="background: linear-gradient(135deg, #00E5FF, #0091EA); color: #000; font-weight: bold; padding: 10px 22px; border: none; border-radius: 10px; cursor: pointer;">
          Đã Hiểu 👍
        </button>
      </div>
    </div>
  `;

  document.body.appendChild(modal);
}

function resetAll() {
  if (state.isAnalyzing || state.isExporting) return;
  document.body.classList.remove('sync-studio-active');
  state.hasSynced = false;
  state.isHeadphonesMode = false;
  state.backgroundUploadDone = false;
  state.analysisGeneration++;
  stopPreview();
  location.reload();
}

// ==========================================
// HOMEPAGE & BRAND UI CONTROLLERS
// ==========================================

const mobileDrawer = document.getElementById('mobileDrawer');
const btnMenuToggle = document.getElementById('btnMobileMenuToggle');
const btnMenuClose = document.getElementById('btnMobileMenuClose');

if (btnMenuToggle) {
  btnMenuToggle.addEventListener('click', () => {
    if (mobileDrawer) mobileDrawer.classList.add('open');
  });
}

if (btnMenuClose) {
  btnMenuClose.addEventListener('click', closeMobileDrawer);
}

function closeMobileDrawer() {
  if (mobileDrawer) mobileDrawer.classList.remove('open');
}

function switchBranch(branchId, btn) {
  document.querySelectorAll('.branch-tab-btn').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');

  const card1 = document.getElementById('branchThienLoi');
  const card2 = document.getElementById('branchHongBang');

  if (branchId === 'thienloi') {
    if (card1) card1.classList.remove('hidden');
    if (card2) card2.classList.add('hidden');
  } else {
    if (card1) card1.classList.add('hidden');
    if (card2) card2.classList.remove('hidden');
  }
}

function toggleFaq(btn) {
  const item = btn.closest('.faq-item');
  if (!item) return;
  const wasActive = item.classList.contains('active');
  document.querySelectorAll('.faq-item').forEach(i => i.classList.remove('active'));
  if (!wasActive) {
    item.classList.add('active');
  }
}

async function handleLeadSubmit(event) {
  event.preventDefault();
  const name = document.getElementById('leadName')?.value.trim();
  const phone = document.getElementById('leadPhone')?.value.trim();
  const branch = document.getElementById('leadBranch')?.value;
  const time = document.getElementById('leadTime')?.value;
  const goal = document.getElementById('leadGoal')?.value;
  const btn = document.getElementById('btnSubmitLead');
  const feedback = document.getElementById('leadFormFeedback');

  if (!name || !phone) {
    if (feedback) {
      feedback.className = 'form-feedback error';
      feedback.textContent = 'Vui lòng nhập đầy đủ họ tên và số điện thoại!';
      feedback.classList.remove('hidden');
    }
    return;
  }

  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span>⏳ Đang gửi đăng ký...</span>';
  }

  try {
    const res = await fetch('/api/lead', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, phone, branch, time, goal })
    });
    const result = await res.json();
    if (res.ok && result.ok) {
      if (feedback) {
        feedback.className = 'form-feedback success';
        feedback.textContent = result.message || '🎉 Đăng ký thành công! HLV StyleFit sẽ liên hệ hỗ trợ bạn trong 15 phút.';
        feedback.classList.remove('hidden');
      }
      document.getElementById('leadRegisterForm')?.reset();
    } else {
      throw new Error(result.detail || 'Có lỗi xảy ra, vui lòng thử lại.');
    }
  } catch (err) {
    if (feedback) {
      feedback.className = 'form-feedback error';
      feedback.textContent = '⚠️ ' + (err.message || 'Lỗi gửi thông tin. Vui lòng nhắn trực tiếp Zalo HLV!');
      feedback.classList.remove('hidden');
    }
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = '<span class="btn-icon">🚀</span><span>GỬI ĐĂNG KÝ NGAY (GIỮ CHỖ 0Đ)</span>';
    }
  }
}

// Global exposure for HTML onclick attributes
window.closeMobileDrawer = closeMobileDrawer;
window.closeInAppBanner = closeInAppBanner;
window.copyCurrentUrlForBrowser = copyCurrentUrlForBrowser;
window.switchBranch = switchBranch;
window.toggleFaq = toggleFaq;
window.handleLeadSubmit = handleLeadSubmit;
window.downloadSyncedVideo = downloadSyncedVideo;
window.shareVideo = shareVideo;
window.openInCapCut = openInCapCut;
window.resetAll = resetAll;
window.onZoomToggleChange = onZoomToggleChange;
window.onZoomParamChange = onZoomParamChange;
window.resetZoomDefaults = resetZoomDefaults;

function switchSuiteTab(tabKey, btn, autoScroll = false) {
  const tabSync = document.getElementById('tabBtnSync');
  const tabDl = document.getElementById('tabBtnDl');
  const tabDrop = document.getElementById('tabBtnDrop');

  const paneSync = document.getElementById('suitePaneSync');
  const paneDl = document.getElementById('suitePaneDl');
  const paneDrop = document.getElementById('suitePaneDrop');

  [tabSync, tabDl, tabDrop].forEach(t => t && t.classList.remove('active'));
  [paneSync, paneDl, paneDrop].forEach(p => {
    if (p) {
      p.classList.add('hidden');
      p.classList.remove('active');
    }
  });

  if (tabKey === 'sync') {
    if (tabSync) tabSync.classList.add('active');
    if (paneSync) {
      paneSync.classList.remove('hidden');
      paneSync.classList.add('active');
    }
  } else if (tabKey === 'dl') {
    if (tabDl) tabDl.classList.add('active');
    if (paneDl) {
      paneDl.classList.remove('hidden');
      paneDl.classList.add('active');
    }
  } else if (tabKey === 'drop') {
    if (tabDrop) tabDrop.classList.add('active');
    if (paneDrop) {
      paneDrop.classList.remove('hidden');
      paneDrop.classList.add('active');
    }
  }

  if (autoScroll || (btn && !btn.classList.contains('suite-tab-btn'))) {
    const suite = document.getElementById('studio-suite');
    if (suite) {
      suite.scrollIntoView({ behavior: 'smooth' });
    }
  }
}
window.switchSuiteTab = switchSuiteTab;

function handleSuiteHashRouting() {
  const hash = window.location.hash;
  if (hash === '#tai-nhac') {
    switchSuiteTab('dl', null, true);
  } else if (hash === '#airdrop' || hash === '#drop') {
    switchSuiteTab('drop', null, true);
  } else if (hash === '#ghep-nhac') {
    switchSuiteTab('sync', null, true);
  }
}

document.addEventListener('DOMContentLoaded', handleSuiteHashRouting);
window.addEventListener('hashchange', handleSuiteHashRouting);

// Auto-load video transferred from StyleFit Drop standalone tool
async function checkDropFileUrlParam() {
  const params = new URLSearchParams(window.location.search);
  const dropFile = params.get('drop_file');
  const dropName = params.get('drop_name') || 'video-nhay.mp4';
  if (dropFile) {
    try {
      console.log('[StyleFit Sync] Loading video received from Drop:', dropFile);
      const res = await fetch(dropFile);
      if (res.ok) {
        const blob = await res.blob();
        const file = new File([blob], dropName, { type: blob.type || 'video/mp4' });
        await handleFileSelect('Nhay', file);
        switchSuiteTab('sync', null, true);
      }
    } catch (e) {
      console.warn('[StyleFit Sync] Could not auto-load drop video:', e);
    }
  }
}
document.addEventListener('DOMContentLoaded', checkDropFileUrlParam);

/* ==========================================================================
   STYLEFIT SAVEFROM MEDIA DOWNLOADER LOGIC
   ========================================================================== */

let currentMediaData = null;

function initMediaDownloader() {
  const urlInput = document.getElementById('downloaderUrlInput');
  const btnFetch = document.getElementById('btnFetchMedia');
  const btnPaste = document.getElementById('btnPasteUrl');
  const btnClear = document.getElementById('btnClearUrl');

  if (!urlInput || !btnFetch) return;

  // Toggle clear button on input change
  urlInput.addEventListener('input', () => {
    if (btnClear) {
      if (urlInput.value.trim().length > 0) {
        btnClear.classList.remove('hidden');
      } else {
        btnClear.classList.add('hidden');
      }
    }
  });

  // Clear button click
  btnClear?.addEventListener('click', () => {
    urlInput.value = '';
    btnClear.classList.add('hidden');
    urlInput.focus();
    hideDownloaderAlert();
    document.getElementById('downloaderResult')?.classList.add('hidden');
  });

  // Paste button click
  btnPaste?.addEventListener('click', async () => {
    try {
      if (navigator.clipboard && navigator.clipboard.readText) {
        const text = await navigator.clipboard.readText();
        if (text && text.trim()) {
          urlInput.value = text.trim();
          btnClear?.classList.remove('hidden');
          handleFetchMedia();
        }
      } else {
        urlInput.focus();
        showDownloaderAlert('Vui lòng dùng phím Ctrl + V (hoặc giữ màn hình chọn Dán) trên thiết bị của bạn.', 'Không thể đọc clipboard:');
      }
    } catch (err) {
      urlInput.focus();
      showDownloaderAlert('Trình duyệt chưa cấp quyền đọc clipboard. Vui lòng dán trực tiếp vào ô nhập!', 'Lưu ý:');
    }
  });

  // Enter key press
  urlInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      handleFetchMedia();
    }
  });

  // Submit button click
  btnFetch.addEventListener('click', handleFetchMedia);
}

function showDownloaderAlert(text, title = 'Thông báo:') {
  const alertBox = document.getElementById('downloaderAlert');
  const alertTitle = document.getElementById('downloaderAlertTitle');
  const alertText = document.getElementById('downloaderAlertText');
  if (!alertBox || !alertText) return;

  if (alertTitle) alertTitle.textContent = title;
  alertText.textContent = text;
  alertBox.classList.remove('hidden');
}

function hideDownloaderAlert() {
  const alertBox = document.getElementById('downloaderAlert');
  if (alertBox) alertBox.classList.add('hidden');
}

function switchDownloaderTab(tab) {
  const tabAudio = document.getElementById('tabBtnAudio');
  const tabVideo = document.getElementById('tabBtnVideo');
  const audioList = document.getElementById('audioFormatsContainer');
  const videoList = document.getElementById('videoFormatsContainer');

  if (tab === 'audio') {
    tabAudio?.classList.add('active');
    tabVideo?.classList.remove('active');
    audioList?.classList.remove('hidden');
    videoList?.classList.add('hidden');
  } else {
    tabVideo?.classList.add('active');
    tabAudio?.classList.remove('active');
    videoList?.classList.remove('hidden');
    audioList?.classList.add('hidden');
  }
}

async function handleFetchMedia() {
  const urlInput = document.getElementById('downloaderUrlInput');
  const btnFetch = document.getElementById('btnFetchMedia');
  const loadingBox = document.getElementById('downloaderLoading');
  const resultCard = document.getElementById('downloaderResult');

  const rawUrl = urlInput?.value.trim();
  if (!rawUrl) {
    showDownloaderAlert('Vui lòng dán đường link YouTube, Facebook, SoundCloud hoặc Spotify vào ô nhập.', 'Chưa nhập link:');
    urlInput?.focus();
    return;
  }

  // Validate supported domain on client
  const lower = rawUrl.toLowerCase();
  const isSupported = ['youtube.com', 'youtu.be', 'soundcloud.com', 'facebook.com', 'fb.watch', 'fb.com', 'spotify.com', 'spotify.link', 'spoti.fi'].some(d => lower.includes(d));
  if (!isSupported) {
    showDownloaderAlert('Hệ thống hiện hỗ trợ link từ YouTube, Facebook (Reels/Video), SoundCloud và Spotify (từng bài hát). Vui lòng kiểm tra lại!', 'Nền tảng chưa hỗ trợ:');
    return;
  }

  hideDownloaderAlert();
  resultCard?.classList.add('hidden');
  loadingBox?.classList.remove('hidden');

  if (btnFetch) {
    btnFetch.disabled = true;
    btnFetch.innerHTML = '<span class="btn-fetch-text">ĐANG QUÉT...</span><span class="btn-fetch-icon">⏳</span>';
  }

  try {
    const res = await fetch('/api/downloader/info', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url: rawUrl })
    });

    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || 'Không thể lấy thông tin bài hát/video. Vui lòng thử lại sau.');
    }

    currentMediaData = data;
    renderMediaResult(data);

  } catch (err) {
    showDownloaderAlert(err.message || 'Đã có lỗi xảy ra khi phân tích liên kết.', 'Lỗi tải:');
  } finally {
    loadingBox?.classList.add('hidden');
    if (btnFetch) {
      btnFetch.disabled = false;
      btnFetch.innerHTML = '<span class="btn-fetch-text">LẤY LINK TẢI</span><span class="btn-fetch-icon">⚡</span>';
    }
  }
}

function renderMediaResult(data) {
  const resultCard = document.getElementById('downloaderResult');
  const thumbImg = document.getElementById('resultThumb');
  const durationBadge = document.getElementById('resultDuration');
  const platformBadge = document.getElementById('resultPlatformBadge');
  const titleEl = document.getElementById('resultTitle');
  const authorEl = document.getElementById('resultAuthor');
  const audioList = document.getElementById('audioFormatsContainer');
  const videoList = document.getElementById('videoFormatsContainer');
  const tabVideo = document.getElementById('tabBtnVideo');

  if (!resultCard) return;

  // Set meta
  if (thumbImg) thumbImg.src = data.thumbnail || 'stylefit-logo.svg';
  if (durationBadge) durationBadge.textContent = data.duration_formatted || 'N/A';
  if (titleEl) titleEl.textContent = data.title || 'Bài hát / Video';
  if (authorEl) authorEl.textContent = '👤 ' + (data.uploader || 'StyleFit Audio');

  // Platform icon
  if (platformBadge) {
    if (data.platform === 'youtube') {
      platformBadge.innerHTML = '▶️ YouTube';
      platformBadge.style.color = '#FF0000';
    } else if (data.platform === 'facebook') {
      platformBadge.innerHTML = '📘 Facebook';
      platformBadge.style.color = '#1877F2';
    } else if (data.platform === 'soundcloud') {
      platformBadge.innerHTML = '☁️ SoundCloud';
      platformBadge.style.color = '#FF5500';
    } else if (data.platform === 'spotify') {
      platformBadge.innerHTML = '🟢 Spotify';
      platformBadge.style.color = '#1DB954';
    }
  }

  // Hide or show Video tab
  const hasVideo = data.video_options && data.video_options.length > 0;
  if (tabVideo) {
    if (hasVideo) {
      tabVideo.style.display = 'inline-block';
    } else {
      tabVideo.style.display = 'none';
    }
  }

  // Render Audio Formats
  if (audioList) {
    audioList.innerHTML = '';
    (data.audio_options || []).forEach(opt => {
      const row = document.createElement('div');
      row.className = 'format-item-row';
      row.innerHTML = `
        <div class="format-info-left">
          <div class="format-name-box">
            <span class="format-title">${opt.label}</span>
            ${opt.badge ? `<span class="format-badge-tag rec">${opt.badge}</span>` : ''}
          </div>
          <span class="format-subtext">${opt.sublabel}</span>
        </div>
        <button type="button" class="btn-trigger-dl" onclick="triggerMediaDownload('${encodeURIComponent(data.url)}', '${opt.format_id}', this)">
          <span>Tải Ngay</span>
          <span>📥</span>
        </button>
      `;
      audioList.appendChild(row);
    });
  }

  // Render Video Formats
  if (videoList) {
    videoList.innerHTML = '';
    if (hasVideo) {
      data.video_options.forEach(opt => {
        const row = document.createElement('div');
        row.className = 'format-item-row';
        const badgeClass = opt.badge === 'FULL HD' ? 'fhd' : (opt.badge === 'PHỔ BIẾN' ? 'pop' : 'rec');
        row.innerHTML = `
          <div class="format-info-left">
            <div class="format-name-box">
              <span class="format-title">${opt.label}</span>
              ${opt.badge ? `<span class="format-badge-tag ${badgeClass}">${opt.badge}</span>` : ''}
            </div>
            <span class="format-subtext">${opt.sublabel}</span>
          </div>
          <button type="button" class="btn-trigger-dl" onclick="triggerMediaDownload('${encodeURIComponent(data.url)}', '${opt.format_id}', this)">
            <span>Tải Video</span>
            <span>🎬</span>
          </button>
        `;
        videoList.appendChild(row);
      });
    }
  }

  // Default to audio tab
  switchDownloaderTab('audio');

  // Reveal card with smooth scroll
  resultCard.classList.remove('hidden');
  resultCard.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

async function triggerMediaDownload(encodedUrl, formatId, btnEl) {
  const url = decodeURIComponent(encodedUrl);
  const progressBanner = document.getElementById('downloaderProgressBanner');

  if (btnEl) {
    btnEl.classList.add('processing');
    btnEl.innerHTML = '<span>Đang xuất...</span> <span>⏳</span>';
  }

  if (progressBanner) {
    progressBanner.classList.remove('hidden');
  }

  const downloadUrl = `/api/downloader/download?url=${encodeURIComponent(url)}&format_id=${encodeURIComponent(formatId)}`;

  try {
    const res = await fetch(downloadUrl);
    if (!res.ok) {
      const errJson = await res.json().catch(() => ({}));
      throw new Error(errJson.detail || `Máy chủ báo lỗi: ${res.status}`);
    }

    const disposition = res.headers.get('content-disposition') || '';
    let filename = formatId.startsWith('video') ? 'StyleFit_Video.mp4' : 'StyleFit_Audio.mp3';
    const matchUtf8 = disposition.match(/filename\*=UTF-8''([^;]+)/i);
    if (matchUtf8) {
      filename = decodeURIComponent(matchUtf8[1]);
    } else {
      const matchAscii = disposition.match(/filename="([^"]+)"/i);
      if (matchAscii) filename = matchAscii[1];
    }

    const blob = await res.blob();
    const blobUrl = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = blobUrl;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => window.URL.revokeObjectURL(blobUrl), 15000);

  } catch (err) {
    console.error('Lỗi tải file:', err);
    showDownloaderAlert(err.message || 'Không thể tải file về máy. Vui lòng kiểm tra lại liên kết hoặc thử lại sau vài giây!', 'Lỗi tải file:');
  } finally {
    if (btnEl) {
      btnEl.classList.remove('processing');
      btnEl.innerHTML = formatId.startsWith('video') ? '<span>Tải Video</span> <span>🎬</span>' : '<span>Tải Ngay</span> <span>📥</span>';
    }
    if (progressBanner) {
      progressBanner.classList.add('hidden');
    }
  }
}

// Initialize on DOM ready
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => {
    initMediaDownloader();
    initMobileQuickBar();
  });
} else {
  initMediaDownloader();
  initMobileQuickBar();
}

// Global exposure
window.switchDownloaderTab = switchDownloaderTab;
window.hideDownloaderAlert = hideDownloaderAlert;
window.triggerMediaDownload = triggerMediaDownload;

// Floating Mobile Quick Bar Scroll Listener
function initMobileQuickBar() {
  const quickBar = document.getElementById('mobileQuickBar');
  if (!quickBar) return;
  
  let ticking = false;
  window.addEventListener('scroll', () => {
    if (!ticking) {
      window.requestAnimationFrame(() => {
        if (window.scrollY > 300 && window.innerWidth <= 768) {
          quickBar.classList.add('visible');
        } else {
          quickBar.classList.remove('visible');
        }
        ticking = false;
      });
      ticking = true;
    }
  }, { passive: true });
}


