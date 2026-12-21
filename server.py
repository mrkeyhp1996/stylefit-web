import os
import sys
import re
import time
import uuid
import html
import json
import shutil
import math
import contextvars
import threading
import tempfile
import asyncio
import http.client
import subprocess
import urllib.request
import urllib.error
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent

if sys.stdout is None:
    try:
        sys.stdout = open(BASE_DIR / "server.log", "a", encoding="utf-8", buffering=1)
    except Exception:
        pass

if sys.stderr is None:
    try:
        sys.stderr = open(BASE_DIR / "server.log", "a", encoding="utf-8", buffering=1)
    except Exception:
        pass

try:
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if sys.stderr is not None:
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from starlette.responses import Response, RedirectResponse
from starlette.background import BackgroundTask
from pydantic import BaseModel
from urllib.parse import quote

import syncfinder
from syncfinder import find_offset, detect_kick_beats
from media_audio import select_audio_stream, AudioError
from media_downloader import get_media_info, download_media, cleanup_temp_downloads
from tempo_engine import detect_bpm_and_duration, render_tempo_audio
from gphotos_downloader import download_video_from_link

BASE_DIR = Path(__file__).resolve().parent
EXPORTS_DIR = BASE_DIR / "exports"
UPLOADS_DIR = BASE_DIR / "uploads"
IMAGES_DIR = BASE_DIR / "images"
SITE_MEDIA_FILE = BASE_DIR / "site_media.json"
EXPORTS_DIR.mkdir(exist_ok=True)
UPLOADS_DIR.mkdir(exist_ok=True)
IMAGES_DIR.mkdir(exist_ok=True)

KEEP_SECONDS = 2 * 3600  # delete user files after 2 hours (privacy + disk)
BLOCKED_PREFIXES = ("/uploads", "/server.py", "/syncfinder.py", "/.git", "/__pycache__")

# High-performance encoding (CPU i5 12 threads)
LOW_PRIORITY = 0
MEDIA_GATE = asyncio.Semaphore(1)
UPLOAD_LOCKS = [asyncio.Lock() for _ in range(64)]
JOBS = {}
MEDIA_CONTEXT = contextvars.ContextVar("media_context", default={})


async def run_analysis(dance, original):
    async with MEDIA_GATE:
        return await asyncio.to_thread(find_offset, dance, original)


def start_job(work, session_id):
    now = time.time()
    for key, value in list(JOBS.items()):
        if value["status"] != "running" and now - value["created"] > KEEP_SECONDS:
            JOBS.pop(key, None)
    if len(JOBS) >= 128:
        work.close()
        raise HTTPException(503, "Máy chủ đang bận. Hãy thử lại sau.")
    job_id = uuid.uuid4().hex
    job = {
        "status": "running",
        "created": now,
        "sessionId": session_id,
        "progress": 0,
        "etaSec": None,
    }
    JOBS[job_id] = job

    async def execute():
        token = MEDIA_CONTEXT.set({"job": job, "job_id": job_id})
        try:
            job["result"] = await work
            job["status"] = "done"
            job["progress"] = 100
            job["etaSec"] = 0
        except Exception as exc:
            job["detail"] = exc.detail if isinstance(exc, HTTPException) else "Không xử lý được tệp. Hãy kiểm tra và thử lại."
            job["status"] = "error"
        finally:
            try:
                MEDIA_CONTEXT.reset(token)
            except Exception:
                pass
    job["task"] = asyncio.create_task(execute())
    return {"jobId": job_id, "status": "running", "progress": 0}


app = FastAPI(title="StyleFit Music Sync Engine")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
async def start_maintenance():
    async def maintain():
        while True:
            await asyncio.sleep(600)
            await asyncio.to_thread(cleanup_old_files)
    app.state.maintenance = asyncio.create_task(maintain())


@app.on_event("shutdown")
async def stop_maintenance():
    app.state.maintenance.cancel()
    for job in JOBS.values():
        if job["status"] == "running":
            job["task"].cancel()


@app.middleware("http")
async def block_private_paths(request: Request, call_next):
    if (request.url.path.lower().startswith(BLOCKED_PREFIXES) or
        any(part.startswith(".") for part in request.url.path.split("/") if part) or
        request.url.path.lower().endswith((".py", ".log", ".bat", ".md", ".db", ".db-wal", ".db-shm", ".sqlite", ".vbs")) or
        request.url.path.lower() in ("/leads.json",)) :
        return JSONResponse({"detail": "Not found"}, status_code=404)
    return await call_next(request)


@app.middleware("http")
async def add_no_cache_headers(request: Request, call_next):
    response = await call_next(request)
    p = request.url.path
    if p.startswith("/api") or p.endswith((".js", ".mjs", ".css", ".html")) or p == "/":
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


def cleanup_old_files():
    now = time.time()
    active_sessions = {job["sessionId"] for job in list(JOBS.values()) if job["status"] == "running"}
    for d in (UPLOADS_DIR, EXPORTS_DIR):
        for p in d.iterdir():
            try:
                if p.name == ".leases":
                    continue
                if p.name in active_sessions:
                    continue
                if studio_keep_until(p) > now:
                    continue
                if now - p.stat().st_mtime > KEEP_SECONDS:
                    shutil.rmtree(p) if p.is_dir() else p.unlink()
            except Exception:
                pass
    try:
        cleanup_temp_downloads()
    except Exception:
        pass


def run_ffmpeg(args):
    """Bounded FFmpeg worker with full CPU utilization (threads 0) and real-time progress reporting."""
    # Use -threads 0 to unlock all 12 threads of Intel i5-11260H
    cmd = ["ffmpeg", "-y", "-threads", "0", "-v", "error",
           "-progress", "pipe:1", "-nostats"] + args
    job = MEDIA_CONTEXT.get().get("job")
    total = None
    for i, value in enumerate(args[:-1]):
        if value == "-t":
            try:
                total = float(args[i + 1])
            except (ValueError, TypeError):
                pass
    t0 = time.time()
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errors, text=True,
                                   encoding="utf-8", errors="replace")
        watchdog = threading.Timer(1800, process.kill)
        watchdog.start()
        last_emit = 0.0
        try:
            for line in process.stdout:
                key, _, value = line.strip().partition("=")
                if total and total > 0 and key in ("out_time_us", "out_time_ms"):
                    try:
                        # In FFmpeg, out_time_us and out_time_ms are in microseconds
                        sec_done = float(value) / 1e6
                        pct = int(min(99, max(1, (sec_done / total) * 100)))
                        eta = max(0, int(total - sec_done))
                        now_ts = time.time()
                        if job is not None and (pct != job.get("progress") or now_ts - last_emit >= 0.4):
                            job["progress"] = pct
                            job["etaSec"] = eta
                            last_emit = now_ts
                    except (ValueError, OSError):
                        pass
                elif key == "progress" and value == "end":
                    if job is not None:
                        job["progress"] = 100
                        job["etaSec"] = 0
            process.wait()
        finally:
            watchdog.cancel()
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stdout.close()
        if process.returncode != 0:
            errors.seek(0)
            err_text = errors.read()
            if isinstance(err_text, bytes):
                err_text = err_text.decode("utf-8", errors="replace")
            print("FFmpeg failed:", err_text[-2000:])
            raise HTTPException(422, "Không xử lý được video. Kiểm tra định dạng, âm thanh và vùng cắt rồi thử lại.")
    if job is not None:
        job["progress"] = 100
        job["etaSec"] = 0
    return time.time() - t0


import json


def probe_video(path: Path):
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "format=duration:stream=width,height,r_frame_rate,duration,color_transfer:stream_side_data=rotation:stream_tags=rotate",
        "-of", "json", str(path)
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, creationflags=LOW_PRIORITY)
        data = json.loads(res.stdout)
        st = data.get("streams", [{}])[0]
        fmt = data.get("format", {})
        w = st.get("width", 0)
        h = st.get("height", 0)
        rot = 0
        if "side_data_list" in st:
            for sd in st["side_data_list"]:
                if "rotation" in sd:
                    rot = abs(int(sd["rotation"]))
        if rot == 0 and "tags" in st and "rotate" in st["tags"]:
            rot = abs(int(st["tags"]["rotate"]))
        if rot in (90, 270):
            w, h = h, w

        fps_str = st.get("r_frame_rate", "30/1")
        try:
            num, den = map(int, fps_str.split("/"))
            fps = round(num / den) if den else 30
        except Exception:
            fps = 30

        dur = 60.0
        if "duration" in st and st["duration"]:
            try: dur = float(st["duration"])
            except Exception: pass
        elif "duration" in fmt and fmt["duration"]:
            try: dur = float(fmt["duration"])
            except Exception: pass

        is_4k = (w >= 3840 or h >= 3840 or (w >= 2160 and h >= 3840) or (w >= 3840 and h >= 2160))
        is_1080p = (w >= 1080 and h >= 1920) or (w >= 1920 and h >= 1080)
        if is_4k:
            label = f"4K Ultra HD ({w}x{h}) · {fps}fps"
        elif is_1080p:
            label = f"Full HD 1080p ({w}x{h}) · {fps}fps"
        else:
            label = f"HD 720p ({w}x{h}) · {fps}fps"
        return {"width": w, "height": h, "fps": fps, "duration": dur, "is4k": is_4k, "is1080p": is_1080p, "label": label, "colorTransfer": st.get("color_transfer", "unknown")}
    except Exception:
        return {"width": 1080, "height": 1920, "fps": 30, "duration": 60.0, "is4k": False, "is1080p": True, "label": "Full HD 1080p"}


async def save_upload(up: UploadFile, dest: Path):
    with open(dest, "wb") as f:
        while chunk := await up.read(1024 * 1024):
            f.write(chunk)


