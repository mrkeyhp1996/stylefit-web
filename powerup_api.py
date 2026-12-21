"""
Power Up AI Choreography Assistant API Module.

Tích hợp Trợ lý Biên Đạo Kháng Lực Với Nhạc (DeepSeek Flash via Deploy.com + Deterministic 32-Beat Compiler)
vào duyk.id.vn mà không làm nghẽn MEDIA_GATE của công cụ ghép nhạc 4K.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import random
import re
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from powerup_catalog import (
    CATALOG_BY_ID,
    EQUIPMENT_OPTIONS,
    FOCUS_OPTIONS,
    MODE_OPTIONS,
    ensure_exercise_media,
    find_playlist_url,
    get_easy_option_vi,
    get_feel_target_vi,
    get_hana_youtube_ref,
    is_exercise_blacklisted,
    resolve_smart_weight,
)
from powerup_store import (
    clear_coach_anti_repeat,
    commit_workout_session,
    consume_coach_quota,
    get_coach,
    get_coach_quota_status,
    get_hmac_secret,
    get_llm_cache,
    get_recent_locked_exercises,
    get_session_by_share_code,
    get_session_for_coach,
    list_all_coaches,
    list_coach_sessions,
    record_exercise_feedback,
    select_music_tracks,
    select_smart_candidates,
    set_llm_cache,
    save_workout_session,
    update_coach_profile,
    update_workout_session_plan,
    upsert_coach_admin,
    verify_pin_and_get_coach,
)

DEPLOY_API_URL = "https://api-cdn.deploy.com/api/v1/chat/completions"
PRIMARY_MODEL = "deepseek-ai/deepseek-v4.1-flash-1214"
FALLBACK_MODEL = "zai-org/glm-5.3-flash"
MCP_CONFIG_PATH = Path(r"C:\Users\PC\.gemini\config\mcp_config.json")

SESSION_COOKIE_NAME = "pu_coach_sess"
SESSION_TTL_SEC = 30 * 86400

# Tách biệt hoàn toàn khỏi MEDIA_GATE để không tranh slot với render video 4K
POWERUP_GATE = asyncio.Semaphore(3)
POWERUP_JOBS: Dict[str, Dict[str, Any]] = {}
POWERUP_JOB_TTL = 3600

_CACHED_API_KEY: Optional[str] = None

# System prompt tĩnh súc tích đặt ở đầu để tận dụng Prefix Caching & rút ngắn thời gian phản hồi (<12s)
SYSTEM_PROMPT_CHOREO = """Bạn là Trợ lý Biên Đạo Kháng Lực Với Nhạc cho StyleFit StepHi (phương pháp Ngọc Tiến × DuyK StepHi).
Chỉ chọn exercise_id có trong CANDIDATES, KHÔNG tự bịa ID, KHÔNG trùng lặp.
Quy tắc:
1. Đặt bài Đa khớp (compound/combo) trước bài Cô lập (isolation); cân bằng Đẩy/Kéo (không toàn bài đẩy).
2. Phân tầng tạ theo dụng cụ đang có: Đa khớp lớn -> 3kg (hoặc 2kg); Combo/Ngực/Tay vừa -> 2kg; Cô lập vai/vai sau/kickback -> BẮT BUỘC 1kg bảo vệ khớp.
3. Viết tiếng Việt cực ngắn gọn cho Newbie: cue_downbeat <= 2-3 âm tiết phách 1 ("ÉP!", "KÉO!", "DANG!"); ẩn dụ 1 câu; STOP đỏ 1 câu; combo_4steps đúng 4 dòng ngắn gọn.

Trả về DUY NHẤT 1 JSON object hợp lệ (không giải thích ngoài JSON):
{"title":"Tiêu đề ngắn","coach_summary":"1-2 câu chiến lược tập & chia tạ","items":[{"exercise_id":"id_hop_le","weight_kg":1,"weight_reason":"Lý do ngắn","cue_downbeat":"KÉO!","metaphor_vi":"1 câu ẩn dụ","stop_warning":"1 câu STOP đỏ","feel_target_vi":"1 câu điểm phải thấy mỏi/căng","easy_option_vi":"1 câu giảm tải cho người mới","combo_4steps":["Bước 1 Base (2-2): ...","Bước 2 Mod (2-1-3): ...","Bước 3 Ghép: ...","Bước 4 Drop (Pulse 3x): ..."]}]}"""

SYSTEM_PROMPT_INTENSIVE = """Bạn là Trợ lý Huấn luyện Kháng Lực Chuyên Sâu cho StyleFit StepHi.
Chỉ chọn exercise_id có trong CANDIDATES, KHÔNG tự bịa ID, KHÔNG trùng lặp.
Quy tắc:
1. Đa khớp trước, Cô lập sau; ưu tiên an toàn khớp.
2. Phân tầng tạ: Đa khớp 3kg/2kg; Phối hợp 2kg; Cô lập vai 1kg.
3. Viết CỰC NGẮN GỌN (mỗi chuỗi 1 câu <= 15 chữ): cảm nhận cơ (feel_target_vi), lựa chọn dễ (easy_option_vi), STOP đỏ 1 câu, combo_4steps đúng 4 dòng ngắn gọn.

