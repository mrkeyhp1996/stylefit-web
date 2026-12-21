import math
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

WINGET_FFMPEG_BIN = Path(
    r"C:\Users\PC\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-full_build\bin"
)


def _find_tool(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    candidate = WINGET_FFMPEG_BIN / f"{name}.exe"
    if candidate.exists():
        return str(candidate)
    return name


def get_media_duration(file_path: Path) -> float:
    ffprobe = _find_tool("ffprobe")
    cmd = [
        ffprobe,
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(file_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    if res.returncode == 0 and res.stdout.strip():
        try:
            val = float(res.stdout.strip())
            if math.isfinite(val) and val > 0:
                return val
        except ValueError:
            pass
    return 0.0


def detect_bpm_and_duration(file_path: Path) -> dict:
    """
    Decode audio with FFmpeg and estimate BPM using kick-band onset autocorrelation
    tuned for fitness / StepHi / Remix tracks (90-175 BPM).
    """
    ffmpeg = _find_tool("ffmpeg")
    duration = get_media_duration(file_path)

    sr = 22050
    start_sec = 10.0 if duration > 50.0 else 0.0
    read_sec = min(120.0, max(15.0, duration - start_sec)) if duration > 0 else 120.0

    cmd = [
        ffmpeg,
        "-v", "error",
        "-ss", f"{start_sec:.2f}",
        "-t", f"{read_sec:.2f}",
        "-i", str(file_path),
        "-vn",
        "-ac", "1",
        "-ar", str(sr),
        "-f", "f32le",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=45)
    if proc.returncode != 0 or len(proc.stdout) < sr * 4:
        return {"bpm": 128.0, "duration_sec": round(duration, 2), "confidence": 0.0}

    samples = np.frombuffer(proc.stdout, dtype=np.float32)
    if samples.size < sr * 4:
        return {"bpm": 128.0, "duration_sec": round(duration, 2), "confidence": 0.0}

    # Kick drum & low-mid rhythmic transient energy (45 - 240 Hz)
    sos_kick = butter(4, [45, 240], btype="bandpass", fs=sr, output="sos")
    kick = sosfilt(sos_kick, samples)

    # Full-band percussion blend (240 - 3000 Hz)
    sos_perc = butter(3, [240, 3000], btype="bandpass", fs=sr, output="sos")
    perc = sosfilt(sos_perc, samples)

    hop = 256
    n_frames = (samples.size // hop)
    if n_frames < 200:
        return {"bpm": 128.0, "duration_sec": round(duration, 2), "confidence": 0.0}

    kick_frames = np.abs(kick[: n_frames * hop].reshape(n_frames, hop)).mean(axis=1)
    perc_frames = np.abs(perc[: n_frames * hop].reshape(n_frames, hop)).mean(axis=1)

    onset_kick = np.maximum(0.0, np.diff(kick_frames, prepend=kick_frames[0]))
    onset_perc = np.maximum(0.0, np.diff(perc_frames, prepend=perc_frames[0]))
    onset = 0.72 * onset_kick + 0.28 * onset_perc

    onset -= np.mean(onset)
    std = float(np.std(onset))
    if std < 1e-8:
        return {"bpm": 128.0, "duration_sec": round(duration, 2), "confidence": 0.0}
    onset /= std

    # Autocorrelation via FFT
    n_fft = 1 << (2 * n_frames - 1).bit_length()
    spec = np.fft.rfft(onset, n=n_fft)
    acf = np.fft.irfft(spec * np.conj(spec), n=n_fft)[:n_frames]
    acf /= np.maximum(acf[0], 1e-8)

    frame_rate = sr / hop
    min_bpm, max_bpm = 72.0, 180.0
    min_lag = max(1, int(round(frame_rate * 60.0 / max_bpm)))
    max_lag = min(n_frames - 2, int(round(frame_rate * 60.0 / min_bpm)))
    if max_lag <= min_lag:
        return {"bpm": 128.0, "duration_sec": round(duration, 2), "confidence": 0.0}

    lags = np.arange(min_lag, max_lag + 1)
    bpms = (frame_rate * 60.0) / lags
    scores = acf[lags].copy()

    # Fitness/EDM prior centered at 128 BPM to reduce half/double-time ambiguity
    prior = np.exp(-0.5 * ((np.log2(bpms / 128.0)) / 0.42) ** 2)
    weighted = scores * prior

    best_idx = int(np.argmax(weighted))
    best_lag = int(lags[best_idx])
    best_bpm = float(bpms[best_idx])

    # Parabolic interpolation around best_lag for sub-frame BPM precision
    if 1 <= best_lag < len(acf) - 1:
        y0, y1, y2 = float(acf[best_lag - 1]), float(acf[best_lag]), float(acf[best_lag + 1])
        denom = y0 - 2.0 * y1 + y2
        if abs(denom) > 1e-9:
            delta = max(-0.5, min(0.5, 0.5 * (y0 - y2) / denom))
            best_bpm = (frame_rate * 60.0) / (best_lag + delta)

    # Fold half-tempo up into normal fitness range (e.g. 66 -> 132)
    if best_bpm < 92.0 and (best_bpm * 2.0) <= 170.0:
        best_bpm *= 2.0

    confidence = max(0.0, min(1.0, float(scores[best_idx])))
    return {
        "bpm": round(best_bpm, 1),
        "duration_sec": round(duration, 2),
        "confidence": round(confidence, 3),
    }


def render_tempo_audio(
    input_path: Path,
    output_path: Path,
    tempo_ratio: float = 1.0,
    semitones: float = 0.0,
    normalize_loudness: bool = True,
    out_format: str = "mp3",
    start_sec: float | None = None,
    end_sec: float | None = None,
) -> Path:
    """
    Time-stretch and/or pitch-shift audio (optionally trimmed to [start_sec, end_sec])
    using FFmpeg librubberband preserving transient punch and vocal formants,
    optionally normalized to -14 LUFS.
    """
    ffmpeg = _find_tool("ffmpeg")
    tempo = max(0.5, min(2.0, float(tempo_ratio)))
    semi = max(-6.0, min(6.0, float(semitones)))
    pitch_factor = 2.0 ** (semi / 12.0)

    trim_start = max(0.0, float(start_sec)) if start_sec is not None else None
    trim_end = max(0.0, float(end_sec)) if end_sec is not None else None
    trim_dur = None
    if trim_start is not None and trim_end is not None and trim_end > trim_start + 0.2:
        trim_dur = trim_end - trim_start
    elif trim_end is not None and trim_start is None and trim_end > 0.2:
        trim_start = 0.0
        trim_dur = trim_end

    af_parts = [
        (
            f"rubberband=tempo={tempo:.6f}:pitch={pitch_factor:.6f}"
            ":transients=crisp:detector=compound:phase=laminar"
            ":formant=preserved:pitchq=quality:channels=together"
        )
    ]
    if normalize_loudness:
        af_parts.append("loudnorm=I=-14:TP=-1.5:LRA=11")

    af_chain = ",".join(af_parts)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    cmd = [ffmpeg, "-y"]
    if trim_start is not None and trim_start > 0:
        cmd.extend(["-ss", f"{trim_start:.3f}"])
    if trim_dur is not None:
        cmd.extend(["-t", f"{trim_dur:.3f}"])
    cmd.extend(["-i", str(input_path), "-vn", "-af", af_chain])

    fmt = out_format.lower()
    if fmt == "wav":
        cmd.extend(["-c:a", "pcm_s16le", str(output_path)])
    elif fmt == "m4a":
        cmd.extend(["-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", str(output_path)])
    else:
        cmd.extend(["-c:a", "libmp3lame", "-b:a", "320k", "-ar", "44100", str(output_path)])

    res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if res.returncode != 0 or not output_path.exists() or output_path.stat().st_size == 0:
        err_tail = (res.stderr or "")[-400:]
        raise RuntimeError(f"FFmpeg rubberband render failed: {err_tail}")
    return output_path
