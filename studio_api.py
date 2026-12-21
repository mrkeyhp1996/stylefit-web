"""Weekly Studio media operations. No new database: only expiring file/job receipts.

Weekly drafts live on the user's device. Session IDs are unguessable bearer capabilities;
never enumerate sessions or include their paths in errors. Supabase remains the sole DB.
"""
import asyncio
import hashlib
import json
import os
import re
import shutil
import time
import threading
import uuid
import zipfile
from pathlib import Path
from typing import Literal, Optional

from fastapi import HTTPException
from pydantic import BaseModel, Field, ConfigDict

RETENTION = 8 * 24 * 3600
TASKS = {}
RECEIPT_LOCK = threading.RLock()
R = None
SID = re.compile(r'^[a-zA-Z0-9]{12,80}$')
RID = re.compile(r'^[a-f0-9]{32}$')


def studio_active_count():
    return sum(not entry["task"].done() for entry in list(TASKS.values()))


def safe_download_name(name):
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(name)).strip(' .')[:180]
    return value or 'StyleFit_Video.mp4'


def studio_keep_until(path):
    """Cleanup consults this lease, not file mtimes modified by reads/retries."""
    path = Path(path)
    lease = path / '.studio-lease' if path.is_dir() else path.parent / '.leases' / path.name
    try:
        with RECEIPT_LOCK:
            return float(lease.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return 0


def lease(path, expires=None):
    expires = expires or time.time() + RETENTION
    target = path / '.studio-lease' if path.is_dir() else path.parent / '.leases' / path.name
    target.parent.mkdir(exist_ok=True, parents=True)
    with RECEIPT_LOCK:
        target.write_text(str(expires), encoding='utf-8')
    return expires


def session(sid, create=False):
    if not SID.fullmatch(sid):
        raise HTTPException(400, 'Mã phiên không hợp lệ.')
    path = R['UPLOADS_DIR'] / sid
    if create:
        path.mkdir(exist_ok=True, parents=True)
    if not path.is_dir():
        raise HTTPException(404, 'Tệp đã hết hạn. Chọn lại tệp trên thiết bị để tải tiếp.')
    return path


def save_receipt(path, data):
    tmp = path.with_suffix('.writing')
    with RECEIPT_LOCK:
        tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding='utf-8')
        tmp.replace(path)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)


class SessionRequest(StrictModel):
    sessionId: str


class LinkRequest(SessionRequest):
    songSessionId: str


class RenderOptions(StrictModel):
    offsetMs: int = Field(0, ge=-86400000, le=86400000)
    musicVol: int = Field(100, ge=0, le=100)
    roomVol: int = Field(0, ge=0, le=100)
    trimStart: float = Field(0, ge=0)
    trimEnd: Optional[float] = Field(None, gt=0)
    resolutionMode: Literal['original', 'tiktok_1080p'] = 'original'
    zoomEnabled: int = Field(0, ge=0, le=1)
    zoomSpeed: int = Field(20, ge=5, le=100)
    zoomRange: int = Field(20, ge=5, le=40)


class TaskRequest(SessionRequest):
    requestId: str
    action: Literal['analyze', 'preview', 'render', 'source']
    options: RenderOptions = Field(default_factory=RenderOptions)
    position: Literal['start', 'middle', 'end'] = 'start'


class ArchiveRequest(SessionRequest):
    requestId: str
    files: list[str] = Field(min_length=1, max_length=60)
    names: dict[str, str] = Field(default_factory=dict, max_length=60)


def receipt_path(sid, rid):
    if not RID.fullmatch(rid):
        raise HTTPException(400, 'Mã tác vụ không hợp lệ.')
    return session(sid) / f'.work-{rid}.json'


