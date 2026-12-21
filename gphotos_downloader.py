import html
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/128.0.0.0 Safari/537.36"
)


def _is_google_photos_url(url: str) -> bool:
    u = url.lower()
    return "photos.app.goo.gl/" in u or "photos.google.com/" in u


def _download_stream_to_file(url: str, dest: Path, referer: str = "https://photos.google.com/") -> Path:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": BROWSER_UA,
            "Referer": referer,
            "Accept": "*/*",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "text/html" in ctype:
            raise RuntimeError("Link trả về trang HTML thay vì file video.")
        with open(dest, "wb") as f:
            shutil.copyfileobj(resp, f, length=1024 * 1024)
    if not dest.exists() or dest.stat().st_size < 16_000:
        dest.unlink(missing_ok=True)
        raise RuntimeError("File video tải về bị rỗng hoặc quá nhỏ.")
    return dest


def _extract_gphotos_candidates(page_html: str) -> list[tuple[str, str]]:
    """
    Trả về danh sách (source_label, download_url) theo thứ tự ưu tiên chất lượng cao nhất:
    1. video-downloads.googleusercontent.com (file gốc từ nút Download của Google Photos)
    2. lh3.googleusercontent.com/pw/...=dv (download video stream chất lượng cao nhất)
    3. lh3.googleusercontent.com/pw/...=m37 / =m22 / =m18 (luồng MP4 1080p/720p fallback)
    """
    unescaped = html.unescape(page_html).replace("\\u003d", "=").replace("\\u0026", "&").replace("\\/", "/")
    candidates: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(label: str, u: str):
        u_clean = u.strip().rstrip('"\'\\,);]')
        if u_clean and u_clean not in seen:
            seen.add(u_clean)
            candidates.append((label, u_clean))

    # 1. Link download gốc của Google Photos
    for m in re.finditer(r"https://video-downloads\.googleusercontent\.com/[A-Za-z0-9_\-/?=&.%]+", unescaped):
        add("gphotos_original", m.group(0))

    # 2. Link lh3.googleusercontent.com/pw/... (nhận diện media item video trên trang share)
    pw_urls = re.findall(r"https://lh3\.googleusercontent\.com/pw/[A-Za-z0-9_\-]+", unescaped)
    # Ưu tiên các ID xuất hiện trong block chính (thường là ID dài > 40 ký tự)
    unique_pw = []
    for u in pw_urls:
        if len(u) > 60 and u not in unique_pw:
            unique_pw.append(u)

    for base in unique_pw[:3]:
        add("gphotos_dv", f"{base}=dv")
    for base in unique_pw[:2]:
        add("gphotos_m37", f"{base}=m37")
        add("gphotos_m22", f"{base}=m22")

    return candidates


def _has_valid_video_stream(path: Path) -> bool:
    ffprobe = shutil.which("ffprobe") or "ffprobe"
    try:
        res = subprocess.run(
            [
                ffprobe,
                "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height",
                "-of", "csv=p=0",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return res.returncode == 0 and "," in (res.stdout or "")
    except Exception:
        return path.exists() and path.stat().st_size > 50_000


def _download_with_ytdlp(url: str, dest: Path) -> Path:
    ytdlp = shutil.which("yt-dlp") or "/opt/stylefit/venv/bin/yt-dlp"
    tmp_tpl = str(dest.parent / "nhay_dl.%(ext)s")
    cmd = [
        ytdlp,
        "--no-playlist",
        "-f", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "--merge-output-format", "mp4",
        "-o", tmp_tpl,
        url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "")[-350:]
        raise RuntimeError(f"yt-dlp không tải được video: {err}")

    found = next(
        (p for p in dest.parent.glob("nhay_dl.*") if p.is_file() and not p.name.endswith(".part")),
        None,
    )
    if not found:
        raise RuntimeError("Không tìm thấy file video sau khi tải.")
    if dest.exists():
        dest.unlink(missing_ok=True)
    shutil.move(str(found), str(dest))
    return dest


def download_video_from_link(url: str, dest_dir: Path) -> tuple[Path, str]:
    """
    Tải video từ link chia sẻ Google Photos (ưu tiên file gốc =dv / video-downloads)
    hoặc fallback yt-dlp cho các nguồn link khác (YouTube/TikTok/Drive/Direct MP4).
    Trả về (đường dẫn file nhay.mp4, nhãn nguồn tải).
    """
    url = (url or "").strip()
    if not url or not re.match(r"^https?://", url, re.IGNORECASE):
        raise RuntimeError("Link video không hợp lệ (phải bắt đầu bằng http:// hoặc https://).")

    dest_dir.mkdir(parents=True, exist_ok=True)
    out_path = dest_dir / "nhay.mp4"

    if _is_google_photos_url(url):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": BROWSER_UA,
                "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                final_url = resp.geturl()
                page_html = resp.read().decode("utf-8", errors="ignore")
        except Exception as exc:
            raise RuntimeError(
                f"Không truy cập được link Google Photos ({exc}). "
                "Hãy đảm bảo link được tạo bằng nút 'Chia sẻ -> Tạo đường liên kết' công khai."
            )

        candidates = _extract_gphotos_candidates(page_html)
        last_err = None
        for label, cand_url in candidates:
            try:
                _download_stream_to_file(cand_url, out_path, referer=final_url)
                if _has_valid_video_stream(out_path):
                    return out_path, label
                out_path.unlink(missing_ok=True)
            except Exception as exc:
                last_err = exc
                out_path.unlink(missing_ok=True)

        # Fallback cuối bằng yt-dlp nếu trang share có định dạng đặc biệt
        try:
            _download_with_ytdlp(final_url, out_path)
            if _has_valid_video_stream(out_path):
                return out_path, "ytdlp_fallback"
        except Exception as exc:
            last_err = exc

        raise RuntimeError(
            "Không tìm thấy luồng video trong link Google Photos này. "
            "Hãy chắc chắn bạn copy link của đúng 1 video (không phải thư mục rỗng) và đã bật 'Tạo đường liên kết'. "
            f"Chi tiết: {last_err}"
        )

    # Nếu không phải Google Photos: thử tải direct MP4 hoặc yt-dlp
    if re.search(r"\.(mp4|mov|m4v)(\?|$)", url, re.IGNORECASE):
        try:
            _download_stream_to_file(url, out_path, referer=url)
            if _has_valid_video_stream(out_path):
                return out_path, "direct_video"
        except Exception:
            out_path.unlink(missing_ok=True)

    _download_with_ytdlp(url, out_path)
    if not _has_valid_video_stream(out_path):
        raise RuntimeError("Link không chứa luồng video hợp lệ.")
    return out_path, "ytdlp"
