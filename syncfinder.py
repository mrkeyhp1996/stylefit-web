"""
StyleFit sync finder.

Convention (used everywhere, UI + server):
    offset_ms > 0  -> the original music must START `offset_ms` AFTER the beginning
                      of the dance video (dance video has extra lead-in before the music).
    offset_ms < 0  -> the original music must be TRIMMED by |offset_ms| from its start
                      (original has extra lead-in the dance video does not contain).

i.e. dance[t] ~= original[t - offset].
"""
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from collections import OrderedDict
from threading import Lock
import numpy as np
from scipy import signal
from media_audio import select_audio_stream, AudioError

SR = 8000
MAX_AUTO_SECONDS = 600
_AUDIO_CACHE = OrderedDict()
_CACHE_LOCK = Lock()
_CACHE_BYTES = 64 * 1024 * 1024


def decode_audio(path, sr=SR):
    """Decode any media file to mono float32 at `sr` using ffmpeg with maximum multi-thread speed."""
    st = Path(path).stat()
    key = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, sr)
    with _CACHE_LOCK:
        if key in _AUDIO_CACHE:
            _AUDIO_CACHE.move_to_end(key)
            return _AUDIO_CACHE[key]
    track = select_audio_stream(path)
    cmd = ["ffmpeg", "-v", "error", "-threads", "2", "-i", str(path), "-map", f"0:{track}", "-t", str(MAX_AUTO_SECONDS + 1), "-vn", "-sn", "-ac", "1",
           "-ar", str(sr), "-f", "f32le", "-"]
    out = subprocess.run(cmd, capture_output=True, timeout=300)
    # If ffmpeg returned non-zero due to truncated end, but still decoded at least 2 seconds of audio, keep it!
    if not out.stdout or (out.returncode != 0 and len(out.stdout) < sr * 4 * 2):
        raise AudioError('Không đọc được âm thanh. Tệp có thể chưa tải đủ hoặc bị hỏng; hãy xuất lại với âm thanh AAC.')
    if len(out.stdout) > int(sr * (MAX_AUTO_SECONDS + .25)) * 4:
        raise AudioError("Tự động căn nhịp hỗ trợ tối đa 10 phút mỗi tệp để bảo vệ RAM. Hãy cắt ngắn hoặc đặt mốc Nhịp 1 thủ công.")
    samples = np.frombuffer(out.stdout, dtype=np.float32).copy()
    if len(samples) < sr // 2 or not np.all(np.isfinite(samples)):
        raise AudioError('Âm thanh quá ngắn hoặc không hợp lệ (cần ít nhất 0,5 giây).')
    samples.setflags(write=False)
    with _CACHE_LOCK:
        if samples.nbytes <= _CACHE_BYTES // 2:
            _AUDIO_CACHE[key] = samples
            while sum(x.nbytes for x in _AUDIO_CACHE.values()) > _CACHE_BYTES or len(_AUDIO_CACHE) > 6:
                _AUDIO_CACHE.popitem(last=False)
    return samples


def _prep(x, sr=SR):
    """Band-pass (music body) filter robust to phone mic room reverb & EQ."""
    sos = signal.butter(4, [120, 3200], btype="band", fs=sr, output="sos")
    x = signal.sosfiltfilt(sos, x)
    x = x - np.mean(x)
    return x


def extract_peaks(samples, num_bins=500):
    """Compute normalized peak amplitudes (0.0 to 1.0) for visual waveform display."""
    if len(samples) == 0:
        return [0.0] * num_bins
    bin_size = len(samples) // num_bins
    if bin_size == 0:
        return [round(float(abs(s)), 3) for s in samples[:num_bins]]
    matrix = np.abs(samples[:num_bins * bin_size]).reshape((num_bins, bin_size))
    peaks = np.max(matrix, axis=1)
    m = float(np.max(peaks)) if np.max(peaks) > 0 else 1.0
    return [round(float(p / m), 3) for p in peaks]