@app.get("/api/health")
async def health():
    return {"status": "ok", "version": "studio-2026.11.04-v2", "runningJobs":
            sum(job["status"] == "running" for job in JOBS.values()) + studio_active_count()}


@app.get("/api/preview_audio/{sid}")
async def preview_audio(sid: str):
    if not sid.isalnum():
        raise HTTPException(400, "Phiên không hợp lệ.")
    sdir = UPLOADS_DIR / sid
    source = next(iter(sdir.glob("goc.*")), None)
    if not source:
        raise HTTPException(404, "Phiên đã hết hạn.")
    sdir.touch()
    dest = sdir / "preview.m4a"
    async with UPLOAD_LOCKS[hash(sid) % len(UPLOAD_LOCKS)]:
        if not dest.exists():
            try:
                track = await asyncio.to_thread(select_audio_stream, source)
                async with MEDIA_GATE:
                    await asyncio.to_thread(run_ffmpeg, ["-i", str(source), "-map", f"0:{track}",
                        "-vn", "-ac", "2", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                        "-f", "ipod", str(sdir / "preview.building")])
                (sdir / "preview.building").replace(dest)
            except AudioError as exc:
                raise HTTPException(422, str(exc))
    return FileResponse(dest, media_type="audio/mp4")


@app.get("/api/jobs/{job_id}")
async def job_status(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Tác vụ đã hết hạn. Hãy thử lại.")
    return {k: v for k, v in job.items() if k != "task"}


@app.get("/api/upload_status")
async def upload_status(sessionId: str, fileType: str):
    """Check already uploaded chunks to support resumable uploads."""
    if not sessionId.isalnum() or fileType not in ("goc", "nhay"):
        raise HTTPException(status_code=400, detail="Thông số không hợp lệ")
    sdir = UPLOADS_DIR / sessionId
    if not sdir.exists():
        return {"completed": False, "uploadedChunks": []}
    
    sdir.touch()
    # Check if final file already assembled
    for f in sdir.glob(f"{fileType}.*"):
        if f.is_file():
            return {"completed": True, "uploadedChunks": []}
            
    chunks_dir = sdir / f"chunks_{fileType}"
    if not chunks_dir.exists():
        return {"completed": False, "uploadedChunks": []}
        
    parts = []
    for p in chunks_dir.glob("*.part"):
        try:
            parts.append(int(p.stem))
        except ValueError:
            pass
    return {"completed": False, "uploadedChunks": sorted(parts)}


@app.post("/api/upload_chunk")
async def upload_chunk(
    sessionId: str = Form(...),
    fileType: str = Form(...),
    fileName: str = Form(...),
    chunkIndex: int = Form(...),
    totalChunks: int = Form(...),
    chunk: UploadFile = File(...)
):
    """
    Receive 10MB file chunk to bypass Cloudflare 100MB body limit safely on mobile networks.
    Reassembles into the final goc/nhay file once all chunks arrive.
    """
    if not sessionId.isalnum():
        raise HTTPException(status_code=400, detail="sessionId không hợp lệ")
    if fileType not in ("goc", "nhay"):
        raise HTTPException(status_code=400, detail="fileType không hợp lệ")

    if not 1 <= totalChunks <= 1024 or not 0 <= chunkIndex < totalChunks:
        raise HTTPException(400, "Chỉ số lát cắt không hợp lệ (tối đa 1024 lát).")
    if shutil.disk_usage(UPLOADS_DIR).free < 512 * 1024 * 1024:
        raise HTTPException(507, "Máy chủ gần hết dung lượng. Hãy thử lại sau.")
    async with UPLOAD_LOCKS[hash(sessionId) % len(UPLOAD_LOCKS)]:
        sdir = UPLOADS_DIR / sessionId
        sdir.mkdir(parents=True, exist_ok=True)
        sdir.touch()

        # If final assembled file already exists, return completed immediately
        for f in sdir.glob(f"{fileType}.*"):
            if f.is_file():
                return {
                    "ok": True,
                    "done": True,
                    "fileType": fileType,
                    "chunkIndex": chunkIndex,
                    "totalChunks": totalChunks,
                    "size": f.stat().st_size
                }

        chunks_dir = sdir / f"chunks_{fileType}"
        chunks_dir.mkdir(parents=True, exist_ok=True)

        part_file = chunks_dir / f"{chunkIndex:05d}.part"
        incoming = chunks_dir / f"{chunkIndex:05d}.incoming"
        received = 0
        with open(incoming, "wb") as f:
            while content := await chunk.read(1024 * 1024):
                received += len(content)
                if received > 8 * 1024 * 1024:
                    raise HTTPException(413, "Lát cắt vượt quá 8 MB.")
                f.write(content)

        if received == 0:
            raise HTTPException(400, "Lát cắt rỗng.")
        incoming.replace(part_file)

        parts = sorted(list(chunks_dir.glob("*.part")))
        if {int(p.stem) for p in parts} == set(range(totalChunks)):
            if shutil.disk_usage(sdir).free < sum(p.stat().st_size for p in parts) + 512 * 1024 * 1024:
                raise HTTPException(507, "Chưa đủ dung lượng để ghép tệp an toàn. Các lát cắt vẫn được giữ để thử tiếp.")
            ext = Path(fileName).suffix or (".mp3" if fileType == "goc" else ".mp4")
            if ext.lower() not in [".mp4", ".mov", ".m4v", ".avi", ".mkv", ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".webm"]:
                ext = ".mp4" if fileType == "nhay" else ".mp3"
            dest_file = sdir / f"{fileType}{ext}"

            if not dest_file.exists():
                def _assemble():
                    if dest_file.exists():
                        return
                    assembling = sdir / f"assembling_{fileType}.tmp"
                    with open(assembling, "wb") as outfile:
                        for p in parts:
                            if p.exists():
                                with open(p, "rb") as infile:
                                    shutil.copyfileobj(infile, outfile)
                    assembling.replace(dest_file)
                    shutil.rmtree(chunks_dir, ignore_errors=True)

                await asyncio.to_thread(_assemble)

            if dest_file.exists():
                return {
                    "ok": True,
                    "done": True,
                    "fileType": fileType,
                    "chunkIndex": chunkIndex,
                    "totalChunks": totalChunks,
                    "size": dest_file.stat().st_size
                }

        return {
            "ok": True,
            "done": False,
            "fileType": fileType,
            "chunkIndex": chunkIndex,
            "totalChunks": totalChunks
        }


@app.post("/api/analyze")
async def analyze(
    sessionId: Optional[str] = Form(None),
    fileGoc: Optional[UploadFile] = File(None),
    fileNhay: Optional[UploadFile] = File(None),
    background: bool = Form(False)
):
    """
    Analyze dance and music audio offset.
    Supports either pre-uploaded chunks (via sessionId) or direct files (<15MB).
    Returns offset, drift, video metadata, and 500 visual waveform peaks.
    """
    if sessionId and sessionId.isalnum():
        sid = sessionId
        sdir = UPLOADS_DIR / sid
        if not sdir.exists():
            raise HTTPException(status_code=404, detail="Phiên làm việc không tồn tại hoặc đã hết hạn.")
        goc_path = next(iter(sdir.glob("goc.*")), None)
        nhay_path = next(iter(sdir.glob("nhay.*")), None)
        if not goc_path or not nhay_path:
            raise HTTPException(status_code=400, detail="Chưa nhận đủ file nhạc gốc và video nhảy.")
    elif fileGoc and fileNhay:
        sid = uuid.uuid4().hex[:12]
        sdir = UPLOADS_DIR / sid
        sdir.mkdir(parents=True, exist_ok=True)
        ext_g = Path(fileGoc.filename or "goc.mp4").suffix or ".mp4"
        ext_n = Path(fileNhay.filename or "nhay.mp4").suffix or ".mp4"
        goc_path = sdir / f"goc{ext_g}"
        nhay_path = sdir / f"nhay{ext_n}"
        await save_upload(fileGoc, goc_path)
        await save_upload(fileNhay, nhay_path)
    else:
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp file hoặc sessionId hợp lệ.")

    sdir.touch()  # Renew lease before any cleanup or queued work.
    if background:
        return start_job(analyze(sessionId=sid, fileGoc=None, fileNhay=None, background=False), sid)

    try:
        r = await run_analysis(nhay_path, goc_path)
    except Exception as e:
        raise HTTPException(status_code=422, detail=str(e))

    video_meta = await asyncio.to_thread(probe_video, nhay_path)

    return {
        "sessionId": sid,
        "previewAudioUrl": f"/api/preview_audio/{sid}",
        "offsetMs": r["offset_ms"],
        "rawOffsetMs": r.get("raw_offset_ms"),
        "confidenceLevel": r["confidence_level"],
        "confidenceRatio": r["confidence_ratio"],
        "isHeadphones": r.get("is_headphones", False),
        "driftMs": r["drift_ms"],
        "checkpoints": r.get("checkpoints", []),
        "consistencyMs": r.get("consistencyMs"),
        "needsReview": r.get("needs_review", True),
        "candidates": r.get("candidates", []),
        "danceDuration": r["dance_duration"],
        "originalDuration": r["original_duration"],
        "dancePeaks": r.get("dance_peaks"),
        "originalPeaks": r.get("original_peaks"),
        "videoMeta": video_meta,
    }


@app.post("/api/analyze_fast")
async def analyze_fast(sessionId: str = Form(...)):
    """Compatibility endpoint: do not byte-patch incomplete MOV/MP4 containers."""
    if not sessionId.isalnum():
        raise HTTPException(400, "sessionId không hợp lệ")
    sdir = UPLOADS_DIR / sessionId
    if not sdir.exists():
        raise HTTPException(404, "Phiên làm việc không tồn tại")
    if not any(sdir.glob("nhay.*")) or not any(sdir.glob("goc.*")):
        return {"ok": False, "fallbackNeeded": True,
                "detail": "Hãy chờ tải đủ video để phân tích chính xác."}
    result = await analyze(sessionId, None, None, False)
    return {"ok": True, "fastSync": False, **result}


def build_beat_punch_zoom(goc_path, music_seek, duration, fps, out_w, out_h, zoom_range=20):
    """
    Build CapCut-style Beat-Punch Zoom expression for FFmpeg zoompan.
    Punches on kick drum downbeats with fast attack (50ms) and smooth decay (200ms).
    Safely limits expression length to fit well below Windows command line limits.
    """
    try:
        beats = syncfinder.detect_kick_beats(goc_path)
    except Exception as e:
        print(f"[zoom] detect_kick_beats error: {e}")
        return None

    if not beats:
        return None

    dur = duration if (duration is not None and duration > 0) else 300.0
    seek = float(music_seek)
    fps_val = float(fps) if fps else 30.0

    # In rendered video timeline, t_out = t_beat - seek
    frames = []
    for b in beats:
        t_out = b - seek
        if 0.0 <= t_out <= dur:
            frames.append(int(round(t_out * fps_val)))

    if not frames:
        return None

    # Thin beats if too dense (min gap: 0.15s) to avoid visual flicker
    min_gap_f = max(4, int(round(0.15 * fps_val)))
    spaced_frames = []
    for f in sorted(set(frames)):
        if not spaced_frames or (f - spaced_frames[-1]) >= min_gap_f:
            spaced_frames.append(f)

    # Budget check: keep at most 120 beats to keep command line compact and fast
    max_beats = 120
    if len(spaced_frames) > max_beats:
        downbeats = spaced_frames[::2]
        if len(downbeats) > max_beats:
            step = len(downbeats) / float(max_beats)
            spaced_frames = [downbeats[int(i * step)] for i in range(max_beats)]
        else:
            spaced_frames = downbeats

    attack_f = max(1, int(round(0.05 * fps_val)))  # ~50ms attack
    decay_f = max(2, int(round(0.20 * fps_val)))   # ~200ms cubic-like recoil
    amp = max(0.05, min(0.35, float(zoom_range) / 100.0))

    terms = []
    for n in spaced_frames:
        p_frame = n + attack_f + decay_f
        rise = f"min(1,max(0,(on-{n})/{attack_f}))"
        fall = f"min(1,max(0,({p_frame}-on)/{decay_f}))"
        terms.append(f"{amp:.3f}*{rise}*{fall}")

    z_expr = f"min(1.40,1.0+(" + "+".join(terms) + "))"
    w = int(out_w) - (int(out_w) % 2)
    h = int(out_h) - (int(out_h) % 2)
    vf_zoom = f"zoompan=z='{z_expr}':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps={fps_val:g}"
    print(f"[zoom] Beat-Punch zoompan active: {len(spaced_frames)} beats, amp={amp:.2f}, res={w}x{h}")
    return vf_zoom


@app.post("/api/render")
async def render_video(
    sessionId: str = Form(...),
    offsetMs: int = Form(...),
    musicVol: int = Form(100),
    roomVol: int = Form(0),
    trimLeadIn: int = Form(1),
    trimStart: Optional[float] = Form(None),
    trimEnd: Optional[float] = Form(None),
    resolutionMode: str = Form("original"),  # "original" | "tiktok_1080p"
    zoomEnabled: int = Form(0),
    zoomSpeed: int = Form(20),
    zoomRange: int = Form(20),
    background: bool = Form(False),
):
    """
    Render synced video with optional lead-in & outro trim, resolution mode, and dynamic slow zoom.
    offsetMs > 0 : music starts offsetMs AFTER beginning of uncut dance video.
    trimStart    : start cut timestamp (seconds) in dance video timeline.
    trimEnd      : end cut timestamp (seconds) in dance video timeline.
    resolutionMode: 'tiktok_1080p' (Lanczos upscale + unsharp filter) or 'original'.
    zoomEnabled  : 1 to apply CapCut Pro-style subtle slow zoom, 0 to disable.
    zoomSpeed    : zoom speed factor (default 20).
    zoomRange    : zoom range depth % (default 20 = 1.20x max zoom).
    """
    if not sessionId.isalnum():
        raise HTTPException(status_code=400, detail="sessionId không hợp lệ")
    if background:
        return start_job(render_video(sessionId, offsetMs, musicVol, roomVol, trimLeadIn, trimStart, trimEnd, resolutionMode, zoomEnabled, zoomSpeed, zoomRange, False), sessionId)
    if resolutionMode not in ("original", "tiktok_1080p"):
        raise HTTPException(400, "Chế độ xuất không hợp lệ.")
    if any(v is not None and not math.isfinite(v) for v in (trimStart, trimEnd)):
        raise HTTPException(400, "Vùng cắt không hợp lệ.")
    sdir = UPLOADS_DIR / sessionId

    # Wait briefly if chunk assembly is completing
    goc = None
    nhay = None
    for _ in range(20):
        if sdir.exists():
            goc = next((f for f in sdir.glob("goc.*") if f.is_file() and not f.name.endswith(".part")), None)
            nhay = next((f for f in sdir.glob("nhay.*") if f.is_file() and not f.name.endswith(".part")), None)
            if goc and nhay:
                break
        await asyncio.sleep(0.5)

    if not goc or not nhay:
        raise HTTPException(status_code=404, detail="Phiên làm việc đã hết hạn hoặc file đã bị xóa. Hãy quay lại bước 1 và chọn lại video.")

    try:
        music_track = await asyncio.to_thread(select_audio_stream, goc)
        room_track = await asyncio.to_thread(select_audio_stream, nhay) if roomVol > 0 else None
    except AudioError as exc:
        raise HTTPException(422, str(exc))
    vmeta = await asyncio.to_thread(probe_video, nhay)
    video_duration = vmeta["duration"]
    sdir.touch()
    off = offsetMs / 1000.0
    vm = max(0, min(150, musicVol)) / 100.0
    vr = max(0, min(100, roomVol)) / 100.0
    out_name = f"StyleFit_Synced_{sessionId}_{uuid.uuid4().hex[:10]}.mp4"
    out_path = EXPORTS_DIR / out_name

    # Determine start cut (in dance video timeline)
    if trimStart is not None:
        trim_start = max(0.0, float(trimStart))
    elif bool(trimLeadIn) and off > 0:
        trim_start = off
    else:
        trim_start = 0.0

    # Determine end cut & duration
    trim_end = min(float(trimEnd), video_duration) if trimEnd is not None else video_duration
    if trim_start >= trim_end or trim_start < 0:
        raise HTTPException(400, "Điểm kết thúc phải sau điểm bắt đầu và nằm trong video.")
    duration = trim_end - trim_start

    # Audio alignment math:
    # In uncut dance video, original music position is (t - off).
    # At trimmed dance start (t = trim_start), original music position is (trim_start - off).
    music_seek = trim_start - off
    args = []

    # Dance video input
    if trim_start > 0:
        args += ["-ss", f"{trim_start:.3f}"]
    if duration is not None:
        args += ["-t", f"{duration:.3f}"]
    args += ["-i", str(nhay)]

    # Music input
    if music_seek >= 0:
        if music_seek > 0.001:
            args += ["-ss", f"{music_seek:.3f}"]
        if duration is not None:
            args += ["-t", f"{duration:.3f}"]
        args += ["-i", str(goc)]
        music_chain = f"[1:{music_track}]asetpts=PTS-STARTPTS,volume={vm}"
    else:
        delay_ms = int(round(abs(music_seek) * 1000))
        if duration is not None:
            args += ["-t", f"{duration:.3f}"]
        args += ["-i", str(goc)]
        music_chain = f"[1:{music_track}]asetpts=PTS-STARTPTS,adelay={delay_ms}:all=1,volume={vm}"

    # Audio mixing filter
    if vr > 0:
        fc_audio = (f"{music_chain}[m];[0:{room_track}]asetpts=PTS-STARTPTS,volume={vr}[r];"
                    f"[m][r]amix=inputs=2:duration=first:normalize=0[a]")
    else:
        fc_audio = f"{music_chain}[a]"
    # Pad short songs with silence; never extend or truncate the video to music length.
    fc_audio += ";[a]apad,alimiter=limit=0.98:level=0:latency=1[aout]"

    # Video filters & encoding
    vmeta = await asyncio.to_thread(probe_video, nhay)
    w = vmeta.get("width", 1080)
    h = vmeta.get("height", 1920)
    fps = vmeta.get("fps", 30)
    dur_sec = duration if duration is not None else vmeta.get("duration", 60.0)

    is_landscape = (w > h) if (w > 0 and h > 0) else False

    # Target output dimensions
    if resolutionMode == "tiktok_1080p":
        if is_landscape:
            out_w, out_h = 1920, 1080
        else:
            out_w, out_h = 1080, 1920
    else:
        out_w, out_h = (w, h) if w > 0 and h > 0 else (1080, 1920)

    is_trimmed = (trim_start > 0) or (trimEnd is not None)

    # Check if Dynamic Rhythmic Beat Zoom is enabled (CapCut Pro 💎 Beat-Punch Style)
    if bool(zoomEnabled):
        rng = max(5, min(40, int(zoomRange)))
        vf_zoom = build_beat_punch_zoom(
            goc_path=goc,
            music_seek=music_seek,
            duration=duration or dur_sec,
            fps=fps,
            out_w=out_w,
            out_h=out_h,
            zoom_range=rng
        )
        if not vf_zoom:
            # Fallback if no kicks detected: smooth sinusoidal pulse
            spd = max(5, min(100, int(zoomSpeed)))
            cycle_sec = max(0.7, 4.0 - (spd * 0.035))
            freq = 1.0 / cycle_sec
            amp = (rng / 100.0) / 2.0
            z_expr = f"1.0+{amp:.4f}*(1-cos(2*PI*{freq:.4f}*on/{fps}))"
            vf_zoom = f"zoompan=z='{z_expr}':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={out_w}x{out_h}:fps={fps}"

        fc = f"[0:v]{vf_zoom}[v];{fc_audio}"
        video_map = "[v]"
        video_opts = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-tune", "fastdecode", "-pix_fmt", "yuv420p"]
    else:
        fc = fc_audio
        video_map = "0:v:0"
        if resolutionMode == "tiktok_1080p":
            if w == out_w and h == out_h and not is_trimmed:
                video_opts = ["-c:v", "copy"]
            elif w == out_w and h == out_h and is_trimmed:
                video_opts = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-tune", "fastdecode", "-pix_fmt", "yuv420p"]
            else:
                vf = f"scale={out_w}:{out_h}:force_original_aspect_ratio=decrease:flags=bicubic,pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2"
                video_opts = ["-vf", vf, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-tune", "fastdecode", "-pix_fmt", "yuv420p"]
        elif is_trimmed:
            video_opts = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-tune", "fastdecode", "-pix_fmt", "yuv420p"]
        else:
            video_opts = ["-c:v", "copy"]

    if MEDIA_CONTEXT.get().get("compatibility") and not MEDIA_CONTEXT.get().get("preview"):
        scale = f"scale={out_w}:{out_h}:force_original_aspect_ratio=decrease:force_divisible_by=2"
        tone = ""
        if vmeta.get("colorTransfer") in ("arib-std-b67", "smpte2084"):
            tone = "zscale=t=linear:npl=100,format=gbrpf32le,tonemap=tonemap=hable:desat=0,zscale=p=bt709:t=bt709:m=bt709:r=tv,"
        source_map = "[v]" if video_map == "[v]" else "[0:v:0]"
        fc += f";{source_map}{scale},{tone}format=yuv420p[compatv]"
        video_map = "[compatv]"
        video_opts = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]

    if MEDIA_CONTEXT.get().get("preview"):
        # Apply scale after zoom when enabled; otherwise after the original video stream.
        scale = "fps=30,scale=w=720:h=1280:force_original_aspect_ratio=decrease:force_divisible_by=2"
        tone = ""
        if vmeta.get("colorTransfer") in ("arib-std-b67", "smpte2084"):
            tone = "zscale=t=linear:npl=100,format=gbrpf32le,tonemap=tonemap=hable:desat=0,zscale=p=bt709:t=bt709:m=bt709:r=tv,"
        if video_map == "[v]":
            fc += f";[v]{scale},{tone}format=yuv420p[previewv]"
        else:
            fc += f";[0:v:0]{scale},{tone}format=yuv420p[previewv]"
        video_map = "[previewv]"
        video_opts = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-pix_fmt", "yuv420p"]

    args += ["-filter_complex", fc, "-map", video_map, "-map", "[aout]"] + video_opts + ["-threads", "0"]
    if duration is not None:
        args += ["-t", f"{duration:.3f}"]
    args += ["-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", str(out_path)]

    async with MEDIA_GATE:
        dur = await asyncio.to_thread(run_ffmpeg, args)
    return {
        "ok": True,
        "renderTimeSec": round(dur, 2),
        "fileSize": os.path.getsize(out_path),
        "offsetUsed": offsetMs,
        "trimStartUsed": round(trim_start, 3),
        "trimEndUsed": round(trim_end, 3) if trim_end is not None else None,
        "durationSec": round(duration, 2) if duration is not None else None,
        "resolutionMode": resolutionMode,
        "zoomEnabled": bool(zoomEnabled),
        "zoomSpeed": zoomSpeed,
        "zoomRange": zoomRange,
        "downloadUrl": f"/exports/{out_name}",
        "filename": out_name,
    }


BRANCH_CONTACTS = {
    "StyleFit Hồng Bàng": ("Duy", "0559669169"),
    "StyleFit Núi Đèo": ("Ngọc", "0793398338"),
    "StyleFit Ninh Giang": ("Nguyệt Mochi", "0983156895"),
    "StyleFit Lạch Tray": ("Hương", "0983399586"),
    "StyleFit Hùng Duệ Vương": ("Trần Hiền", "0985304999"),
    "StyleFit Chợ Lũng": ("Ly & Chi", "0985771219"),
    "StyleFit Nam Sơn": ("Ngoại", "0379012557"),
    "StyleFit Vũ Trọng Khánh": ("Nguyễn Thị Hà", "0967116238"),
    "StyleFit Hoàng Ngọc Phách": ("HLV Tường Nguyên & Thu Trang", "0902218806"),
}

FUNNEL_LABELS = {
    "trial": "🎟️ ĐĂNG KÝ TẬP THỬ & ĐO TANITA 0Đ",
    "online": "💻 ĐĂNG KÝ KHÓA HỌC STEPHI ONLINE",
    "coach": "🏆 ĐĂNG KÝ ĐÀO TẠO HLV STEPHI OFFLINE",
    "partner": "🤝 ĐĂNG KÝ HỢP TÁC MỞ CƠ SỞ",
}


def _read_env_file(path: Path) -> dict[str, str]:
    result = {}
    if not path.exists():
        return result
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        result[k.strip()] = v.strip().strip('"').strip("'")
    return result


def _send_lead_telegram_sync(lead_entry: dict):
    try:
        bot_env = _read_env_file(Path(r"C:\Stylefit Vibe Code\stylefit-bot\.env"))
        jarvis_env = _read_env_file(Path(r"C:\Jarvis AI Agent\.env"))
        tg_token = bot_env.get("TELEGRAM_TOKEN", "")
        if not tg_token:
            return

        chat_ids = set()
        admin_id = jarvis_env.get("ADMIN_TELEGRAM_ID", "").strip()
        if admin_id:
            chat_ids.add(admin_id)
        for extra_id in (bot_env.get("ADMIN_IDS") or "").split(","):
            if extra_id.strip():
                chat_ids.add(extra_id.strip())

        sb_url = bot_env.get("SUPABASE_URL", "").rstrip("/")
        sb_key = bot_env.get("SUPABASE_KEY", "")
        if sb_url and sb_key:
            try:
                req = urllib.request.Request(
                    f"{sb_url}/rest/v1/bot_users?active=eq.true&role=in.(admin,hlv)&select=chat_id",
                    headers={"apikey": sb_key, "Authorization": f"Bearer {sb_key}"},
                )
                with urllib.request.urlopen(req, timeout=6) as r:
                    users = json.loads(r.read().decode("utf-8"))
                    for u in users:
                        if u.get("chat_id"):
                            chat_ids.add(str(u["chat_id"]).strip())
            except Exception as exc:
                print(f"[Lead Telegram] Supabase lookup warning: {exc}")

        if not chat_ids:
            return

        clean_phone = re.sub(r"[^0-9]", "", lead_entry.get("phone", ""))
        zalo_link = f"https://zalo.me/{clean_phone}" if clean_phone else "https://zalo.me/0559669169"
        funnel_title = FUNNEL_LABELS.get(lead_entry.get("funnel", "trial"), FUNNEL_LABELS["trial"])
        branch_name = lead_entry.get("branch", "StyleFit Hồng Bàng")
        mgr_name, mgr_phone = BRANCH_CONTACTS.get(branch_name, ("DuyK StepHi", "0559669169"))

        lines = [
            f"<b>{html.escape(funnel_title)}</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"👤 <b>Khách hàng:</b> {html.escape(lead_entry.get('name', ''))}",
            f"📞 <b>Số điện thoại:</b> <code>{html.escape(lead_entry.get('phone', ''))}</code>",
            f"📍 <b>Cơ sở:</b> {html.escape(branch_name)} <i>(NĐH: {html.escape(mgr_name)} - {html.escape(mgr_phone)})</i>",
            f"🔥 <b>Bộ môn / Nhu cầu:</b> {html.escape(lead_entry.get('goal', ''))}",
            f"⏰ <b>Khung giờ:</b> {html.escape(lead_entry.get('sessionTime', ''))}",
        ]
        if lead_entry.get("note"):
            lines.append(f"📝 <b>Ghi chú:</b> {html.escape(lead_entry['note'])}")
        lines.extend([
            f"🕒 <b>Thời gian:</b> {html.escape(lead_entry.get('created_at', ''))}",
            "",
            f"💬 <a href=\"{zalo_link}\">Bấm Mở Zalo Khách Hàng Ngay</a>",
        ])
        msg_text = "\n".join(lines)

        tg_url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
        for cid in sorted(chat_ids):
            try:
                payload = json.dumps({
                    "chat_id": cid,
                    "text": msg_text,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                }).encode("utf-8")
                req = urllib.request.Request(
                    tg_url,
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=8):
                    pass
            except Exception as exc:
                print(f"[Lead Telegram] Failed to send to {cid}: {exc}")
    except Exception as exc:
        print(f"[Lead Telegram] Unexpected error: {exc}")


@app.post("/api/lead")
async def register_lead(request: Request):
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    name = (data.get("name") or "").strip()
    phone = (data.get("phone") or "").strip()
    funnel = (data.get("funnel") or "trial").strip()
    branch = (data.get("branch") or "StyleFit Hồng Bàng").strip()
    session_time = (data.get("time") or "Linh hoạt trong ngày").strip()
    goal = (data.get("goal") or data.get("program") or "StepHi & Fitness").strip()
    note = (data.get("note") or "").strip()

    if not name or not phone:
        raise HTTPException(status_code=400, detail="Vui lòng nhập họ tên và số điện thoại")

    lead_entry = {
        "id": str(uuid.uuid4())[:8],
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "funnel": funnel,
        "name": name,
        "phone": phone,
        "branch": branch,
        "sessionTime": session_time,
        "goal": goal,
        "note": note,
    }

    leads_file = BASE_DIR / "leads.json"
    leads = []
    if leads_file.exists():
        try:
            leads = json.loads(leads_file.read_text(encoding="utf-8"))
        except Exception:
            leads = []
    leads.insert(0, lead_entry)
    leads_file.write_text(json.dumps(leads, ensure_ascii=False, indent=2), encoding="utf-8")

    asyncio.create_task(asyncio.to_thread(_send_lead_telegram_sync, lead_entry))

    mgr_name, mgr_phone = BRANCH_CONTACTS.get(branch, ("HLV DuyK StepHi", "0559669169"))
    return {
        "ok": True,
        "message": f"Cảm ơn {name}! StyleFit đã tiếp nhận đăng ký và chuyển ngay tới HLV DuyK cùng NĐH {mgr_name}.",
        "zalo_duyk_url": "https://zalo.me/0559669169",
        "zalo_branch_url": f"https://zalo.me/{mgr_phone}",
        "branch_manager": mgr_name,
        "branch_phone": mgr_phone,
    }


@app.get("/api/netflix/data")
async def proxy_netflix_data(request: Request):
    pin = (request.headers.get("X-Family-Pin") or "").strip()
    if not pin:
        return JSONResponse({"error": "Missing PIN"}, status_code=401, headers={"Cache-Control": "no-store"})

    def _fetch():
        req = urllib.request.Request(
            "https://netflix.duyk.id.vn/api/data",
            headers={
                "X-Family-Pin": pin,
                "User-Agent": "StyleFit-Hub/1.0",
                "Accept": "application/json",
            },
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")

    try:
        status_code, body = await asyncio.to_thread(_fetch)
        try:
            data = json.loads(body)
        except Exception:
            data = {"raw": body}
        return JSONResponse(data, status_code=status_code, headers={"Cache-Control": "no-store"})
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            return JSONResponse({"error": "Unauthorized"}, status_code=401, headers={"Cache-Control": "no-store"})
        return JSONResponse({"error": f"Upstream HTTP {exc.code}"}, status_code=502)
    except Exception as exc:
        return JSONResponse({"error": f"Netflix upstream error: {exc}"}, status_code=502)


DEFAULT_SITE_MEDIA = {
    "hero_slides": [
        {"src": "bento-class.jpg", "alt": "Lớp tập StepHi năng lượng tại StyleFit", "type": "image"},
        {"src": "branch-hongbang.jpg", "alt": "Cơ sở StyleFit Hồng Bàng Hải Phòng", "type": "image"},
        {"src": "branch-thienloi.jpg", "alt": "Không gian tập luyện StyleFit", "type": "image"},
        {"src": "bento-coach.jpg", "alt": "Huấn luyện viên StyleFit hướng dẫn hội viên", "type": "image"},
        {"src": "bento-tanita.jpg", "alt": "Đo chỉ số cơ thể Tanita và dinh dưỡng", "type": "image"},
    ],
    "about_photos": [
        "branch-hongbang.jpg",
        "branch-thienloi.jpg",
        "bento-class.jpg",
        "bento-tanita.jpg",
    ],
    "founder_photo": "duyk-profile.jpg",
    "founder_jumping_photo": "bento-coach.jpg",
    "programs": {
        "stephi": "bento-class.jpg",
        "jumping": "branch-thienloi.jpg",
        "strength": "bento-coach.jpg",
        "tabata": "branch-hongbang.jpg",
        "martial": "bento-tanita.jpg",
        "aerobic": "bento-class.jpg",
    },
}


def _load_site_media() -> dict:
    import copy
    data = copy.deepcopy(DEFAULT_SITE_MEDIA)
    if SITE_MEDIA_FILE.exists():
        try:
            saved = json.loads(SITE_MEDIA_FILE.read_text(encoding="utf-8"))
            if isinstance(saved.get("hero_slides"), list) and saved["hero_slides"]:
                data["hero_slides"] = saved["hero_slides"]
            if isinstance(saved.get("about_photos"), list) and len(saved["about_photos"]) == 4:
                data["about_photos"] = saved["about_photos"]
            if saved.get("founder_photo"):
                data["founder_photo"] = saved["founder_photo"]
            if saved.get("founder_jumping_photo"):
                data["founder_jumping_photo"] = saved["founder_jumping_photo"]
            if isinstance(saved.get("programs"), dict):
                data["programs"].update(saved["programs"])
        except Exception as exc:
            print(f"[Site Media] Warning loading site_media.json: {exc}")
    return data


def _save_site_media(data: dict):
    SITE_MEDIA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _check_admin_pin(pin_val: str):
    allowed = {"1996"}
    env_pin = (os.environ.get("STYLEFIT_MEDIA_PIN") or "").strip()
    if env_pin:
        allowed.add(env_pin)
    if (pin_val or "").strip() not in allowed:
        raise HTTPException(status_code=401, detail="Mã PIN quản trị không đúng.")


@app.post("/api/site-media/auth")
async def auth_site_media(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    _check_admin_pin(str(body.get("pin") or request.headers.get("X-Admin-Pin") or ""))
    return {"ok": True}


@app.get("/api/site-media")
async def get_site_media():
    return JSONResponse(_load_site_media(), headers={"Cache-Control": "no-store"})


@app.post("/api/site-media/upload")
async def upload_site_media(
    request: Request,
    slot: str = Form(...),
    pin: str = Form(""),
    file: UploadFile = File(...),
):
    _check_admin_pin(pin or (request.headers.get("X-Admin-Pin") or ""))

    orig_name = Path(file.filename or "photo.jpg").name
    ext = Path(orig_name).suffix.lower()
    allowed_exts = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".webm", ".mov"}
    if ext not in allowed_exts:
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ ảnh (.jpg, .png, .webp, .gif) hoặc video ngắn (.mp4, .webm, .mov).")

    media_type = "video" if ext in {".mp4", ".webm", ".mov"} else "image"
    safe_slot = re.sub(r"[^a-zA-Z0-9_-]", "_", slot)
    dest_name = f"{safe_slot}_{int(time.time())}{ext}"
    dest_path = IMAGES_DIR / dest_name
    with open(dest_path, "wb") as buf:
        shutil.copyfileobj(file.file, buf)

    public_url = f"/images/{dest_name}"
    media = _load_site_media()

    if slot == "hero_add":
        media["hero_slides"].insert(0, {"src": public_url, "alt": "Hình ảnh thực tế StyleFit", "type": media_type})
        media["hero_slides"] = media["hero_slides"][:10]
    elif slot.startswith("hero_"):
        idx = int(slot.split("_")[1])
        slide_obj = {"src": public_url, "alt": "Hình ảnh thực tế StyleFit", "type": media_type}
        if 0 <= idx < len(media["hero_slides"]):
            media["hero_slides"][idx] = slide_obj
        else:
            media["hero_slides"].append(slide_obj)
    elif slot.startswith("about_"):
        idx = int(slot.split("_")[1])
        if 0 <= idx < 4:
            media["about_photos"][idx] = public_url
    elif slot == "founder":
        media["founder_photo"] = public_url
    elif slot == "founder_jumping":
        media["founder_jumping_photo"] = public_url
    elif slot.startswith("prog_"):
        pkey = slot[len("prog_"):]
        if pkey in media["programs"]:
            media["programs"][pkey] = public_url
    else:
        raise HTTPException(status_code=400, detail="Vị trí ảnh (slot) không hợp lệ.")

    _save_site_media(media)
    return {"ok": True, "url": public_url, "slot": slot, "media": media}


@app.post("/api/site-media/delete-hero")
async def delete_hero_slide(request: Request):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")
    _check_admin_pin(str(body.get("pin") or request.headers.get("X-Admin-Pin") or ""))
    idx = int(body.get("index", -1))
    media = _load_site_media()
    if len(media["hero_slides"]) <= 1:
        raise HTTPException(status_code=400, detail="Cần giữ lại ít nhất 1 ảnh nền Hero.")
    if not (0 <= idx < len(media["hero_slides"])):
        raise HTTPException(status_code=400, detail="Vị trí slide không hợp lệ.")
    media["hero_slides"].pop(idx)
    _save_site_media(media)
    return {"ok": True, "media": media}


@app.post("/api/site-media/reset")
async def reset_site_media(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    _check_admin_pin(str(body.get("pin") or request.headers.get("X-Admin-Pin") or ""))
    import copy
    media = copy.deepcopy(DEFAULT_SITE_MEDIA)
    _save_site_media(media)
    return {"ok": True, "media": media}


# ==============================================================================
# DUYK TEMPO / BPM STUDIO (LIBRUBBERBAND + LOUDNORM)
# ==============================================================================
@app.post("/api/tempo/analyze")
async def api_tempo_analyze(
    file: Optional[UploadFile] = File(None),
    url: Optional[str] = Form(None),
):
    sid = f"tempo_{uuid.uuid4().hex[:10]}"
    sdir = UPLOADS_DIR / sid
    sdir.mkdir(parents=True, exist_ok=True)

    try:
        if file is not None and file.filename:
            orig_name = Path(file.filename).name
            safe_name = re.sub(r"[^a-zA-Z0-9_.-]", "_", orig_name) or "audio.mp3"
            src_path = sdir / safe_name
            with open(src_path, "wb") as buf:
                shutil.copyfileobj(file.file, buf)
        elif url and url.strip():
            dl_path, dl_name, _ = await download_media(url.strip(), "audio_320")
            orig_name = Path(dl_name or dl_path.name).name
            safe_name = re.sub(r"[^a-zA-Z0-9_.-]", "_", orig_name) or "track.mp3"
            src_path = sdir / safe_name
            shutil.move(str(dl_path), str(src_path))
            if dl_path.parent.exists() and not any(dl_path.parent.iterdir()):
                shutil.rmtree(dl_path.parent, ignore_errors=True)
        else:
            shutil.rmtree(sdir, ignore_errors=True)
            raise HTTPException(status_code=400, detail="Vui lòng chọn file nhạc hoặc dán link YouTube/SoundCloud.")

        info = await asyncio.to_thread(detect_bpm_and_duration, src_path)
        meta = {
            "filename": orig_name,
            "src": src_path.name,
            "bpm": info["bpm"],
            "durationSec": info["duration_sec"],
        }
        (sdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        return {
            "ok": True,
            "sessionId": sid,
            "filename": orig_name,
            "bpm": info["bpm"],
            "durationSec": info["duration_sec"],
            "confidence": info["confidence"],
            "previewUrl": f"/api/tempo/preview/{sid}",
        }
    except HTTPException:
        raise
    except Exception as exc:
        shutil.rmtree(sdir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Không phân tích được file/link: {exc}")


@app.get("/api/tempo/preview/{sid}")
async def api_tempo_preview(sid: str):
    if not re.fullmatch(r"tempo_[a-f0-9]+", sid):
        raise HTTPException(status_code=400, detail="Session ID không hợp lệ.")
    sdir = UPLOADS_DIR / sid
    meta_file = sdir / "meta.json"
    if not meta_file.exists():
        raise HTTPException(status_code=404, detail="Phiên nhạc đã hết hạn hoặc không tồn tại.")
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    src_path = sdir / meta["src"]
    if not src_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy file gốc.")

    ext = src_path.suffix.lower()
    mtype = {
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".m4a": "audio/mp4",
        ".aac": "audio/aac",
        ".ogg": "audio/ogg",
        ".mp4": "video/mp4",
        ".mov": "video/quicktime",
    }.get(ext, "application/octet-stream")
    return FileResponse(path=str(src_path), media_type=mtype, headers={"Accept-Ranges": "bytes"})


TEMPO_JOBS: dict[str, dict] = {}


def _fmt_mmss_tag(sec: float) -> str:
    total = max(0, int(round(sec)))
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    if h > 0:
        return f"{h}h{m:02d}m{s:02d}s"
    return f"{m:02d}m{s:02d}s"


async def _run_tempo_job(
    job_id: str,
    src_path: Path,
    out_path: Path,
    out_name: str,
    pretty_name: str,
    tempo_ratio: float,
    effective_bpm: float,
    semitones: float,
    normalize_loudness: bool,
    out_format: str,
    start_sec: Optional[float],
    end_sec: Optional[float],
    trim_label: str,
):
    job = TEMPO_JOBS.get(job_id)
    if not job:
        return
    job["status"] = "processing"
    job["startedAt"] = time.time()
    async with MEDIA_GATE:
        try:
            await asyncio.to_thread(
                render_tempo_audio,
                src_path,
                out_path,
                tempo_ratio,
                semitones,
                normalize_loudness,
                out_format,
                start_sec,
                end_sec,
            )
            job["status"] = "done"
            job["finishedAt"] = time.time()
            job["downloadUrl"] = f"/exports/{out_name}?download=1&name={quote(pretty_name)}"
            job["streamUrl"] = f"/exports/{out_name}"
            job["filename"] = pretty_name
            job["effectiveBpm"] = effective_bpm
            job["tempoRatio"] = round(tempo_ratio, 4)
            job["trimLabel"] = trim_label
        except Exception as exc:
            job["status"] = "error"
            job["error"] = str(exc)
            job["finishedAt"] = time.time()


@app.post("/api/tempo/render")
async def api_tempo_render(request: Request):
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    sid = str(data.get("sessionId") or "").strip()
    if not re.fullmatch(r"tempo_[a-f0-9]+", sid):
        raise HTTPException(status_code=400, detail="Session ID không hợp lệ.")
    sdir = UPLOADS_DIR / sid
    meta_file = sdir / "meta.json"
    if not meta_file.exists():
        raise HTTPException(status_code=404, detail="Phiên nhạc đã hết hạn, vui lòng tải lại bài.")
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    src_path = sdir / meta["src"]
    if not src_path.exists():
        raise HTTPException(status_code=404, detail="File gốc không còn tồn tại.")

    orig_bpm = float(data.get("origBpm") or meta.get("bpm") or 128.0)
    target_bpm = data.get("targetBpm")
    speed_ratio = data.get("speedRatio")

    if target_bpm is not None and orig_bpm > 0:
        tempo_ratio = float(target_bpm) / orig_bpm
    elif speed_ratio is not None:
        tempo_ratio = float(speed_ratio)
    else:
        tempo_ratio = 1.0

    tempo_ratio = max(0.5, min(2.0, tempo_ratio))
    effective_bpm = round(orig_bpm * tempo_ratio, 1)
    semitones = max(-6.0, min(6.0, float(data.get("semitones") or 0.0)))
    normalize_loudness = bool(data.get("normalizeLoudness", True))
    out_format = str(data.get("outFormat") or "mp3").lower()
    if out_format not in ("mp3", "wav", "m4a"):
        out_format = "mp3"

    # Cắt đoạn tùy chọn (startSec / endSec)
    raw_start = data.get("startSec")
    raw_end = data.get("endSec")
    start_sec: Optional[float] = None
    end_sec: Optional[float] = None
    trim_label = ""
    trim_tag = ""
    if raw_start is not None or raw_end is not None:
        try:
            start_sec = max(0.0, float(raw_start)) if raw_start is not None else 0.0
            end_sec = max(0.0, float(raw_end)) if raw_end is not None else None
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Mốc thời gian cắt không hợp lệ.")
        if end_sec is not None and end_sec <= start_sec + 0.5:
            raise HTTPException(status_code=400, detail="Điểm kết thúc (B) phải lớn hơn điểm bắt đầu (A) ít nhất 1 giây.")
        if end_sec is not None:
            trim_label = f"{_fmt_mmss_tag(start_sec)}-{_fmt_mmss_tag(end_sec)}"
            trim_tag = f"_{trim_label}"
        elif start_sec > 0:
            trim_label = f"tu_{_fmt_mmss_tag(start_sec)}"
            trim_tag = f"_{trim_label}"

    out_name = f"tempo_{uuid.uuid4().hex[:8]}.{out_format}"
    out_path = EXPORTS_DIR / out_name
    stem = Path(meta.get("filename") or "StyleFit_Track").stem
    bpm_tag = int(round(effective_bpm)) if abs(effective_bpm - round(effective_bpm)) < 0.05 else effective_bpm
    pretty_name = f"{stem}_[{bpm_tag}BPM{trim_tag}].{out_format}"

    # Dọn bớt job cũ quá 2 giờ để tiết kiệm RAM
    now_ts = time.time()
    for old_id in [k for k, v in list(TEMPO_JOBS.items()) if now_ts - v.get("createdAt", now_ts) > 7200]:
        TEMPO_JOBS.pop(old_id, None)

    job_id = f"tj_{uuid.uuid4().hex[:10]}"
    TEMPO_JOBS[job_id] = {
        "jobId": job_id,
        "status": "queued",
        "createdAt": now_ts,
        "startedAt": None,
        "finishedAt": None,
        "filename": pretty_name,
        "effectiveBpm": effective_bpm,
        "tempoRatio": round(tempo_ratio, 4),
        "trimLabel": trim_label,
        "downloadUrl": None,
        "streamUrl": None,
        "error": None,
    }

    asyncio.create_task(
        _run_tempo_job(
            job_id=job_id,
            src_path=src_path,
            out_path=out_path,
            out_name=out_name,
            pretty_name=pretty_name,
            tempo_ratio=tempo_ratio,
            effective_bpm=effective_bpm,
            semitones=semitones,
            normalize_loudness=normalize_loudness,
            out_format=out_format,
            start_sec=start_sec,
            end_sec=end_sec,
            trim_label=trim_label,
        )
    )

    return {
        "ok": True,
        "jobId": job_id,
        "status": "queued",
        "filename": pretty_name,
        "effectiveBpm": effective_bpm,
        "tempoRatio": round(tempo_ratio, 4),
        "trimLabel": trim_label,
    }


@app.get("/api/tempo/status/{job_id}")
async def api_tempo_status(job_id: str):
    if not re.fullmatch(r"tj_[a-f0-9]+", job_id):
        raise HTTPException(status_code=400, detail="Job ID không hợp lệ.")
    job = TEMPO_JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Không tìm thấy tiến trình xuất nhạc hoặc đã hết hạn.")
    elapsed = round(time.time() - (job.get("startedAt") or job.get("createdAt") or time.time()), 1)
    return {
        "ok": True,
        "jobId": job_id,
        "status": job["status"],
        "elapsedSec": elapsed,
        "downloadUrl": job["downloadUrl"],
        "streamUrl": job["streamUrl"],
        "filename": job["filename"],
        "effectiveBpm": job["effectiveBpm"],
        "tempoRatio": job["tempoRatio"],
        "trimLabel": job["trimLabel"],
        "error": job["error"],
    }


# ==============================================================================
# AUTO SYNC FROM GOOGLE PHOTOS LINK + ORIGINAL MUSIC LINK (PREVIEW -> DOWNLOAD)
# ==============================================================================
SYNC_LINK_JOBS: dict[str, dict] = {}


async def _run_sync_links_job(
    job_id: str,
    sid: str,
    video_url: str,
    music_url: str,
    music_vol: int,
    room_vol: int,
    trim_lead_in: int,
):
    job = SYNC_LINK_JOBS.get(job_id)
    if not job:
        return
    sdir = UPLOADS_DIR / sid
    sdir.mkdir(parents=True, exist_ok=True)
    job["status"] = "processing"
    job["step"] = "downloading"
    job["stepText"] = "Đang tải song song video Google Photos & nhạc gốc..."
    job["startedAt"] = time.time()

    try:
        # 1. Tải song song video (Google Photos / Link) và audio 320kbps nhạc gốc
        vid_task = asyncio.to_thread(download_video_from_link, video_url, sdir)
        mus_task = download_media(music_url, "audio_320")
        (nhay_path, source_mode), (dl_mus_path, dl_mus_name, _) = await asyncio.gather(vid_task, mus_task)

        mus_ext = dl_mus_path.suffix.lower() or ".mp3"
        goc_path = sdir / f"goc{mus_ext}"
        shutil.move(str(dl_mus_path), str(goc_path))
        if dl_mus_path.parent.exists() and not any(dl_mus_path.parent.iterdir()):
            shutil.rmtree(dl_mus_path.parent, ignore_errors=True)

        vmeta = await asyncio.to_thread(probe_video, nhay_path)
        vmeta["sizeMb"] = round(nhay_path.stat().st_size / (1024 * 1024), 2)
        job["videoMeta"] = vmeta
        job["sourceMode"] = source_mode
        job["musicTitle"] = Path(dl_mus_name or "Nhac_Goc").stem

        # 2. Tự động đo khớp nhịp mili-giây
        job["step"] = "analyzing"
        job["stepText"] = "Đang phân tích sóng âm & tự động căn khớp nhịp..."
        analysis = await run_analysis(nhay_path, goc_path)
        offset_ms = int(round(analysis["offset_ms"]))
        job["offsetMs"] = offset_ms
        job["confidenceLevel"] = analysis.get("confidence_level")
        job["confidenceRatio"] = analysis.get("confidence_ratio")

        # 3. Ghép video + nhạc gốc để xem Preview ngay (và sẵn sàng tải về)
        job["step"] = "rendering"
        job["stepText"] = "Đang ghép nhạc gốc vào video (giữ nguyên độ nét gốc)..."
        rendered = await render_video(
            sessionId=sid,
            offsetMs=offset_ms,
            musicVol=music_vol,
            roomVol=room_vol,
            trimLeadIn=trim_lead_in,
            trimStart=None,
            trimEnd=None,
            resolutionMode="original",
            zoomEnabled=0,
            zoomSpeed=20,
            zoomRange=20,
            background=False,
        )

        out_name = rendered["filename"]
        clean_title = re.sub(r"[^a-zA-Z0-9_\-\sÀ-ỹ]", "", job["musicTitle"]).strip()[:48] or "Video_Synced"
        pretty_name = f"DuyK_Synced_{clean_title}.mp4"
        job["status"] = "done"
        job["step"] = "done"
        job["stepText"] = "Đã ghép xong! Bạn có thể xem Preview bên dưới."
        job["finishedAt"] = time.time()
        job["streamUrl"] = rendered["downloadUrl"]
        job["downloadUrl"] = f"/exports/{out_name}?download=1&name={quote(pretty_name)}"
        job["filename"] = pretty_name
        job["fileSize"] = rendered.get("fileSize")
        job["renderTimeSec"] = rendered.get("renderTimeSec")
    except Exception as exc:
        job["status"] = "error"
        job["step"] = "error"
        job["error"] = str(exc)
        job["finishedAt"] = time.time()


@app.post("/api/sync-links/start")
async def api_sync_links_start(request: Request):
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    video_url = str(data.get("videoUrl") or "").strip()
    music_url = str(data.get("musicUrl") or "").strip()
    if not video_url or not music_url:
        raise HTTPException(status_code=400, detail="Vui lòng dán đủ cả Link Video Google Photos và Link Nhạc Gốc.")

    music_vol = max(0, min(150, int(data.get("musicVol", 100))))
    room_vol = max(0, min(100, int(data.get("roomVol", 0))))
    trim_lead_in = 1 if bool(data.get("trimLeadIn", False)) else 0

    now_ts = time.time()
    for old_id in [k for k, v in list(SYNC_LINK_JOBS.items()) if now_ts - v.get("createdAt", now_ts) > 7200]:
        SYNC_LINK_JOBS.pop(old_id, None)

    sid = uuid.uuid4().hex[:12]
    job_id = f"sl_{uuid.uuid4().hex[:10]}"
    SYNC_LINK_JOBS[job_id] = {
        "jobId": job_id,
        "sessionId": sid,
        "status": "queued",
        "step": "queued",
        "stepText": "Đang khởi tạo tiến trình...",
        "createdAt": now_ts,
        "startedAt": None,
        "finishedAt": None,
        "offsetMs": None,
        "confidenceLevel": None,
        "confidenceRatio": None,
        "videoMeta": None,
        "sourceMode": None,
        "musicTitle": None,
        "streamUrl": None,
        "downloadUrl": None,
        "filename": None,
        "fileSize": None,
        "renderTimeSec": None,
        "error": None,
    }

    asyncio.create_task(
        _run_sync_links_job(
            job_id=job_id,
            sid=sid,
            video_url=video_url,
            music_url=music_url,
            music_vol=music_vol,
            room_vol=room_vol,
            trim_lead_in=trim_lead_in,
        )
    )
    return {"ok": True, "jobId": job_id, "sessionId": sid, "status": "queued"}


@app.get("/api/sync-links/status/{job_id}")
async def api_sync_links_status(job_id: str):
    if not re.fullmatch(r"sl_[a-f0-9]+", job_id):
        raise HTTPException(status_code=400, detail="Job ID không hợp lệ.")
    job = SYNC_LINK_JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Không tìm thấy tiến trình ghép nhạc hoặc đã hết hạn.")
    elapsed = round(time.time() - (job.get("startedAt") or job.get("createdAt") or time.time()), 1)
    return {
        "ok": True,
        "jobId": job_id,
        "sessionId": job["sessionId"],
        "status": job["status"],
        "step": job["step"],
        "stepText": job["stepText"],
        "elapsedSec": elapsed,
        "offsetMs": job["offsetMs"],
        "confidenceLevel": job["confidenceLevel"],
        "confidenceRatio": job["confidenceRatio"],
        "videoMeta": job["videoMeta"],
        "sourceMode": job["sourceMode"],
        "musicTitle": job["musicTitle"],
        "streamUrl": job["streamUrl"],
        "downloadUrl": job["downloadUrl"],
        "filename": job["filename"],
        "fileSize": job["fileSize"],
        "renderTimeSec": job["renderTimeSec"],
        "error": job["error"],
    }


@app.get("/exports/{filename}")
async def get_export(filename: str, download: Optional[bool] = False, name: Optional[str] = None):
    """
    Download or stream rendered video/audio with byte-range and Content-Disposition support.
    download=True sends attachment header to prevent browser aborts on mobile / Cloudflare tunnel.
    """
    if ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Tên file không hợp lệ")
    file_path = EXPORTS_DIR / filename
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="File video không tồn tại hoặc đã hết hạn")

    disp = "attachment" if download else "inline"
    lower = filename.lower()
    if lower.endswith(".zip"):
        mtype = "application/zip"
    elif lower.endswith(".mp3"):
        mtype = "audio/mpeg"
    elif lower.endswith(".wav"):
        mtype = "audio/wav"
    elif lower.endswith(".m4a"):
        mtype = "audio/mp4"
    else:
        mtype = "video/mp4"
    return FileResponse(
        path=str(file_path),
        filename=safe_download_name(name or filename) if download else None,
        media_type=mtype,
        content_disposition_type=disp,
        headers={
            "Accept-Ranges": "bytes",
            "Cache-Control": "public, max-age=3600"
        }
    )


@app.get("/api/download/{filename}")
async def download_file(filename: str):
    """Direct forced-attachment download link."""
    return await get_export(filename, download=True)


class MediaInfoPayload(BaseModel):
    url: str


@app.post("/api/downloader/info")
async def api_downloader_info(payload: MediaInfoPayload):
    """Lấy thông tin và danh sách định dạng hỗ trợ tải cho video/bài hát."""
    return await get_media_info(payload.url)


@app.get("/api/downloader/download")
async def api_downloader_download(url: str, format_id: str):
    """Tải và chuyển đổi media, stream trực tiếp về máy khách hàng kèm header attachment."""
    file_path, filename, media_type = await download_media(url, format_id)

    def cleanup_task():
        try:
            if file_path.exists():
                file_path.unlink()
            parent = file_path.parent
            if parent.exists() and not any(parent.iterdir()):
                shutil.rmtree(parent, ignore_errors=True)
        except Exception:
            pass

    import unicodedata
    ascii_name = unicodedata.normalize('NFKD', filename).encode('ascii', 'ignore').decode('ascii').strip()
    if not ascii_name:
        ascii_name = f"StyleFit_Download.{filename.split('.')[-1]}"
    quoted_name = quote(filename)

    return FileResponse(
        path=str(file_path),
        filename=ascii_name,
        media_type=media_type,
        content_disposition_type="attachment",
        background=BackgroundTask(cleanup_task),
        headers={
            "Content-Disposition": f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{quoted_name}',
            "Cache-Control": "no-store, no-cache, must-revalidate",
        }
    )


# ==============================================================================
# STYLEFIT DROP - DIRECT HTTP FALLBACK & POLLING
# ==============================================================================
drop_rooms = {}  # room_id -> list of file records

@app.post("/api/drop/upload")
async def api_drop_upload(
    room: str = Form(...),
    sender_name: str = Form("Thiết bị đối tác"),
    file: UploadFile = File(...)
):
    """Fallback trực tiếp: Nhận file tải lên từ điện thoại khi WebRTC P2P không kết nối được."""
    try:
        room_clean = re.sub(r'[^a-zA-Z0-9_-]', '', room)
        safe_filename = re.sub(r'[^a-zA-Z0-9_.-]', '_', file.filename or 'video.mp4')
        dest_filename = f"drop_{room_clean}_{int(time.time())}_{safe_filename}"
        dest_path = UPLOADS_DIR / dest_filename
        
        with open(dest_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        file_size = dest_path.stat().st_size
        file_url = f"/api/drop/file/{dest_filename}"
        
        file_info = {
            "name": file.filename or safe_filename,
            "size": file_size,
            "url": file_url,
            "sender": sender_name,
            "timestamp": int(time.time())
        }
        
        if room_clean not in drop_rooms:
            drop_rooms[room_clean] = []
        drop_rooms[room_clean].append(file_info)
        
        if len(drop_rooms[room_clean]) > 50:
            drop_rooms[room_clean] = drop_rooms[room_clean][-50:]
            
        print(f"[StyleFit Drop] Received file {file_info['name']} ({file_size} bytes) for room {room_clean}")
        return JSONResponse({"status": "ok", "file": file_info})
    except Exception as e:
        print(f"[StyleFit Drop Error] api_drop_upload: {e}")
        return JSONResponse({"status": "error", "message": str(e)}, status_code=500)


@app.post("/api/drop/upload_chunk")
async def api_drop_upload_chunk(
    room: str = Form(...),
    sender_name: str = Form("Thiết bị đối tác"),
    file_id: str = Form(...),
    filename: str = Form(...),
    chunk_index: int = Form(...),
    total_chunks: int = Form(...),
    chunk: UploadFile = File(...)
):
    """Nhận từng chunk 5MB để vượt qua giới hạn 100MB Cloudflare khi tải video 4K dung lượng lớn (1GB - 2GB) qua 4G."""
    try:
        room_clean = re.sub(r'[^a-zA-Z0-9_-]', '', room)
        safe_file_id = re.sub(r'[^a-zA-Z0-9_-]', '', file_id)
        safe_filename = re.sub(r'[^a-zA-Z0-9_.-]', '_', filename or 'video.mp4')
        
        chunk_dir = UPLOADS_DIR / f"drop_chunks_{room_clean}_{safe_file_id}"
        chunk_dir.mkdir(parents=True, exist_ok=True)
        
        part_path = chunk_dir / f"{chunk_index:05d}.part"
        with open(part_path, "wb") as f:
            shutil.copyfileobj(chunk.file, f)
            
        parts = sorted(list(chunk_dir.glob("*.part")))
        if len(parts) == total_chunks:
            dest_filename = f"drop_{room_clean}_{int(time.time())}_{safe_filename}"
            dest_path = UPLOADS_DIR / dest_filename
            with open(dest_path, "wb") as outfile:
                for p in parts:
                    with open(p, "rb") as infile:
                        shutil.copyfileobj(infile, outfile)
            
            shutil.rmtree(chunk_dir, ignore_errors=True)
            
            file_size = dest_path.stat().st_size
            file_url = f"/api/drop/file/{dest_filename}"
            file_info = {
                "name": filename or safe_filename,
                "size": file_size,
                "url": file_url,
                "sender": sender_name,
                "timestamp": int(time.time())
            }
            if room_clean not in drop_rooms:
                drop_rooms[room_clean] = []
            drop_rooms[room_clean].append(file_info)
            if len(drop_rooms[room_clean]) > 50:
                drop_rooms[room_clean] = drop_rooms[room_clean][-50:]
                
            print(f"[StyleFit Drop Chunk] Assembled {file_info['name']} ({file_size} bytes) for room {room_clean}")
            return JSONResponse({"status": "ok", "completed": True, "file": file_info})
            
        return JSONResponse({"status": "ok", "completed": False, "chunk_index": chunk_index, "total_chunks": total_chunks})
    except Exception as e:
        print(f"[StyleFit Drop Chunk Error] {e}")
        return JSONResponse({"status": "error", "message": str(e)}, status_code=500)

@app.get("/api/drop/poll")
async def api_drop_poll(room: str, since: int = 0):
    """Polling lấy danh sách file nhận được cho room."""
    room_clean = re.sub(r'[^a-zA-Z0-9_-]', '', room)
    files = drop_rooms.get(room_clean, [])
    new_files = [f for f in files if f.get("timestamp", 0) > since]
    return JSONResponse({"status": "ok", "files": new_files, "server_time": int(time.time())})

@app.get("/api/drop/file/{filename}")
async def api_drop_file(filename: str):
    """Tải file drop đã nhận."""
    safe_name = Path(filename).name
    file_path = UPLOADS_DIR / safe_name
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File không tồn tại")
    return FileResponse(path=str(file_path), filename=safe_name, media_type="application/octet-stream")


from studio_api import install_studio, studio_keep_until, safe_download_name, studio_active_count
install_studio(app, globals())

from powerup_api import install_powerup
install_powerup(app)


@app.get("/")
async def serve_root(request: Request):
    host = " ".join([
        request.headers.get("host") or "",
        request.headers.get("x-forwarded-host") or "",
        request.headers.get("x-orig-host") or "",
    ]).lower()
    site_override = (request.query_params.get("site") or "").lower()
    target = "tools.html" if ("duyk.id.vn" in host or "hub.stylefit.vn" in host or site_override == "tools") else "index.html"
    return FileResponse(str(BASE_DIR / target), media_type="text/html", headers={"Cache-Control": "no-cache"})


@app.get("/tools")
@app.get("/powerup")
@app.get("/netflix")
@app.get("/youtube")
async def serve_tools_page():
    return FileResponse(str(BASE_DIR / "tools.html"), media_type="text/html", headers={"Cache-Control": "no-cache"})


_YTSTUDIO_SKIP_RES_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "content-length",
    "server",
    "date",
}


def _proxy_ytstudio_sync(method: str, target_path: str, req_headers: dict, body: bytes):
    conn = http.client.HTTPConnection("127.0.0.1", 8089, timeout=180)
    try:
        fwd = {"Host": "127.0.0.1:8089", "X-Forwarded-Proto": "https"}
        for key in ("content-type", "cookie", "x-studio-token", "range", "accept"):
            for hk, hv in req_headers.items():
                if hk.lower() == key and hv:
                    fwd[hk] = hv
                    break
        conn.request(method, target_path, body=body if body else None, headers=fwd)
        resp = conn.getresponse()
        data = resp.read()
        raw_headers = [
            (k, v)
            for (k, v) in resp.getheaders()
            if k.lower() not in _YTSTUDIO_SKIP_RES_HEADERS
        ]
        return resp.status, raw_headers, data
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.get("/ytstudio")
async def redirect_ytstudio_slash(request: Request):
    qs = request.url.query
    target = "/ytstudio/" + (f"?{qs}" if qs else "")
    return RedirectResponse(url=target, status_code=307)


@app.api_route("/ytstudio/{subpath:path}", methods=["GET", "POST", "OPTIONS", "HEAD"])
async def proxy_ytstudio(request: Request, subpath: str = ""):
    target_path = "/" + subpath.lstrip("/")
    if request.url.query:
        target_path += "?" + request.url.query
    body = await request.body()
    try:
        status_code, raw_headers, data = await asyncio.to_thread(
            _proxy_ytstudio_sync,
            request.method,
            target_path,
            dict(request.headers),
            body,
        )
    except Exception:
        msg = "Mini PC ở nhà hoặc SSH Reverse Tunnel đang tắt. Hãy mở Chay_He_Thong_Tu_Xa.bat trên Mini PC."
        accept = (request.headers.get("accept") or "").lower()
        if not subpath.startswith("api/") and "text/html" in accept:
            offline_html = (
                "<!DOCTYPE html><html lang='vi'><head><meta charset='utf-8'/>"
                "<meta name='viewport' content='width=device-width,initial-scale=1'/>"
                "<title>Studio Đang Tạm Ngắt</title>"
                "<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;"
                "background:#0f172a;color:#e2e8f0;font-family:system-ui,sans-serif;padding:24px;text-align:center}"
                ".box{max-width:440px;background:#1e293b;border:1px solid rgba(255,255,255,.12);border-radius:16px;padding:24px}"
                "h2{margin:0 0 10px;font-size:18px;color:#fbbf24}p{margin:0;font-size:14px;line-height:1.6;color:#cbd5e1}</style>"
                f"</head><body><div class='box'><h2>YouTube AI Studio Chưa Kết Nối</h2><p>{html.escape(msg)}</p></div></body></html>"
            )
            return Response(content=offline_html, status_code=503, media_type="text/html")
        return JSONResponse(status_code=503, content={"ok": False, "error": msg})

    out = Response(content=data, status_code=status_code)
    for hk, hv in raw_headers:
        out.headers.append(hk, hv)
    return out


app.mount("/exports", StaticFiles(directory=str(EXPORTS_DIR)), name="exports")
app.mount("/", StaticFiles(directory=str(BASE_DIR), html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8088)