def start_work(sid, rid, payload, work):
    path = receipt_path(sid, rid)
    signature = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    key = sid + rid
    try:
        with RECEIPT_LOCK:
            previous = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        previous = None
    if previous:
        if previous['signature'] != signature:
            raise HTTPException(409, 'Tác vụ đã có thông số khác. Hãy tạo lượt xử lý mới.')
        if previous['status'] == 'done' or (key in TASKS and not TASKS[key]['task'].done()):
            return previous
    for task_key, job in list(TASKS.items()):
        if job['task'].done() and time.time() - job['created'] > 3600:
            TASKS.pop(task_key, None)
    if sum(not job['task'].done() for job in TASKS.values()) >= 24:
        raise HTTPException(503, 'Hàng đợi đang đầy. Hãy chờ một video hoàn tất.')
    expires = lease(session(sid))
    state = {'status': 'running', 'requestId': rid, 'sessionId': sid,
             'signature': signature, 'created': time.time(), 'expiresAt': expires,
             'phase': 'Đang chờ máy chủ', 'percent': None, 'action': payload.get('action', 'archive')}
    save_receipt(path, state)
    last_write = [0]

    def progress(percent, phase):
        state.update(percent=round(percent, 1) if percent is not None else None, phase=phase)
        if time.time() - last_write[0] > 1:
            save_receipt(path, state)
            last_write[0] = time.time()

    async def execute():
        token = R['MEDIA_CONTEXT'].set({'progress': progress})
        try:
            state['result'] = await work(progress)
            state.update(status='done', percent=100, phase='Hoàn tất')
        except asyncio.CancelledError:
            state.update(status='interrupted', phase='Máy chủ khởi động lại. Có thể thử tiếp.')
        except Exception as exc:
            state.update(status='error', phase='Cần xử lý lại',
                         detail=exc.detail if isinstance(exc, HTTPException) else
                         'Không xử lý được tệp. Kiểm tra kết nối hoặc chọn lại tệp rồi thử tiếp.')
        finally:
            R['MEDIA_CONTEXT'].reset(token)
            save_receipt(path, state)

    TASKS[key] = {'task': asyncio.create_task(execute()), 'created': state['created']}
    return state.copy()


async def perform(req, progress):
    sdir = session(req.sessionId)
    if req.action == 'analyze':
        progress(None, 'Đang phân tích âm thanh và kiểm tra đầu / giữa / cuối')
        return await R['analyze'](req.sessionId, None, None, False)
    nhay = next(iter(sdir.glob('nhay.*')), None)
    if not nhay:
        raise HTTPException(409, 'Video chưa tải đủ. Chọn lại đúng tệp để tải tiếp.')
    meta = await asyncio.to_thread(R['probe_video'], nhay)
    opts = req.options.model_dump()
    start = opts['trimStart']
    end = min(opts['trimEnd'] or meta['duration'], meta['duration'])
    if end <= start:
        raise HTTPException(400, 'Vùng cắt phải nằm trong video và kết thúc sau điểm bắt đầu.')
    if req.action in ('preview', 'source'):
        span = min(6.0, end - start)
        if req.action == 'preview' and req.position == 'start':
            start = max(start, min(end - span, opts['offsetMs'] / 1000 - .75))
        if req.position == 'middle':
            start += max(0, (end - start - span) / 2)
        elif req.position == 'end':
            start = max(start, end - span)
        opts.update(trimStart=start, trimEnd=min(end, start + span))
        if req.action == 'source':
            opts.update(musicVol=0, roomVol=100, zoomEnabled=0)
            try:
                await asyncio.to_thread(R['select_audio_stream'], nhay)
            except R['AudioError']:
                opts['roomVol'] = 0
    cache_path = None
    if req.action != 'render':
        original = next(iter(sdir.glob('goc.*')), None)
        stamp = [(p.stat().st_size, p.stat().st_mtime_ns) for p in (nhay, original) if p]
        digest = hashlib.sha256(json.dumps({'v': 2, 'action': req.action, 'position': req.position, 'options': opts, 'stamp': stamp}, sort_keys=True).encode()).hexdigest()
        cache_path = sdir / f'.preview-{digest}.json'
        try:
            cached = json.loads(cache_path.read_text(encoding='utf-8'))
            if (R['EXPORTS_DIR'] / cached['filename']).is_file():
                cached['expiresAt'] = studio_keep_until(sdir)
                lease(R['EXPORTS_DIR'] / cached['filename'], cached['expiresAt'])
                progress(100, 'Dùng bản xem thử đã tạo, không kết xuất lại')
                return cached
        except (OSError, ValueError, KeyError):
            pass
    progress(None, 'Đang chờ kết xuất' if req.action == 'render' else 'Đang tạo bản xem thử thật')
    token = R['MEDIA_CONTEXT'].set({'progress': progress, 'preview': req.action != 'render', 'compatibility': opts['resolutionMode'] == 'tiktok_1080p'})
    try:
        result = await R['render_video'](sessionId=req.sessionId, trimLeadIn=0, background=False, **opts)
    finally:
        R['MEDIA_CONTEXT'].reset(token)
    lease(R['EXPORTS_DIR'] / result['filename'], studio_keep_until(sdir))
    output = {**result, 'sourceStart': start, 'sourceEnd': opts['trimEnd'] or end,
              'expiresAt': studio_keep_until(sdir), 'position': req.position,
              'preview': req.action != 'render'}
    if cache_path:
        save_receipt(cache_path, output)
    return output