def _safe_local_lag(a, b, a_start, win, expected_lag, search):
    """Locally estimate lag around expected_lag for dance window [a_start, a_start+win)."""
    if a_start < 0 or a_start + win > len(a):
        return None
    b_start = a_start - expected_lag - search
    b_end = a_start + win - expected_lag + search
    if b_start < 0 or b_end > len(b):
        return None
    b_seg = b[b_start:b_end]
    if len(b_seg) != win + 2 * search:
        return None
    seg = a[a_start:a_start + win]
    c = signal.correlate(b_seg, seg, mode="valid")
    k = int(np.argmax(c))
    c_mean = float(np.mean(c))
    c_std = float(np.std(c)) + 1e-9
    if (c[k] - c_mean) / c_std < 2.5:
        return None
    local_delta = k - search
    return expected_lag - local_delta


def _drift(a, b, lag, sr, win_s=10, search_s=0.3):
    win = int(win_s * sr)
    search = int(search_s * sr)
    n, m = len(a), len(b)
    lo = max(0, lag)
    hi = min(n, m + lag)
    if hi - lo < win * 2 + sr:
        return None
    l1 = _safe_local_lag(a, b, lo + sr, win, lag, search)
    l2 = _safe_local_lag(a, b, hi - win - sr, win, lag, search)
    if l1 is None or l2 is None:
        return None
    d = float((l2 - l1) / sr * 1000.0)
    if abs(d) > 600.0:
        return None
    return d


