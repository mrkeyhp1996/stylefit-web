import os
import sys
import re
import time
import uuid
import shutil
import math
import contextvars
import threading
import tempfile
import asyncio
import subprocess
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
from starlette.background import BackgroundTask
from pydantic import BaseModel
from urllib.parse import quote

import syncfinder
from syncfinder import find_offset, detect_kick_beats
from media_audio import select_audio_stream, AudioError
from media_downloader import get_media_info, download_media, cleanup_temp_downloads

BASE_DIR = Path(__file__).resolve().parent
EXPORTS_DIR = BASE_DIR / "exports"
UPLOADS_DIR = BASE_DIR / "uploads"
EXPORTS_DIR.mkdir(exist_ok=True)
UPLOADS_DIR.mkdir(exist_ok=True)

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
        request.url.path.lower().endswith((".py", ".log", ".bat", ".md")) or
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


@app.post("/api/lead")
async def register_lead(request: Request):
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    name = (data.get("name") or "").strip()
    phone = (data.get("phone") or "").strip()
    branch = data.get("branch") or "Thiên Lôi"
    session_time = data.get("time") or "Ca Chiều / Tối"
    goal = data.get("goal") or "Giảm mỡ & Học nhảy Step Dance"

    if not name or not phone:
        raise HTTPException(status_code=400, detail="Vui lòng nhập họ tên và số điện thoại")

    lead_entry = {
        "id": str(uuid.uuid4())[:8],
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "name": name,
        "phone": phone,
        "branch": branch,
        "sessionTime": session_time,
        "goal": goal,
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

    return {
        "ok": True,
        "message": f"Cảm ơn {name}! StyleFit đã nhận thông tin và sẽ gọi tư vấn trong 15 phút.",
    }


@app.get("/exports/{filename}")
async def get_export(filename: str, download: Optional[bool] = False, name: Optional[str] = None):
    """
    Download or stream rendered video with byte-range and Content-Disposition support.
    download=True sends attachment header to prevent browser aborts on mobile / Cloudflare tunnel.
    """
    if ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Tên file không hợp lệ")
    file_path = EXPORTS_DIR / filename
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="File video không tồn tại hoặc đã hết hạn")

    disp = "attachment" if download else "inline"
    return FileResponse(
        path=str(file_path),
        filename=safe_download_name(name or filename) if download else None,
        media_type="application/zip" if filename.endswith(".zip") else "video/mp4",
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

app.mount("/exports", StaticFiles(directory=str(EXPORTS_DIR)), name="exports")
app.mount("/", StaticFiles(directory=str(BASE_DIR), html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8088)
