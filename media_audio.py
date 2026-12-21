"""Shared audio-track selection for analysis, preview and export (including iPhone APAC)."""
import json
import subprocess
from functools import lru_cache
from pathlib import Path


class AudioError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def audio_decoders():
    result = subprocess.run(['ffmpeg', '-hide_banner', '-decoders'],
                            capture_output=True, text=True, timeout=15)
    return {line.split()[1] for line in result.stdout.splitlines()
            if len(line.split()) >= 2 and line.strip().startswith('A')}


def probe_audio(path):
    result = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a',
                             '-show_streams', '-of', 'json', str(path)],
                            capture_output=True, text=True, timeout=30)
    try:
        streams = json.loads(result.stdout).get('streams', [])
    except ValueError:
        streams = []
    if not streams:
        raise AudioError('Tệp không có âm thanh đọc được. Hãy chọn video có tiếng hoặc xuất lại tệp hoàn chỉnh.')
    return streams


@lru_cache(maxsize=128)
def _select(path, size, modified):
    streams = list(probe_audio(path))
    decoders = audio_decoders()
    # Prefer ordinary stereo AAC over spatial/auxiliary tracks, then default tracks.
    streams.sort(key=lambda s: (s.get('codec_name') != 'aac',
                                not s.get('disposition', {}).get('default'), s['index']))
    for stream in streams:
        if stream.get('codec_name') not in decoders:
            continue
        result = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-map',
                                 f"0:{stream['index']}", '-t', '0.5', '-ac', '1',
                                 '-ar', '8000', '-f', 'f32le', '-'],
                                capture_output=True, timeout=30)
        if result.stdout:
            return stream['index']
    if any(s.get('codec_tag_string') == 'apac' or 'apac' in s.get('codec_name', '') for s in streams):
        raise AudioError('Video chỉ có âm thanh không gian Apple APAC không giải mã được trên máy chủ. '
                         'Hãy xuất/chia sẻ lại video với âm thanh AAC stereo, hoặc tắt Spatial Audio khi quay.')
    raise AudioError('Không giải mã được track âm thanh. Hãy xuất lại video/nhạc thành MP4 hoặc M4A với âm thanh AAC.')


def select_audio_stream(path):
    path = Path(path).resolve()
    st = path.stat()
    return _select(str(path), st.st_size, st.st_mtime_ns)