def find_offset(dance_path, original_path, sr=SR):
    """
    Robust multi-feature audio synchronizer for dance videos in gym environments.
    Combines:
      1) Partial-whitened bandpass cross-correlation (fine acoustic detail)
      2) Rhythmic low-frequency envelope correlation (tempo/drums, reverb-immune)
    """
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_dance = pool.submit(decode_audio, dance_path, sr)
        f_orig  = pool.submit(decode_audio, original_path, sr)
        dance_raw = f_dance.result()
        orig_raw  = f_orig.result()

    # 1. Bandpass filter 120 - 3200 Hz
    dance_band = _prep(dance_raw, sr)
    orig_band  = _prep(orig_raw, sr)

    n, m = len(dance_band), len(orig_band)
    nfft = 1 << int(np.ceil(np.log2(n + m)))
    D_band = np.fft.rfft(dance_band, nfft)
    O_band = np.fft.rfft(orig_band, nfft)
    R_band = D_band * np.conj(O_band)

    # Partial PHAT whitening (beta = 0.5)
    R_phat = R_band / (np.abs(R_band)**0.5 + 1e-9)
    cc_band = np.fft.irfft(R_phat, nfft)
    lags = np.arange(-(m - 1), n)
    cc_band = np.concatenate((cc_band[nfft - (m - 1):], cc_band[:n]))

    # Overlap bounds
    a0 = np.maximum(0, lags)
    a1 = np.minimum(n, m + lags)
    overlap = a1 - a0
    min_overlap = min(min(n, m) * 0.6, max(3.0 * sr, min(n, m) * 0.20))
    valid = overlap >= min_overlap

    # Overlap weighting so small boundary edge slivers cannot falsely beat full-clip overlap
    overlap_weight = (overlap[valid] / min(n, m)) ** 0.5
    score_band = np.full(len(lags), -np.inf)
    score_band[valid] = cc_band[valid] * overlap_weight

    dance_rms = float(np.sqrt(np.mean(dance_raw**2)))
    orig_rms  = float(np.sqrt(np.mean(orig_raw**2)))

    # 2. Rhythmic energy envelope correlation (15 Hz lowpass)
    sos_lp = signal.butter(3, 15.0, btype="low", fs=sr, output="sos")
    dance_env = signal.sosfiltfilt(sos_lp, np.abs(dance_band))
    orig_env  = signal.sosfiltfilt(sos_lp, np.abs(orig_band))
    dance_env = (dance_env - np.mean(dance_env)) / (np.std(dance_env) + 1e-9)
    orig_env  = (orig_env - np.mean(orig_env)) / (np.std(orig_env) + 1e-9)

    D_env = np.fft.rfft(dance_env, nfft)
    O_env = np.fft.rfft(orig_env, nfft)
    cc_env = np.fft.irfft(D_env * np.conj(O_env), nfft)
    cc_env = np.concatenate((cc_env[nfft - (m - 1):], cc_env[:n]))

    # Accurate Overlap Energy Normalization (Pearson Correlation)
    # Normalized strictly using envelope energies in the overlap window via cumulative sums
    d_sq = np.pad(dance_env**2, (1, 0))
    o_sq = np.pad(orig_env**2, (1, 0))
    cs_d = np.cumsum(d_sq)
    cs_o = np.cumsum(o_sq)

    # Overlap intervals: dance [a0, a1), goc [b0, b1) where b0 = a0 - lag, b1 = a1 - lag
    b0 = a0 - lags
    b1 = a1 - lags
    energy_d = np.maximum(1e-6, cs_d[a1[valid]] - cs_d[a0[valid]])
    energy_o = np.maximum(1e-6, cs_o[b1[valid]] - cs_o[b0[valid]])
    norm_denom = np.sqrt(energy_d * energy_o)

    # Normalized Envelope Correlation (-1.0 to 1.0)
    score_env = np.full(len(lags), -np.inf)
    score_env[valid] = np.clip(cc_env[valid] / norm_denom, -1.0, 1.0) * overlap_weight
    max_env_r = float(np.max(score_env[valid])) if np.any(valid) else 0.0

    # Bandpass PHAT standardized score
    s_std = float(np.std(score_band[valid])) + 1e-9
    score_band_norm = (score_band - float(np.mean(score_band[valid]))) / s_std

    # Env standardized score
    e_std = float(np.std(score_env[valid])) + 1e-9
    score_env_norm = (score_env - float(np.mean(score_env[valid]))) / e_std

    combined = np.full(len(lags), -np.inf)
    combined[valid] = score_band_norm[valid] * 0.55 + score_env_norm[valid] * 0.45

    best = int(np.argmax(combined))
    best_lag = int(lags[best])

    # Guard window (400ms) to ensure adjacent dance beat does not count as competing peak
    guard = int(0.4 * sr)
    mask = np.abs(lags - best_lag) > guard
    peak = float(combined[best])
    second = float(np.max(combined[mask & valid])) if np.any(mask & valid) else 0.0
    ratio = float(peak / (second + 1e-9))
    peak_zscore = float(score_band_norm[best])

    # Sub-sample refinement via quadratic interpolation
    if 0 < best < len(combined) - 1 and np.isfinite(combined[best - 1]) and np.isfinite(combined[best + 1]):
        y0, y1, y2 = combined[best - 1], combined[best], combined[best + 1]
        den = (y0 - 2 * y1 + y2)
        frac = 0.5 * (y0 - y2) / den if den != 0 else 0.0
    else:
        frac = 0.0
    offset_ms = float((best_lag + frac) / sr * 1000.0)

    # Drift check
    drift_ms = None
    try:
        drift_ms = _drift(dance_band, orig_band, best_lag, sr)
    except Exception:
        pass

    # True Headphones Mode detection:
    # ONLY trigger if the audio in dance video is basically digital silence (< 0.005)
    # AND cross correlation is completely flat (i.e. truly zero music from speaker)
    is_headphones = bool(dance_rms < 1e-6 or (dance_rms < 0.006 and max_env_r < 0.06 and ratio < 1.12 and peak_zscore < 3.0))
    if orig_rms < 1e-6:
        raise AudioError('Nhạc gốc chỉ có im lặng. Hãy chọn tệp có nhạc.')
    if is_headphones:
        offset_ms = 0.0  # Silence has no meaningful correlation peak; never auto-trim it.
    if is_headphones:
        level = "headphones"
    elif ratio >= 1.25 and max_env_r >= 0.12:
        level = "high"
    elif ratio >= 1.10 or max_env_r >= 0.08:
        level = "medium"
    else:
        level = "low"

    # Independently verify several overlap windows; never auto-stretch uncertain tempo.
    checkpoints = []
    lo = max(0, best_lag)
    hi = min(len(dance_band), len(orig_band) + best_lag)
    win = min(int(4 * sr), max(0, (hi - lo) // 4))
    search = int(.25 * sr)
    if win >= sr and not is_headphones:
        for label, fraction in (("start", .15), ("middle", .5), ("end", .85)):
            pos = int(lo + (hi - lo - win) * fraction)
            local = _safe_local_lag(dance_band, orig_band, pos, win, best_lag, search)
            if local is not None:
                checkpoints.append({"position": label, "videoTime": round(pos / sr, 2),
                                    "offsetMs": round(local / sr * 1000, 1)})
    spread = max((p["offsetMs"] for p in checkpoints), default=offset_ms) - min(
        (p["offsetMs"] for p in checkpoints), default=offset_ms)
    needs_review = level != "high" or len(checkpoints) < 2 or spread > 80 or (drift_ms is not None and abs(drift_ms) > 80)
    candidates = [{"offsetMs": round(offset_ms, 1), "label": "Phương án chính"}]
    rest = valid.copy()
    rest &= np.abs(lags - best_lag) > int(.4 * sr)
    for _ in range(2):
        if not np.any(rest):
            break
        idx = int(np.argmax(np.where(rest, combined, -np.inf)))
        candidates.append({"offsetMs": round(float(lags[idx]) / sr * 1000, 1), "label": "Phương án khác"})
        rest &= np.abs(lags - lags[idx]) > int(.4 * sr)

    return {
        "checkpoints": checkpoints,
        "consistencyMs": round(spread, 1),
        "needs_review": needs_review,
        "candidates": candidates if not is_headphones else [],
        "offset_ms": round(offset_ms, 1),
        "raw_offset_ms": round(offset_ms, 1),
        "confidence_ratio": round(ratio, 2),
        "confidence_level": level,
        "is_headphones": is_headphones,
        "drift_ms": None if drift_ms is None else round(drift_ms, 1),
        "dance_duration": round(float(len(dance_raw) / sr), 2),
        "original_duration": round(float(len(orig_raw) / sr), 2),
        "dance_peaks": extract_peaks(dance_raw, 500),
        "original_peaks": extract_peaks(orig_raw, 500),
    }


def detect_kick_beats(path, sr=SR):
    """
    Detect rhythmic kick drum / bass onsets (in seconds) for CapCut-style Beat-Punch Zoom.
    Uses a bandpass filter (50 - 180 Hz) to isolate strong downbeats without vocal/reverb clutter.
    """
    try:
        y = decode_audio(path, sr=sr)
        if len(y) < sr * 2:
            return []
        sos = signal.butter(3, [50, 180], btype="band", fs=sr, output="sos")
        bass = signal.sosfiltfilt(sos, y)
        env = np.abs(bass)
        hop = 80  # Downsample to 100 fps
        env_down = env[::hop]
        if len(env_down) == 0:
            return []
        std_val = float(np.std(env_down))
        if std_val < 1e-6:
            return []
        min_dist = int(0.30 * (sr / hop))  # Min distance ~180 BPM
        peaks, _ = signal.find_peaks(env_down, distance=min_dist, prominence=std_val * 0.75)
        beat_times = [round(float(p * hop / sr), 3) for p in peaks]
        return beat_times
    except Exception as e:
        print(f"[detect_kick_beats] Warning: {e}")
        return []