def install_studio(app, runtime):
    global R
    R = runtime

    @app.post('/api/studio/lease')
    async def renew(req: SessionRequest):
        return {'expiresAt': lease(session(req.sessionId, create=True)), 'retentionDays': 8}

    @app.get('/api/studio/session/{sid}')
    async def get_session(sid: str):
        path = session(sid)
        return {'musicReady': any(path.glob('goc.*')), 'videoReady': any(path.glob('nhay.*')),
                'expiresAt': studio_keep_until(path)}

    @app.post('/api/studio/link-music')
    async def link_music(req: LinkRequest):
        origin = session(req.songSessionId)
        source = next(iter(origin.glob('goc.*')), None)
        if not source:
            raise HTTPException(409, 'Nhạc gốc đã hết hạn hoặc chưa tải đủ. Hãy chọn lại nhạc.')
        dest = session(req.sessionId, create=True)
        expires = lease(origin)
        async with R['UPLOAD_LOCKS'][hash(req.sessionId) % len(R['UPLOAD_LOCKS'])]:
            existing = next(iter(dest.glob('goc.*')), None)
            tag = dest / '.studio-music-source'
            try:
                same_source = tag.read_text(encoding='utf-8') == req.songSessionId
            except OSError:
                same_source = False
            if existing and not os.path.samefile(source, existing) and not same_source:
                raise HTTPException(409, 'Phiên video đã dùng bài khác. Hãy tạo video mới để tránh ghép nhầm.')
            if not existing:
                try:
                    os.link(source, dest / source.name)
                except OSError:
                    if shutil.disk_usage(dest).free < source.stat().st_size + 512 * 1024**2:
                        raise HTTPException(507, 'Không đủ dung lượng an toàn để dùng lại nhạc.')
                    tmp = dest / 'link-music.building'
                    await asyncio.to_thread(shutil.copyfile, source, tmp)
                    tmp.replace(dest / source.name)
            tag.write_text(req.songSessionId, encoding="utf-8")
            lease(dest, expires)
        return {'ok': True, 'expiresAt': expires}

    @app.post('/api/studio/tasks')
    async def submit(req: TaskRequest):
        return start_work(req.sessionId, req.requestId, req.model_dump(), lambda p: perform(req, p))

    @app.get('/api/studio/tasks/{sid}/{rid}')
    async def status(sid: str, rid: str):
        path = receipt_path(sid, rid)
        try:
            with RECEIPT_LOCK:
                state = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            raise HTTPException(404, 'Không tìm thấy tác vụ. Có thể thử lại từ dữ liệu đã tải.')
        if state['status'] == 'running' and sid + rid not in TASKS:
            state.update(status='interrupted', phase='Máy chủ đã khởi động lại. Bấm thử tiếp, không cần tải lại.')
        return state

    @app.post('/api/studio/archive')
    async def archive(req: ArchiveRequest):
        session(req.sessionId)
        paths = []
        for name in dict.fromkeys(req.files):
            if not re.fullmatch(r'StyleFit_Synced_[a-zA-Z0-9]+_[a-f0-9]+\.mp4', name):
                raise HTTPException(400, 'Tên tệp xuất không hợp lệ.')
            path = R['EXPORTS_DIR'] / name
            if not path.is_file():
                raise HTTPException(410, 'Có video đã hết hạn. Xuất lại trước khi đóng gói.')
            paths.append(path)

        async def work(progress):
            async with R['MEDIA_GATE']:
                name = f'StyleFit_BuoiTap_{uuid.uuid4().hex}.zip'
                dest = R['EXPORTS_DIR'] / name
                total = sum(p.stat().st_size for p in paths)
                if shutil.disk_usage(dest.parent).free < total + 512 * 1024**2:
                    raise HTTPException(507, 'Không đủ chỗ đóng ZIP. Hãy tải riêng từng video.')

                def pack():
                    completed = 0
                    with zipfile.ZipFile(dest, 'w', compression=zipfile.ZIP_STORED, allowZip64=True) as z:
                        for index, path in enumerate(paths):
                            title = safe_download_name(req.names.get(path.name, path.name))
                            if not title.lower().endswith('.mp4'):
                                title += '.mp4'
                            entry = f'{index + 1:02d}_{title}' if req.names else title
                            with path.open('rb') as src, z.open(entry, 'w', force_zip64=True) as output:
                                while data := src.read(1024**2):
                                    output.write(data)
                                    completed += len(data)
                                    progress(completed / max(total, 1) * 99, 'Đang đóng gói video vào ZIP')
                    return dest.stat().st_size
                size = await asyncio.to_thread(pack)
                expires = lease(dest)
                return {'filename': name, 'downloadUrl': f'/exports/{name}?download=1',
                        'fileSize': size, 'expiresAt': expires}
        return start_work(req.sessionId, req.requestId, {**req.model_dump(), 'action': 'archive'}, work)

    @app.on_event('shutdown')
    async def stop_studio():
        for entry in list(TASKS.values()):
            if not entry['task'].done():
                entry['task'].cancel()