Trả về DUY NHẤT 1 JSON object hợp lệ:
{"title":"Tiêu đề ngắn","coach_summary":"1 câu mục tiêu","items":[{"exercise_id":"id_hop_le","weight_kg":2,"weight_reason":"Ngắn","cue_downbeat":"SIẾT!","metaphor_vi":"1 câu ngắn","stop_warning":"1 câu STOP đỏ","feel_target_vi":"1 câu cảm nhận cơ","easy_option_vi":"1 câu Easy Option","combo_4steps":["Vòng 1 Form: ...","Vòng 2 Chậm 3s: ...","Vòng 3 Hold 15s: ...","Easy Option: ..."]}]}"""


def _get_deploy_api_key() -> str:
    global _CACHED_API_KEY
    if _CACHED_API_KEY:
        return _CACHED_API_KEY
    env_key = (os.environ.get("DEEPSEEK_FLASH_API_KEY") or "").strip()
    if env_key:
        _CACHED_API_KEY = env_key
        return _CACHED_API_KEY
    if MCP_CONFIG_PATH.exists():
        try:
            cfg = json.loads(MCP_CONFIG_PATH.read_text(encoding="utf-8"))
            cfg_key = (
                cfg.get("mcpServers", {})
                .get("deepseek", {})
                .get("env", {})
                .get("DEEPSEEK_FLASH_API_KEY", "")
                .strip()
            )
            if cfg_key:
                _CACHED_API_KEY = cfg_key
                return _CACHED_API_KEY
        except Exception:
            pass
    return ""


def _sign_session_token(coach_id: str, ts: Optional[int] = None) -> str:
    stamp = int(ts if ts is not None else time.time())
    payload = f"{coach_id}|{stamp}"
    sig = hmac.new(get_hmac_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{coach_id}|{stamp}|{sig}"


def _verify_session_token(token: str) -> Optional[str]:
    if not token or token.count("|") != 2:
        return None
    coach_id, ts_str, sig = token.split("|", 2)
    try:
        ts_val = int(ts_str)
    except ValueError:
        return None
    if time.time() - ts_val > SESSION_TTL_SEC:
        return None
    expected = hmac.new(get_hmac_secret(), f"{coach_id}|{ts_val}".encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return None
    return coach_id


def _is_https_request(request: Request) -> bool:
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").lower()
    return proto == "https"


def _get_authenticated_coach(request: Request) -> Optional[Dict[str, Any]]:
    tok = request.cookies.get(SESSION_COOKIE_NAME) or ""
    if not tok:
        tok = (request.headers.get("x-powerup-token") or "").strip()
    if not tok:
        auth_h = (request.headers.get("authorization") or "").strip()
        if auth_h.lower().startswith("bearer "):
            tok = auth_h[7:].strip()
    coach_id = _verify_session_token(tok)
    if not coach_id:
        return None
    return get_coach(coach_id)


def _require_coach(request: Request) -> Dict[str, Any]:
    coach = _get_authenticated_coach(request)
    if not coach:
        raise HTTPException(status_code=401, detail="Vui lòng nhập mã PIN HLV để mở khóa Trợ Lý Power Up.")
    return coach


def _require_master(request: Request) -> Dict[str, Any]:
    coach = _require_coach(request)
    if coach.get("role") != "master":
        raise HTTPException(status_code=403, detail="Chỉ Master Admin (HLV DuyK) mới có quyền quản trị tài khoản HLV.")
    return coach


def _extract_json_object(raw_text: str) -> Optional[Dict[str, Any]]:
    if not raw_text:
        return None
    txt = raw_text.strip()
    # Gỡ markdown fence nếu có
    if "```" in txt:
        m = re.search(r"```(?:json)?\s*([\s\S]*?)```", txt, re.IGNORECASE)
        if m:
            txt = m.group(1).strip()
    try:
        parsed = json.loads(txt)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    # Thử tìm khối {...} lớn nhất
    start = txt.find("{")
    end = txt.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(txt[start:end + 1])
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return None


def _call_deploy_llm_sync(
    user_payload: str,
    deep_mode: bool = False,
    system_prompt: str = SYSTEM_PROMPT_CHOREO,
) -> Dict[str, Any]:
    """
    Gọi đồng bộ Deploy.com OpenAI-compatible endpoint (chạy qua asyncio.to_thread).
    Tự động failover sang model dự phòng nếu model chính gặp lỗi mạng/HTTP.
    """
    api_key = _get_deploy_api_key()
    if not api_key:
        return {"ok": False, "error": "Chưa cấu hình API key.", "model": "deterministic_fallback"}

    models_to_try = [PRIMARY_MODEL, FALLBACK_MODEL]
    temp = 0.38 if deep_mode else 0.55
    max_toks = 5500 if deep_mode else 4096

    for model_name in models_to_try:
        payload = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_payload},
            ],
            "temperature": temp,
            "max_tokens": max_toks,
        }
        req = urllib.request.Request(
            DEPLOY_API_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
                "User-Agent": "StyleFit-PowerUp/1.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=55) as resp:
                raw = json.loads(resp.read().decode("utf-8", errors="replace"))
            choice = (raw.get("choices") or [{}])[0]
            msg = choice.get("message") or {}
            content = msg.get("content") or ""
            parsed = _extract_json_object(content)
            if parsed and isinstance(parsed.get("items"), list) and parsed["items"]:
                return {
                    "ok": True,
                    "data": parsed,
                    "model": model_name,
                    "usage": raw.get("usage") or {},
                }
        except urllib.error.HTTPError:
            # Không đưa nội dung header/key vào lỗi
            continue
        except Exception:
            continue

    return {"ok": False, "error": "Deploy AI tạm bận, đã chuyển sang bộ biên dịch cục bộ.", "model": "deterministic_fallback"}


def _build_32beat_timeline(ex: Dict[str, Any], bpm: float, duration_sec: float, weight_kg: int, cue: str) -> List[Dict[str, str]]:
    """
    Bộ biên dịch tất định theo lưới 32 phách (1 Phrase = 8 bar @ 4/4) chuẩn Thầy Ngọc Tiến.
    Bảo đảm không vi phạm giới hạn T_ecc >= 0.60s khi cầm tạ.
    """
    safe_bpm = max(70.0, min(180.0, float(bpm or 126.0)))
    beat_sec = 60.0 / safe_bpm
    phrase_sec = 32.0 * beat_sec  # Thời lượng chuẩn 1 cụm 32 phách
    total_dur = max(135.0, float(duration_sec or 185.0))

    def fmt(s: float) -> str:
        s_clamped = max(0.0, min(total_dur, s))
        m = int(s_clamped // 60)
        sec = int(round(s_clamped % 60))
        if sec == 60:
            m += 1
            sec = 0
        return f"{m:02d}:{sec:02d}"

    t0 = 0.0
    t1 = min(total_dur - 40.0, max(12.0, phrase_sec))                   # Intro (1 phrase)
    t2 = min(total_dur - 30.0, t1 + 2.0 * phrase_sec)                   # Verse 1 (2 phrase)
    t3 = min(total_dur - 22.0, t2 + 1.5 * phrase_sec)                   # Pre-Chorus
    t4 = min(total_dur - 15.0, t3 + 2.0 * phrase_sec)                   # Chorus 1 Drop
    t5 = min(total_dur - 10.0, t4 + 1.0 * phrase_sec)                   # Bridge / Freeze
    t6 = min(total_dur - 6.0, max(t5 + phrase_sec, total_dur - 16.0))   # Chorus 2 Burnout
    t7 = total_dur                                                       # Outro

    tempo_mod = "Nhịp 2-1-3" if (weight_kg > 0 and safe_bpm > 100) else "Nhịp 1-1-2"
    tempo_burn = "Pulse 3x" if ex.get("plane") != "core" else "Freeze + Single"

    return [
        {
            "time": f"{fmt(t0)} - {fmt(t1)}",
            "phase": "Intro (Setup)",
            "tempo": "Không vào tạ",
            "action": ex["setup_vi"],
            "cue": "Ổn định chân & cột sống — Hít sâu chuẩn bị!",
        },
        {
            "time": f"{fmt(t1)} - {fmt(t2)}",
            "phase": "Verse 1 (Base)",
            "tempo": "Nhịp 2-2",
            "action": f"Vào nhịp chuẩn {ex['name_vi'].split('(')[0].strip()}: 2 phách mở/hạ — 2 phách phát lực (x8 lần).",
            "cue": f"Chuẩn bị... {cue} (Nhịp đều 2-2)",
        },
        {
            "time": f"{fmt(t2)} - {fmt(t3)}",
            "phase": "Pre-Chorus",
            "tempo": tempo_mod,
            "action": "Giữ đỉnh co cơ 1-2 giây tăng thời gian chịu tải (TUT), hít thở không nín hơi.",
            "cue": f"{cue} Giữ chặt 1 giây — Hạ êm có phanh!",
        },
        {
            "time": f"{fmt(t3)} - {fmt(t4)}",
            "phase": "Chorus 1 (Drop ⭐)",
            "tempo": "Pulse 3x",
            "action": "Điệp khúc bùng nổ: Nhắp 3 nhịp nhỏ tại điểm căng nhất rồi mới trả tạ (biên độ 5-10cm).",
            "cue": f"{cue} Nhấn 1... Nhấn 2... Nhấn 3... Bật về!",
        },
        {
            "time": f"{fmt(t4)} - {fmt(t5)}",
            "phase": "Bridge (Đổi nhịp)",
            "tempo": "Nhịp 2-2-4 / Freeze",
            "action": "Hạ tốc độ nửa nhịp 4-4 hoặc khóa tĩnh Isometric 4 phách khi nhạc lắng beat.",
            "cue": "GIỮ NGUYÊN! Cảm nhận từng thớ cơ đang siết cháy!",
        },
        {
            "time": f"{fmt(t5)} - {fmt(t6)}",
            "phase": "Chorus 2 (Burnout)",
            "tempo": tempo_burn,
            "action": "Cao trào về đích bám sát tiếng trống điệp khúc cuối, giữ vững trục lưng không vung đà.",
            "cue": f"Còn 2 cụm nữa! {cue} Mạnh mẽ lên nào!",
        },
        {
            "time": f"{fmt(t6)} - {fmt(t7)}",
            "phase": "Outro (Thả lỏng)",
            "tempo": "Giãn cơ",
            "action": "Hạ dụng cụ xuống thảm an toàn, xoay vai hít sâu thở dài phục hồi.",
            "cue": "Hạ tạ an toàn! Tuyệt vời cả lớp ơi!",
        },
    ]


def _default_combo_flow(ex: Dict[str, Any], cue: str) -> List[Dict[str, str]]:
    short_name = ex["name_vi"].split("(")[0].strip()
    return [
        {
            "step": "Bước 1 (Base Move)",
            "name": f"{short_name} Nhịp 2-2",
            "tempo": "Nhịp 2-2",
            "desc": "Làm quen quỹ đạo chuẩn: 2 nhịp vào lực, 2 nhịp thu về có kiểm soát.",
        },
        {
            "step": "Bước 2 (Modulation)",
            "name": "Giữ Đỉnh Tăng Tải",
            "tempo": "Nhịp 2-1-3",
            "desc": f"Khẩu lệnh '{cue}' dừng 1 nhịp siết đỉnh, hạ phanh chậm 3 nhịp kích hoạt sợi cơ sâu.",
        },
        {
            "step": "Bước 3 (Combo Ghép)",
            "name": "Đơn Xen Kẽ / Đổi Nhịp",
            "tempo": "Combo 2-2",
            "desc": "Ghép liên hoàn 1 nhịp đôi + 2 nhịp dồn tăng nhịp tim theo câu hát.",
        },
        {
            "step": "Bước 4 (Drop ⭐)",
            "name": "NHẤN 3 TẠI ĐIỂM CĂNG",
            "tempo": "Pulse 3x",
            "desc": "Tới Drop điệp khúc: nhắp 3 nhịp nhỏ 5-10cm giữ lực căng liên tục rồi trả về!",
        },
    ]


def _default_intensive_steps(ex: Dict[str, Any], work_sec: int, rest_sec: int, rounds: int, cue: str) -> List[Dict[str, str]]:
    short_name = ex["name_vi"].split("(")[0].strip()
    return [
        {
            "step": f"Vòng 1/{rounds} (Chuẩn Form)",
            "name": f"{short_name} · {work_sec}s",
            "tempo": f"{work_sec}s / {rest_sec}s",
            "desc": f"Đi chậm 100% biên độ đúng trục khớp, lắng nghe điểm siết cơ trước khi tăng tốc.",
        },
        {
            "step": f"Vòng 2/{rounds} (TUT Sâu)" if rounds >= 2 else "Phanh Chậm 3s",
            "name": "Hạ Chậm 3 Giây",
            "tempo": "TUT 3-1",
            "desc": f"Khẩu lệnh '{cue}' giữ 1s ở điểm căng nhất rồi hạ phanh chậm 3 giây.",
        },
        {
            "step": f"Vòng {rounds}/{rounds} (FINAL ⭐)",
            "name": "Đốt Sâu + Giữ 15s Cuối",
            "tempo": "Burn + Hold",
            "desc": "15 giây cuối giữ tĩnh hoặc nhắp biên độ 5cm tại điểm mỏi nhất — không bỏ hiệp!",
        },
        {
            "step": "Easy Option (Người mới)",
            "name": "Giảm Tải An Toàn",
            "tempo": "Option Nhẹ",
            "desc": get_easy_option_vi(ex),
        },
    ]


def _build_intensive_timeline(ex: Dict[str, Any], work_sec: int, rest_sec: int, rounds: int, cue: str) -> List[Dict[str, str]]:
    short_name = ex["name_vi"].split("(")[0].strip()
    feel = get_feel_target_vi(ex)
    easy = get_easy_option_vi(ex)
    rows = [
        {
            "time": "00:00 - 00:15",
            "phase": "Setup Chuẩn Trục",
            "tempo": "Chuẩn bị",
            "action": ex["setup_vi"],
            "cue": "Ổn định khớp, mở ngực, hít sâu trước tiếng bíp!",
        }
    ]
    cur = 15
    for r in range(1, rounds + 1):
        end_w = cur + work_sec
        is_final = r == rounds
        phase_lbl = f"Vòng {r}/{rounds} (FINAL ROUND ⭐)" if is_final else f"Vòng {r}/{rounds} (Work)"
        tempo_lbl = "Hold 15s + Burn" if is_final else f"WORK {work_sec}s"
        action_txt = (
            f"{short_name}: 30s đầu đi đều biên độ + 15s cuối giữ/nhắp tại điểm căng tối đa. {feel}"
            if is_final
            else f"{short_name}: Tập trung cảm nhận cơ ({feel})"
        )
        rows.append(
            {
                "time": f"{cur // 60:02d}:{cur % 60:02d} - {end_w // 60:02d}:{end_w % 60:02d}",
                "phase": phase_lbl,
                "tempo": tempo_lbl,
                "action": action_txt,
                "cue": f"{cue} Thở ra khi phát lực! (Easy: {easy[:65]})",
            }
        )
        end_r = end_w + rest_sec
        rows.append(
            {
                "time": f"{end_w // 60:02d}:{end_w % 60:02d} - {end_r // 60:02d}:{end_r % 60:02d}",
                "phase": f"Nghỉ Hồi Sức ({rest_sec}s)",
                "tempo": f"REST {rest_sec}s",
                "action": "Hạ dụng cụ an toàn, thả lỏng cổ vai, uống ngụm nước nhỏ.",
                "cue": "Hít sâu 4s - thở ra 6s! Chuẩn bị hiệp tiếp!",
            }
        )
        cur = end_r
    return rows


def _parse_combo_steps(ai: Dict[str, Any], base: Dict[str, Any], cue: str, training_mode: str = "music", work_sec: int = 45, rest_sec: int = 15, rounds: int = 3) -> List[Dict[str, str]]:
    """Chuyển đổi mượt cả hai format combo_flow (object list) hoặc combo_4steps (string list gọn)."""
    defaults = (
        _default_intensive_steps(base, work_sec, rest_sec, rounds, cue)
        if training_mode == "intensive"
        else _default_combo_flow(base, cue)
    )
    combo_raw = ai.get("combo_flow")
    if isinstance(combo_raw, list) and len(combo_raw) >= 4 and isinstance(combo_raw[0], dict):
        return [
            {
                "step": str(c.get("step") or defaults[i]["step"])[:40],
                "name": str(c.get("name") or defaults[i]["name"])[:65],
                "tempo": str(c.get("tempo") or defaults[i]["tempo"])[:24],
                "desc": str(c.get("desc") or defaults[i]["desc"])[:180],
            }
            for i, c in enumerate(combo_raw[:4])
        ]
    steps_raw = ai.get("combo_4steps")
    if isinstance(steps_raw, list) and len(steps_raw) >= 4:
        out = []
        for i in range(4):
            txt = str(steps_raw[i] or "").strip()
            parts = txt.split(":", 1)
            out.append(
                {
                    "step": defaults[i]["step"],
                    "name": (parts[0].strip()[:50] if len(parts) == 2 else defaults[i]["name"]),
                    "tempo": defaults[i]["tempo"],
                    "desc": (parts[1].strip()[:180] if len(parts) == 2 else txt[:180]) or defaults[i]["desc"],
                }
            )
        return out
    return defaults


def _default_focus_title(focus: str, num_exercises: int, training_mode: str = "music") -> str:
    prefix = "Chuyên Sâu" if training_mode == "intensive" else "Giáo Án"
    labels = {
        "upper": f"{prefix} {num_exercises} Bài Thân Trên Chuẩn Studio",
        "lower": f"{prefix} {num_exercises} Bài Chân & Mông Săn Chắc",
        "glutes_no_quad": f"{prefix} {num_exercises} Bài Mông Cao – Không To Đùi",
        "core": f"{prefix} {num_exercises} Bài Core Eo Thon Bụng Phẳng",
        "fullbody": f"{prefix} {num_exercises} Bài Toàn Thân Đốt Mỡ",
        "posture": f"{prefix} {num_exercises} Bài Mở Vai Chống Gù & Cổ Rùa",
        "recovery": f"{prefix} {num_exercises} Bài Giãn Cơ Sâu & Phục Hồi",
    }
    return labels.get(focus, f"{prefix} {num_exercises} Bài Power Up")


def _compile_workout_plan(
    coach: Dict[str, Any],
    focus: str,
    num_exercises: int,
    equipment_list: List[str],
    candidates: List[Dict[str, Any]],
    ai_raw: Optional[Dict[str, Any]],
    used_model: str,
    custom_music: Optional[Dict[str, Any]] = None,
    relaxed_anti_repeat: bool = False,
    training_mode: str = "music",
    intensive_config: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    """
    Hậu kiểm tất định cho cả 2 trường phái:
    - Chống ảo giác exercise_id & bài cấm & khóa trùng movement_family.
    - Sắp xếp thứ tự thần kinh (Compound / Combo trước Isolation).
    - Khóa phân tầng mức tạ (1kg cho cô lập vai/vai sau, 2-3kg cho đa khớp).
    - Biên dịch Timeline 32 phách (Kháng Lực Với Nhạc) hoặc Lịch Hiệp Đồng Hồ (Kháng Lực Chuyên Sâu).
    """
    coach_id = coach["coach_id"]
    t_mode = "intensive" if training_mode == "intensive" else "music"
    int_cfg = dict(intensive_config or {})
    work_sec = max(20, min(60, int(int_cfg.get("work_sec") or 45)))
    rest_sec = max(10, min(30, int(int_cfg.get("rest_sec") or 15)))
    rounds = max(1, min(4, int(int_cfg.get("rounds") or 3)))
    warmup_sec = 120
    cooldown_sec = 120
    ai_items = (ai_raw or {}).get("items") or []
    cand_map = {c["id"]: c for c in candidates}

    chosen_entries: List[Dict[str, Any]] = []
    seen_ids = set()
    seen_families = set()

    for item in ai_items:
        eid = str(item.get("exercise_id") or "").strip()
        if not eid or eid in seen_ids or is_exercise_blacklisted(eid):
            continue
        base = cand_map.get(eid) or CATALOG_BY_ID.get(eid)
        if not base:
            continue
        fam = base.get("movement_family") or eid
        if fam in seen_families:
            continue
        seen_ids.add(eid)
        seen_families.add(fam)
        chosen_entries.append({"base": base, "ai": item})
        if len(chosen_entries) >= num_exercises:
            break

    # Bù nếu AI trả thiếu hoặc bị lọc bài trùng khuôn chuyển động / bài cấm
    for cand in candidates:
        if len(chosen_entries) >= num_exercises:
            break
        fam = cand.get("movement_family") or cand["id"]
        if cand["id"] not in seen_ids and fam not in seen_families and not is_exercise_blacklisted(cand["id"]):
            seen_ids.add(cand["id"])
            seen_families.add(fam)
            chosen_entries.append({"base": cand, "ai": {}})

    # Thứ tự thần kinh: compound -> combo -> isolation (xáo trộn ngẫu nhiên các bài trong cùng bậc)
    tier_rank = {"compound": 0, "combo": 1, "isolation": 2}
    chosen_entries.sort(
        key=lambda pair: (tier_rank.get(pair["base"].get("tier_type", "isolation"), 2), random.random())
    )

    # Gán bài nhạc khớp BPM
    bpm_vals = [float(pair["base"]["bpm_range"][0] + pair["base"]["bpm_range"][1]) / 2.0 for pair in chosen_entries]
    min_b = min(bpm_vals) - 4.0 if bpm_vals else 122.0
    max_b = max(bpm_vals) + 4.0 if bpm_vals else 132.0
    matched_tracks = select_music_tracks(coach_id, min_b, max_b, count=max(num_exercises, 4))

    # Đảm bảo ảnh sẵn sàng song song trước khi trả kết quả
    with ThreadPoolExecutor(max_workers=4) as pool:
        media_results = list(pool.map(lambda p: ensure_exercise_media(p["base"], allow_network=True), chosen_entries))

    compiled_exercises: List[Dict[str, Any]] = []
    for idx, pair in enumerate(chosen_entries):
        base = pair["base"]
        ai = pair["ai"]
        media = media_results[idx]

        # Tính mức tạ an toàn từ smart weight + kiểm tra nếu AI tự đề xuất
        safe_kg, load_label, load_reason = resolve_smart_weight(base, equipment_list)
        if ai.get("weight_reason") and isinstance(ai.get("weight_reason"), str):
            ai_reason = ai["weight_reason"].strip()[:140]
            if ai_reason:
                load_reason = ai_reason

        # Nhạc cho bài này
        if custom_music and float(custom_music.get("bpm") or 0) > 0:
            track_title = custom_music.get("title") or "Nhạc tự chọn của HLV"
            track_artist = "Tệp / Link của bạn"
            track_bpm = round(float(custom_music["bpm"]), 1)
            track_dur_sec = float(custom_music.get("durationSec") or 185.0)
            track_dur_str = f"{int(track_dur_sec // 60):02d}:{int(round(track_dur_sec % 60)):02d}"
            playlist_name = "Nhạc HLV tự nạp"
            playlist_url = ""
            tempo_session_id = custom_music.get("sessionId") or ""
        else:
            tr = matched_tracks[idx % len(matched_tracks)] if matched_tracks else {}
            track_title = tr.get("name") or "Trạng Tí"
            track_artist = tr.get("artists") or "365 Band"
            track_bpm = float(tr.get("bpm") or 125.0)
            track_dur_sec = float(tr.get("duration_sec") or 195.0)
            track_dur_str = tr.get("duration_str") or "03:15"
            playlist_name = tr.get("playlist") or "Kho nhạc Thầy Ngọc Tiến"
            playlist_url = tr.get("spotify_url") or find_playlist_url(playlist_name)
            tempo_session_id = ""

        cue = (ai.get("cue_downbeat") or base["default_cue"]).strip()[:36]
        metaphor = (ai.get("metaphor_vi") or base["default_metaphor"]).strip()[:220]
        stop_warn = (ai.get("stop_warning") or base["default_stop"]).strip()[:220]
        feel_target = (ai.get("feel_target_vi") or get_feel_target_vi(base)).strip()[:220]
        easy_option = (ai.get("easy_option_vi") or get_easy_option_vi(base)).strip()[:220]
        combo_flow = _parse_combo_steps(ai, base, cue, t_mode, work_sec, rest_sec, rounds)

        timeline = (
            _build_intensive_timeline(base, work_sec, rest_sec, rounds, cue)
            if t_mode == "intensive"
            else _build_32beat_timeline(base, track_bpm, track_dur_sec, safe_kg, cue)
        )

        compiled_exercises.append(
            {
                "slot": idx + 1,
                "id": base["id"],
                "movement_family": base.get("movement_family") or base["id"],
                "name_vi": base["name_vi"],
                "plane": base["plane"],
                "push_pull_role": base["push_pull_role"],
                "tier_type": base["tier_type"],
                "equipment_tags": base["equipment_tags"],
                "weight_kg": safe_kg,
                "load_label": load_label,
                "load_reason": load_reason,
                "joint_risk_tags": base["joint_risk_tags"],
                "song_title": f"{track_title} — {track_artist}",
                "bpm": track_bpm,
                "duration_sec": track_dur_sec,
                "duration_str": track_dur_str,
                "playlist": playlist_name,
                "spotify_url": playlist_url,
                "tempo_session_id": tempo_session_id,
                "cue": cue,
                "metaphor": metaphor,
                "stop": stop_warn,
                "feel_target": feel_target,
                "easy_option": easy_option,
                "setup": base["setup_vi"],
                "video_url": media.get("video_url", ""),
                "img_start": media["img_start"],
                "img_peak": media["img_peak"],
                "img_end": media["img_end"],
                "hana_youtube": media.get("hana_youtube"),
                "media_source": media["media_source"],
                "combo_flow": combo_flow,
                "timeline": timeline,
            }
        )

    title = str((ai_raw or {}).get("title") or _default_focus_title(focus, len(compiled_exercises), t_mode)).strip()[:90]
    default_sum = (
        f"Lộ trình {rounds} vòng ({work_sec}s tập / {rest_sec}s nghỉ): ưu tiên đúng điểm cảm nhận cơ, có Easy Option giảm tải an toàn."
        if t_mode == "intensive"
        else "Giáo án sắp xếp theo thứ tự Đa khớp trước — Cô lập sau, kết hợp phân tầng tạ 3kg/2kg/1kg bảo vệ khớp vai & lưng dưới."
    )
    summary = str((ai_raw or {}).get("coach_summary") or default_sum).strip()[:280]
    if relaxed_anti_repeat:
        summary += " (Lưu ý: Bạn đã tập gần hết kho bài chủ đề này trong 72h qua nên hệ thống có bổ sung bài đã giãn thời gian)."

    total_int_sec = warmup_sec + (len(compiled_exercises) * rounds * (work_sec + rest_sec)) + cooldown_sec
    est_kcal = max(60, int(round((total_int_sec / 60.0) * (7.2 if focus != "recovery" else 4.2))))

    return {
        "title": title,
        "focus": focus,
        "training_mode": t_mode,
        "mode_label": "Kháng Lực Chuyên Sâu" if t_mode == "intensive" else "Kháng Lực Với Nhạc",
        "intensive_config": {
            "work_sec": work_sec,
            "rest_sec": rest_sec,
            "rounds": rounds,
            "warmup_sec": warmup_sec,
            "cooldown_sec": cooldown_sec,
            "total_sec": total_int_sec,
            "estimated_kcal": est_kcal,
        },
        "coach_summary": summary,
        "used_model": used_model,
        "equipment_used": equipment_list,
        "exercises": compiled_exercises,
    }


def _cleanup_old_jobs() -> None:
    now = time.time()
    for jid, j in list(POWERUP_JOBS.items()):
        if j.get("status") != "running" and (now - j.get("created", 0)) > POWERUP_JOB_TTL:
            POWERUP_JOBS.pop(jid, None)


def install_powerup(app: FastAPI) -> None:
    """Gắn toàn bộ router API của Trợ lý Power Up vào ứng dụng FastAPI chính."""

    @app.get("/api/powerup/me")
    async def pu_me(request: Request):
        coach = _get_authenticated_coach(request)
        if not coach:
            return JSONResponse(
                {
                    "authenticated": False,
                    "mode_options": MODE_OPTIONS,
                    "equipment_options": EQUIPMENT_OPTIONS,
                    "focus_options": FOCUS_OPTIONS,
                },
                headers={"Cache-Control": "no-store"},
            )
        quota = get_coach_quota_status(coach["coach_id"], coach["daily_quota"])
        locked = get_recent_locked_exercises(coach["coach_id"])
        history = list_coach_sessions(coach["coach_id"], limit=15)
        return JSONResponse(
            {
                "authenticated": True,
                "coach": coach,
                "quota": quota,
                "locked_exercises": locked,
                "history": history,
                "mode_options": MODE_OPTIONS,
                "equipment_options": EQUIPMENT_OPTIONS,
                "focus_options": FOCUS_OPTIONS,
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/powerup/auth/login")
    async def pu_login(request: Request):
        try:
            body = await request.json()
        except Exception:
            body = {}
        pin = str(body.get("pin") or "").strip()
        if not pin:
            raise HTTPException(status_code=400, detail="Vui lòng nhập mã PIN Huấn luyện viên.")
        coach = verify_pin_and_get_coach(pin)
        if not coach:
            raise HTTPException(status_code=401, detail="Mã PIN HLV không đúng hoặc tài khoản đang bị khóa.")

        token = _sign_session_token(coach["coach_id"])
        quota = get_coach_quota_status(coach["coach_id"], coach["daily_quota"])
        locked = get_recent_locked_exercises(coach["coach_id"])
        history = list_coach_sessions(coach["coach_id"], limit=15)

        resp = JSONResponse(
            {
                "ok": True,
                "authenticated": True,
                "session_token": token,
                "coach": coach,
                "quota": quota,
                "locked_exercises": locked,
                "history": history,
                "mode_options": MODE_OPTIONS,
                "equipment_options": EQUIPMENT_OPTIONS,
                "focus_options": FOCUS_OPTIONS,
            },
            headers={"Cache-Control": "no-store"},
        )
        resp.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            max_age=SESSION_TTL_SEC,
            httponly=True,
            samesite="lax",
            secure=_is_https_request(request),
            path="/",
        )
        return resp

    @app.post("/api/powerup/auth/logout")
    async def pu_logout():
        resp = JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})
        resp.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
        return resp

    @app.put("/api/powerup/profile")
    async def pu_update_profile(request: Request):
        coach = _require_coach(request)
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Dữ liệu không hợp lệ.")
        updated = update_coach_profile(
            coach["coach_id"],
            name=body.get("name"),
            equipment=body.get("equipment"),
        )
        return {"ok": True, "coach": updated}

    @app.post("/api/powerup/history/clear-lock")
    async def pu_clear_anti_repeat(request: Request):
        coach = _require_coach(request)
        removed = clear_coach_anti_repeat(coach["coach_id"])
        return {"ok": True, "removed": removed, "locked_exercises": []}

    @app.get("/api/powerup/admin/coaches")
    async def pu_admin_list(request: Request):
        _require_master(request)
        return {"ok": True, "coaches": list_all_coaches()}

    @app.post("/api/powerup/admin/coaches")
    async def pu_admin_upsert(request: Request):
        _require_master(request)
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Dữ liệu JSON không hợp lệ.")
        try:
            saved = upsert_coach_admin(
                coach_id=str(body.get("coach_id") or ""),
                name=str(body.get("name") or ""),
                branch=str(body.get("branch") or "StyleFit"),
                pin=body.get("pin"),
                daily_quota=int(body.get("daily_quota") or 25),
                active=bool(body.get("active", True)),
            )
            return {"ok": True, "coach": saved, "coaches": list_all_coaches()}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/powerup/generate")
    async def pu_generate_start(request: Request):
        coach = _require_coach(request)
        try:
            body = await request.json()
        except Exception:
            body = {}

        training_mode = "intensive" if str(body.get("training_mode") or "").strip().lower() == "intensive" else "music"
        work_sec = max(20, min(60, int(body.get("work_sec") or 45)))
        rest_sec = max(10, min(30, int(body.get("rest_sec") or 15)))
        rounds = max(1, min(4, int(body.get("rounds") or 3)))
        intensive_config = {"work_sec": work_sec, "rest_sec": rest_sec, "rounds": rounds}

        focus = str(body.get("focus") or "upper").strip()
        if focus not in {f["id"] for f in FOCUS_OPTIONS}:
            focus = "upper"
        num_exercises = max(1, min(6, int(body.get("num_exercises") or 4)))
        equipment = body.get("equipment")
        if not isinstance(equipment, list) or not equipment:
            equipment = coach["equipment"]
        else:
            valid_eq = {e["id"] for e in EQUIPMENT_OPTIONS}
            equipment = [e for e in equipment if e in valid_eq] or ["bodyweight"]
        # Lưu thói quen dụng cụ mới cho HLV luôn
        update_coach_profile(coach["coach_id"], equipment=equipment)

        user_prompt = str(body.get("prompt") or "").strip()[:500]
        exclude_ids = [str(x) for x in (body.get("exclude_ids") or [])][:16]
        avoid_joints = [str(x) for x in (body.get("avoid_joints") or [])][:6]
        deep_mode = bool(body.get("deep_mode", False))
        force_fresh = bool(body.get("force_fresh", False))
        custom_music = body.get("custom_music") if isinstance(body.get("custom_music"), dict) else None

        _cleanup_old_jobs()
        job_id = f"pujob_{uuid.uuid4().hex[:12]}"
        POWERUP_JOBS[job_id] = {
            "status": "running",
            "progress": 10,
            "stepText": "Đang lọc kho bài tập chuẩn form & lịch sử chống lặp 72h...",
            "created": time.time(),
            "coach_id": coach["coach_id"],
        }

        async def _worker():
            job = POWERUP_JOBS[job_id]
            try:
                async with POWERUP_GATE:
                    candidates, relaxed = await asyncio.to_thread(
                        select_smart_candidates,
                        coach["coach_id"],
                        focus,
                        equipment,
                        exclude_ids,
                        avoid_joints,
                        12,
                    )
                    job["progress"] = 30
                    mode_lbl = "Kháng Lực Chuyên Sâu" if training_mode == "intensive" else "Kháng Lực Với Nhạc"
                    job["stepText"] = f"Đang gọi DuyK AI biên đạo {mode_lbl}..."

                    cand_brief = [
                        {
                            "id": c["id"],
                            "name_vi": c["name_vi"],
                            "plane": c["plane"],
                            "role": c["push_pull_role"],
                            "tier": c["tier_type"],
                            "kg_default": c["recommended_dumbbell_kg"],
                        }
                        for c in candidates
                    ]

                    eq_labels = [e["label"] for e in EQUIPMENT_OPTIONS if e["id"] in set(equipment)]
                    music_note = ""
                    if training_mode == "intensive":
                        music_note = f"- Trường phái: Kháng Lực Chuyên Sâu ({work_sec}s tập / {rest_sec}s nghỉ × {rounds} vòng).\n"
                    elif custom_music and custom_music.get("bpm"):
                        music_note = f"- Nhạc do HLV chỉ định: {custom_music.get('title', 'Custom')} ({custom_music['bpm']} BPM).\n"

                    prompt_msg = (
                        f"YÊU CẦU BIÊN ĐẠO ({mode_lbl}):\n"
                        f"- Chủ đề buổi tập: {focus}\n"
                        f"- Số lượng bài cần chọn: ĐÚNG {num_exercises} bài (không trùng nhau)\n"
                        f"- Dụng cụ HLV đang có: {', '.join(eq_labels)}\n"
                        f"- Khớp cần tránh quá tải hôm nay: {', '.join(avoid_joints) if avoid_joints else 'Không có'}\n"
                        f"{music_note}"
                        f"- Yêu cầu cụ thể của HLV: {user_prompt or 'Tối ưu cảm nhận cơ, an toàn khớp & phù hợp trình độ lớp'}\n\n"
                        f"CANDIDATES HỢP LỆ (CHỈ CHỌN ID TRONG DANH SÁCH NÀY):\n"
                        f"{json.dumps(cand_brief, ensure_ascii=False)}"
                    )

                    cache_basis = json.dumps(
                        {
                            "v": 4,
                            "mode": training_mode,
                            "w": work_sec if training_mode == "intensive" else 0,
                            "r": rest_sec if training_mode == "intensive" else 0,
                            "rnd": rounds if training_mode == "intensive" else 0,
                            "focus": focus,
                            "n": num_exercises,
                            "eq": sorted(equipment),
                            "p": user_prompt.lower(),
                            "avoid": sorted(avoid_joints),
                            "top": [c["id"] for c in candidates[:8]],
                            "deep": deep_mode,
                        },
                        sort_keys=True,
                        ensure_ascii=False,
                    )
                    cache_key = hashlib.sha256(cache_basis.encode("utf-8")).hexdigest()

                    cached = None if force_fresh else get_llm_cache(cache_key)
                    ai_raw = None
                    used_model = "DuyK AI (Chế độ chuẩn)"

                    if cached:
                        ai_raw = cached["data"]
                        used_model = "DuyK AI (Cache 0đ)"
                    else:
                        allowed_quota, q_info = consume_coach_quota(coach["coach_id"], coach["daily_quota"])
                        if not allowed_quota:
                            raise HTTPException(
                                status_code=429,
                                detail=f"Bạn đã dùng hết hạn mức {q_info['daily_quota']} lượt AI hôm nay.",
                            )
                        sys_prompt = SYSTEM_PROMPT_INTENSIVE if training_mode == "intensive" else SYSTEM_PROMPT_CHOREO
                        res = await asyncio.to_thread(_call_deploy_llm_sync, prompt_msg, deep_mode, sys_prompt)
                        if res.get("ok"):
                            ai_raw = res["data"]
                            used_model = "DuyK AI Pro" if deep_mode else "DuyK AI"
                            set_llm_cache(cache_key, ai_raw, used_model)

                    job["progress"] = 70
                    job["stepText"] = (
                        "Đang biên dịch hiệp đếm ngược 3 màu & đồng bộ Video động tác..."
                        if training_mode == "intensive"
                        else "Đang biên dịch lưới 32 phách & đồng bộ Video động tác chuẩn form..."
                    )

                    compiled = await asyncio.to_thread(
                        _compile_workout_plan,
                        coach,
                        focus,
                        num_exercises,
                        equipment,
                        candidates,
                        ai_raw,
                        used_model,
                        custom_music,
                        relaxed,
                        training_mode,
                        intensive_config,
                    )
                    saved = await asyncio.to_thread(
                        save_workout_session,
                        coach["coach_id"],
                        compiled["title"],
                        focus,
                        equipment,
                        user_prompt,
                        used_model,
                        compiled,
                    )
                    job["status"] = "done"
                    job["progress"] = 100
                    job["stepText"] = "Hoàn tất!"
                    job["result"] = {
                        "ok": True,
                        "plan": saved,
                        "quota": get_coach_quota_status(coach["coach_id"], coach["daily_quota"]),
                    }
            except HTTPException as he:
                job["status"] = "error"
                job["detail"] = he.detail
            except Exception as exc:
                job["status"] = "error"
                job["detail"] = f"Lỗi xử lý giáo án: {str(exc)[:180]}"

        job_task = asyncio.create_task(_worker())
        POWERUP_JOBS[job_id]["task"] = job_task
        return {"ok": True, "jobId": job_id, "status": "running", "progress": 10}

    @app.get("/api/powerup/jobs/{job_id}")
    async def pu_job_status(request: Request, job_id: str):
        coach = _require_coach(request)
        job = POWERUP_JOBS.get(job_id)
        if not job or job.get("coach_id") != coach["coach_id"]:
            raise HTTPException(status_code=404, detail="Tác vụ đã hết hạn hoặc không thuộc tài khoản của bạn.")
        return {k: v for k, v in job.items() if k != "task"}

    @app.post("/api/powerup/swap")
    async def pu_swap_exercise(request: Request):
        coach = _require_coach(request)
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Dữ liệu JSON không hợp lệ.")
        session_id = str(body.get("session_id") or "").strip()
        slot_index = int(body.get("slot_index", -1))
        swap_reason = str(body.get("reason") or "Đổi bài khác cùng nhóm cơ để mới mẻ hơn").strip()[:240]

        plan = get_session_for_coach(session_id, coach["coach_id"])
        if not plan:
            raise HTTPException(status_code=404, detail="Không tìm thấy giáo án này.")
        exercises = plan.get("exercises") or []
        if not (0 <= slot_index < len(exercises)):
            raise HTTPException(status_code=400, detail="Vị trí bài tập cần đổi không hợp lệ.")

        current_ids = [e["id"] for e in exercises]
        target_ex = exercises[slot_index]
        other_families = [
            e.get("movement_family")
            or CATALOG_BY_ID.get(e["id"], {}).get("movement_family")
            or e["id"]
            for idx, e in enumerate(exercises)
            if idx != slot_index
        ]
        equipment = plan.get("equipment_used") or coach["equipment"]
        focus = plan.get("focus") or "upper"

        candidates, _ = await asyncio.to_thread(
            select_smart_candidates,
            coach["coach_id"],
            focus,
            equipment,
            current_ids,
            [],
            10,
            other_families,
        )
        if not candidates:
            raise HTTPException(status_code=409, detail="Hiện không còn bài tập mới nào khác ngoài các bài đang hiển thị.")

        cand_brief = [
            {
                "id": c["id"],
                "name_vi": c["name_vi"],
                "plane": c["plane"],
                "role": c["push_pull_role"],
                "kg_default": c["recommended_dumbbell_kg"],
            }
            for c in candidates[:8]
        ]
        prompt_msg = (
            f"ĐỔI LẺ ĐÚNG 1 BÀI THAY THẾ:\n"
            f"- Bài cũ cần thay: {target_ex['name_vi']} (nhóm {target_ex['push_pull_role']})\n"
            f"- Lý do đổi: {swap_reason}\n"
            f"- Dụng cụ có sẵn: {', '.join(equipment)}\n"
            f"CHỈ CHỌN ĐÚNG 1 ID trong CANDIDATES sau và trả về JSON có items độ dài = 1:\n"
            f"{json.dumps(cand_brief, ensure_ascii=False)}"
        )

        allowed_quota, _ = consume_coach_quota(coach["coach_id"], coach["daily_quota"])
        t_mode = plan.get("training_mode") or "music"
        int_cfg = plan.get("intensive_config") or {}
        work_sec = int(int_cfg.get("work_sec") or 45)
        rest_sec = int(int_cfg.get("rest_sec") or 15)
        rounds = int(int_cfg.get("rounds") or 3)
        sys_prompt = SYSTEM_PROMPT_INTENSIVE if t_mode == "intensive" else SYSTEM_PROMPT_CHOREO

        ai_item: Dict[str, Any] = {}
        new_base = candidates[0]
        other_fam_set = set(other_families)
        if allowed_quota:
            res = await asyncio.to_thread(_call_deploy_llm_sync, prompt_msg, False, sys_prompt)
            if res.get("ok"):
                items = (res["data"].get("items") or [])
                if items:
                    cand_id = str(items[0].get("exercise_id") or "").strip()
                    if cand_id in CATALOG_BY_ID and cand_id not in current_ids and not is_exercise_blacklisted(cand_id):
                        cand_obj = CATALOG_BY_ID[cand_id]
                        if (cand_obj.get("movement_family") or cand_id) not in other_fam_set:
                            new_base = cand_obj
                            ai_item = items[0]

        media = await asyncio.to_thread(ensure_exercise_media, new_base, True)
        safe_kg, load_label, load_reason = resolve_smart_weight(new_base, equipment)
        if ai_item.get("weight_reason"):
            load_reason = str(ai_item["weight_reason"])[:140]

        cur_track_names = [e.get("song_title") for e in exercises]
        tracks = select_music_tracks(coach["coach_id"], new_base["bpm_range"][0], new_base["bpm_range"][1], 2, cur_track_names)
        tr = tracks[0] if tracks else {}
        bpm = float(tr.get("bpm") or target_ex.get("bpm") or 125.0)
        dur_sec = float(tr.get("duration_sec") or 185.0)
        cue = (ai_item.get("cue_downbeat") or new_base["default_cue"]).strip()[:36]
        metaphor = (ai_item.get("metaphor_vi") or new_base["default_metaphor"]).strip()[:220]
        stop_warn = (ai_item.get("stop_warning") or new_base["default_stop"]).strip()[:220]
        feel_target = (ai_item.get("feel_target_vi") or get_feel_target_vi(new_base)).strip()[:220]
        easy_option = (ai_item.get("easy_option_vi") or get_easy_option_vi(new_base)).strip()[:220]
        combo_flow = _parse_combo_steps(ai_item, new_base, cue, t_mode, work_sec, rest_sec, rounds)
        timeline = (
            _build_intensive_timeline(new_base, work_sec, rest_sec, rounds, cue)
            if t_mode == "intensive"
            else _build_32beat_timeline(new_base, bpm, dur_sec, safe_kg, cue)
        )

        new_slot = {
            "slot": slot_index + 1,
            "id": new_base["id"],
            "name_vi": new_base["name_vi"],
            "plane": new_base["plane"],
            "movement_family": new_base.get("movement_family", new_base["id"]),
            "push_pull_role": new_base["push_pull_role"],
            "tier_type": new_base["tier_type"],
            "equipment_tags": new_base["equipment_tags"],
            "weight_kg": safe_kg,
            "load_label": load_label,
            "load_reason": load_reason,
            "joint_risk_tags": new_base["joint_risk_tags"],
            "song_title": f"{tr.get('name', 'Opalite')} — {tr.get('artists', 'Taylor Swift')}" if tr else target_ex["song_title"],
            "bpm": bpm,
            "duration_sec": dur_sec,
            "duration_str": tr.get("duration_str", target_ex["duration_str"]),
            "playlist": tr.get("playlist", target_ex["playlist"]),
            "spotify_url": tr.get("spotify_url") or find_playlist_url(tr.get("playlist", "")),
            "tempo_session_id": "",
            "cue": cue,
            "metaphor": metaphor,
            "stop": stop_warn,
            "feel_target": feel_target,
            "easy_option": easy_option,
            "setup": new_base["setup_vi"],
            "video_url": media.get("video_url", ""),
            "img_start": media["img_start"],
            "img_peak": media["img_peak"],
            "img_end": media["img_end"],
            "hana_youtube": media.get("hana_youtube"),
            "media_source": media["media_source"],
            "combo_flow": combo_flow,
            "timeline": timeline,
        }

        exercises[slot_index] = new_slot
        plan["exercises"] = exercises
        update_workout_session_plan(session_id, coach["coach_id"], plan)
        return {
            "ok": True,
            "plan": plan,
            "swapped_slot": slot_index,
            "quota": get_coach_quota_status(coach["coach_id"], coach["daily_quota"]),
        }

    @app.post("/api/powerup/sessions/{session_id}/weight")
    async def pu_override_slot_weight(request: Request, session_id: str):
        coach = _require_coach(request)
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Dữ liệu không hợp lệ.")
        slot_index = int(body.get("slot_index", -1))
        weight_kg = int(body.get("weight_kg", 1))
        if weight_kg not in (0, 1, 2, 3):
            raise HTTPException(status_code=400, detail="Mức tạ hỗ trợ: Tay không, 1kg, 2kg hoặc 3kg.")

        plan = get_session_for_coach(session_id, coach["coach_id"])
        if not plan:
            raise HTTPException(status_code=404, detail="Không tìm thấy giáo án.")
        exercises = plan.get("exercises") or []
        if not (0 <= slot_index < len(exercises)):
            raise HTTPException(status_code=400, detail="Vị trí bài tập không hợp lệ.")

        ex_slot = exercises[slot_index]
        ex_slot["weight_kg"] = weight_kg
        ex_slot["load_label"] = f"Tạ đơn {weight_kg}kg" if weight_kg > 0 else "Thảm / Tay không"
        if weight_kg == 3 and ex_slot.get("plane") in ("isolation_shoulder",) :
            ex_slot["load_reason"] = "HLV tự chọn 3kg — hãy giảm biên độ và giữ chậm để tránh quá tải khớp vai."
        elif weight_kg > 0:
            ex_slot["load_reason"] = f"HLV chủ động điều chỉnh sang cặp tạ đơn {weight_kg}kg."
        else:
            ex_slot["load_reason"] = "HLV chọn tập không tạ để làm chuẩn kỹ thuật."
        update_workout_session_plan(session_id, coach["coach_id"], plan)
        return {"ok": True, "plan": plan}

    @app.post("/api/powerup/sessions/{session_id}/commit")
    async def pu_commit_session(request: Request, session_id: str):
        coach = _require_coach(request)
        try:
            res = commit_workout_session(coach["coach_id"], session_id)
            res["locked_exercises"] = get_recent_locked_exercises(coach["coach_id"])
            return res
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/api/powerup/feedback")
    async def pu_feedback(request: Request):
        coach = _require_coach(request)
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Dữ liệu không hợp lệ.")
        ex_id = str(body.get("exercise_id") or "").strip()
        kind = str(body.get("kind") or "").strip()
        note = str(body.get("note") or "").strip()
        if not ex_id:
            raise HTTPException(status_code=400, detail="Thiếu mã bài tập.")
        try:
            return record_exercise_feedback(coach["coach_id"], ex_id, kind, note)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/powerup/history")
    async def pu_history(request: Request):
        coach = _require_coach(request)
        return {
            "ok": True,
            "history": list_coach_sessions(coach["coach_id"], limit=25),
            "locked_exercises": get_recent_locked_exercises(coach["coach_id"]),
        }

    def _hydrate_plan_media(plan: Dict[str, Any]) -> Dict[str, Any]:
        um = str(plan.get("used_model") or "")
        if any(k in um.lower() for k in ("deepseek", "glm", "zai", "stylefit ai")) or um == "deterministic_fallback":
            plan["used_model"] = "DuyK AI (Cache 0đ)" if "cache" in um.lower() else ("DuyK AI Pro" if "pro" in um.lower() else "DuyK AI")
        if not plan.get("training_mode"):
            plan["training_mode"] = "music"
        if not plan.get("mode_label"):
            plan["mode_label"] = "Kháng Lực Chuyên Sâu" if plan["training_mode"] == "intensive" else "Kháng Lực Với Nhạc"
        for ex in (plan.get("exercises") or []):
            base = CATALOG_BY_ID.get(ex.get("id", ""))
            if not base:
                continue
            if not ex.get("movement_family"):
                ex["movement_family"] = base.get("movement_family", base["id"])
            if not ex.get("feel_target"):
                ex["feel_target"] = get_feel_target_vi(base)
            if not ex.get("easy_option"):
                ex["easy_option"] = get_easy_option_vi(base)
            ex["hana_youtube"] = get_hana_youtube_ref(base["id"])
            media = ensure_exercise_media(base, allow_network=False)
            if media.get("media_source") == "hana_real_video_mp4" or not ex.get("video_url") or str(ex.get("img_start", "")).endswith(".svg"):
                if media.get("video_url"):
                    ex["video_url"] = media["video_url"]
                if media.get("img_start") and not str(media["img_start"]).endswith(".svg"):
                    ex["img_start"] = media["img_start"]
                if media.get("img_peak") and not str(media["img_peak"]).endswith(".svg"):
                    ex["img_peak"] = media["img_peak"]
                if media.get("img_end") and not str(media["img_end"]).endswith(".svg"):
                    ex["img_end"] = media["img_end"]
            if media.get("media_source"):
                ex["media_source"] = media["media_source"]
        return plan

    @app.get("/api/powerup/sessions/{session_id}")
    async def pu_get_session(request: Request, session_id: str):
        coach = _require_coach(request)
        plan = get_session_for_coach(session_id, coach["coach_id"])
        if not plan:
            raise HTTPException(status_code=404, detail="Không tìm thấy giáo án hoặc bạn không có quyền xem.")
        return {"ok": True, "plan": _hydrate_plan_media(plan)}

    @app.get("/api/powerup/share/{share_code}")
    async def pu_public_share(share_code: str):
        """Link chỉ-đọc cho Hội viên mở xem & tập Live Player (0đ API, không cần PIN HLV)."""
        shared = get_session_by_share_code(share_code)
        if not shared:
            raise HTTPException(status_code=404, detail="Link giáo án không tồn tại hoặc đã bị gỡ.")
        return JSONResponse({"ok": True, "plan": _hydrate_plan_media(shared)}, headers={"Cache-Control": "no-store"})
