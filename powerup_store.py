"""
Power Up SQLite Persistence Store (WAL mode, multi-coach isolated).

Quản lý:
- Tài khoản HLV đa người dùng (PIN hash, HMAC secret bền vững, quota/ngày riêng)
- Hồ sơ dụng cụ cá nhân của từng HLV
- Lịch sử chống lặp 72 giờ độc lập cho từng HLV
- Trọng số thông minh & chặn 30 ngày từ feedback 1 chạm (great / too_light / joint_pain)
- Bộ nhớ cache phản hồi LLM (giảm chi phí API & tăng tốc)
- Link chia sẻ Read-Only cho Hội viên (không lộ thông tin nội bộ HLV)
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import random
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from powerup_catalog import (
    CATALOG_BY_ID,
    EQUIPMENT_OPTIONS,
    EXERCISES_CATALOG,
    find_playlist_url,
    is_exercise_blacklisted,
    load_hana_clips_manifest,
    load_spotify_tracks,
)

STYLEFIT_WEB_DIR = Path(__file__).resolve().parent
DB_PATH = STYLEFIT_WEB_DIR.parent / "choreography_engine" / "data" / "powerup.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

DEFAULT_EQUIPMENT_IDS: List[str] = [eq["id"] for eq in EQUIPMENT_OPTIONS if eq.get("default")]
ANTI_REPEAT_SECONDS = 72 * 3600
TRACK_ANTI_REPEAT_SECONDS = 48 * 3600
BLOCK_JOINT_SECONDS = 30 * 86400
LLM_CACHE_TTL_SECONDS = 7 * 86400

_DB_LOCK = threading.RLock()
_CONN: Optional[sqlite3.Connection] = None


def _get_conn() -> sqlite3.Connection:
    global _CONN
    with _DB_LOCK:
        if _CONN is None:
            conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            _init_schema(conn)
            _CONN = conn
        return _CONN


def _hash_pin(pin: str) -> str:
    # Băm nhất quán kèm salt cố định cục bộ để hỗ trợ tìm nhanh nhưng không lưu plaintext
    cleaned = str(pin or "").strip()
    return hashlib.sha256(f"stylefit_pu_pin_v1|{cleaned}".encode("utf-8")).hexdigest()


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta (
            k TEXT PRIMARY KEY,
            v TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS coaches (
            coach_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            branch TEXT NOT NULL DEFAULT 'StyleFit',
            role TEXT NOT NULL DEFAULT 'coach',
            pin_hash TEXT NOT NULL,
            equipment_json TEXT NOT NULL,
            daily_quota INTEGER NOT NULL DEFAULT 25,
            active INTEGER NOT NULL DEFAULT 1,
            created_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS workout_sessions (
            session_id TEXT PRIMARY KEY,
            share_code TEXT UNIQUE NOT NULL,
            coach_id TEXT NOT NULL,
            title TEXT NOT NULL,
            focus TEXT NOT NULL,
            num_exercises INTEGER NOT NULL,
            equipment_json TEXT NOT NULL,
            prompt_text TEXT NOT NULL DEFAULT '',
            used_model TEXT NOT NULL DEFAULT '',
            plan_json TEXT NOT NULL,
            committed INTEGER NOT NULL DEFAULT 0,
            created_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS exercise_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            coach_id TEXT NOT NULL,
            exercise_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            performed_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_ex_hist ON exercise_history(coach_id, exercise_id, performed_at);

        CREATE TABLE IF NOT EXISTS track_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            coach_id TEXT NOT NULL,
            track_name TEXT NOT NULL,
            performed_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_tr_hist ON track_history(coach_id, performed_at);

        CREATE TABLE IF NOT EXISTS exercise_feedback (
            coach_id TEXT NOT NULL,
            exercise_id TEXT NOT NULL,
            score REAL NOT NULL DEFAULT 1.0,
            last_feedback TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            blocked_until REAL NOT NULL DEFAULT 0,
            preferred_kg INTEGER NOT NULL DEFAULT 0,
            updated_at REAL NOT NULL,
            PRIMARY KEY (coach_id, exercise_id)
        );

        CREATE TABLE IF NOT EXISTS api_usage_daily (
            day TEXT NOT NULL,
            coach_id TEXT NOT NULL,
            calls INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (day, coach_id)
        );

        CREATE TABLE IF NOT EXISTS llm_cache (
            cache_key TEXT PRIMARY KEY,
            response_json TEXT NOT NULL,
            model_used TEXT NOT NULL,
            created_at REAL NOT NULL
        );
        """
    )

    # Khởi tạo HMAC secret bền vững để cookie 30 ngày sống qua server restart
    row = conn.execute("SELECT v FROM meta WHERE k = 'hmac_secret'").fetchone()
    if not row:
        secret = secrets.token_hex(32)
        conn.execute("INSERT INTO meta (k, v) VALUES ('hmac_secret', ?)", (secret,))

    # Seed Master Admin (duyk, PIN 1996) & 1 HLV chi nhánh mẫu (hlv_stylefit, PIN 2045)
    now = time.time()
    eq_default = json.dumps(DEFAULT_EQUIPMENT_IDS, ensure_ascii=False)
    duyk_row = conn.execute("SELECT coach_id, equipment_json FROM coaches WHERE coach_id = 'duyk'").fetchone()
    if not duyk_row:
        conn.execute(
            """
            INSERT INTO coaches (coach_id, name, branch, role, pin_hash, equipment_json, daily_quota, active, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("duyk", "HLV DuyK StepHi", "Trụ sở Hải Phòng", "master", _hash_pin("1996"), eq_default, 100, 1, now),
        )
    else:
        # Bảo đảm hồ sơ của anh DuyK luôn có tạ 1kg, 2kg, 3kg và bục StepHi
        try:
            cur_eq = json.loads(duyk_row["equipment_json"])
        except Exception:
            cur_eq = []
        changed = False
        for kg in ("dumbbell_1kg", "dumbbell_2kg", "dumbbell_3kg", "step_bench"):
            if kg not in cur_eq:
                cur_eq.append(kg)
                changed = True
        if changed:
            conn.execute(
                "UPDATE coaches SET equipment_json = ? WHERE coach_id = 'duyk'",
                (json.dumps(cur_eq, ensure_ascii=False),),
            )

    hlv_row = conn.execute("SELECT coach_id FROM coaches WHERE coach_id = 'hlv_stylefit'").fetchone()
    if not hlv_row:
        conn.execute(
            """
            INSERT INTO coaches (coach_id, name, branch, role, pin_hash, equipment_json, daily_quota, active, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("hlv_stylefit", "HLV Chi nhánh StyleFit", "Hệ thống StyleFit", "coach", _hash_pin("2045"), eq_default, 25, 1, now),
        )
    conn.commit()


def get_hmac_secret() -> bytes:
    with _DB_LOCK:
        conn = _get_conn()
        row = conn.execute("SELECT v FROM meta WHERE k = 'hmac_secret'").fetchone()
        return row["v"].encode("utf-8")


def _row_to_coach(row: sqlite3.Row) -> Dict[str, Any]:
    try:
        eq = json.loads(row["equipment_json"])
    except Exception:
        eq = list(DEFAULT_EQUIPMENT_IDS)
    return {
        "coach_id": row["coach_id"],
        "name": row["name"],
        "branch": row["branch"],
        "role": row["role"],
        "equipment": eq,
        "daily_quota": int(row["daily_quota"]),
        "active": bool(row["active"]),
        "created_at": float(row["created_at"]),
    }


def verify_pin_and_get_coach(pin: str) -> Optional[Dict[str, Any]]:
    target = _hash_pin(pin)
    with _DB_LOCK:
        conn = _get_conn()
        rows = conn.execute("SELECT * FROM coaches WHERE active = 1").fetchall()
        for r in rows:
            if hmac.compare_digest(r["pin_hash"], target):
                return _row_to_coach(r)
    return None


def get_coach(coach_id: str) -> Optional[Dict[str, Any]]:
    with _DB_LOCK:
        conn = _get_conn()
        row = conn.execute("SELECT * FROM coaches WHERE coach_id = ? AND active = 1", (coach_id,)).fetchone()
        return _row_to_coach(row) if row else None


def update_coach_profile(coach_id: str, name: Optional[str] = None, equipment: Optional[List[str]] = None) -> Dict[str, Any]:
    valid_eq_ids = {eq["id"] for eq in EQUIPMENT_OPTIONS}
    with _DB_LOCK:
        conn = _get_conn()
        row = conn.execute("SELECT * FROM coaches WHERE coach_id = ?", (coach_id,)).fetchone()
        if not row:
            raise ValueError("Không tìm thấy tài khoản HLV.")
        new_name = (name.strip()[:60] if name and name.strip() else row["name"])
        if equipment is not None:
            cleaned_eq = [e for e in equipment if e in valid_eq_ids]
            if not cleaned_eq:
                cleaned_eq = ["bodyweight"]
            eq_json = json.dumps(cleaned_eq, ensure_ascii=False)
        else:
            eq_json = row["equipment_json"]
        conn.execute(
            "UPDATE coaches SET name = ?, equipment_json = ? WHERE coach_id = ?",
            (new_name, eq_json, coach_id),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM coaches WHERE coach_id = ?", (coach_id,)).fetchone()
        return _row_to_coach(updated)


def list_all_coaches() -> List[Dict[str, Any]]:
    with _DB_LOCK:
        conn = _get_conn()
        rows = conn.execute("SELECT * FROM coaches ORDER BY role DESC, created_at ASC").fetchall()
        today = _today_str()
        out = []
        for r in rows:
            c = _row_to_coach(r)
            used_row = conn.execute(
                "SELECT calls FROM api_usage_daily WHERE day = ? AND coach_id = ?",
                (today, c["coach_id"]),
            ).fetchone()
            c["calls_today"] = int(used_row["calls"]) if used_row else 0
            out.append(c)
        return out


def upsert_coach_admin(
    coach_id: str,
    name: str,
    branch: str,
    pin: Optional[str] = None,
    daily_quota: int = 25,
    active: bool = True,
) -> Dict[str, Any]:
    clean_id = re.sub(r"[^a-z0-9_-]", "", (coach_id or "").lower().strip())[:32]
    if not clean_id:
        raise ValueError("Mã HLV chỉ gồm chữ thường, số, gạch dưới hoặc gạch ngang.")
    clean_name = (name or "").strip()[:60]
    if not clean_name:
        raise ValueError("Tên HLV không được để trống.")
    clean_branch = (branch or "StyleFit").strip()[:60]
    quota = max(1, min(500, int(daily_quota)))

    with _DB_LOCK:
        conn = _get_conn()
        existing = conn.execute("SELECT * FROM coaches WHERE coach_id = ?", (clean_id,)).fetchone()

        new_pin_hash: Optional[str] = None
        if pin and str(pin).strip():
            p_str = str(pin).strip()
            if len(p_str) < 4 or len(p_str) > 12:
                raise ValueError("Mã PIN phải từ 4 đến 12 ký tự.")
            new_pin_hash = _hash_pin(p_str)
            # Đảm bảo không trùng PIN với HLV khác đang bật
            others = conn.execute(
                "SELECT coach_id, name, pin_hash FROM coaches WHERE coach_id != ?",
                (clean_id,),
            ).fetchall()
            for o in others:
                if hmac.compare_digest(o["pin_hash"], new_pin_hash):
                    raise ValueError(f"Mã PIN này đang trùng với tài khoản {o['name']} ({o['coach_id']}).")

        if existing:
            role = existing["role"]
            # Không cho tắt tài khoản master duy nhất
            active_val = 1 if role == "master" else (1 if active else 0)
            pin_hash_final = new_pin_hash if new_pin_hash else existing["pin_hash"]
            conn.execute(
                """
                UPDATE coaches SET name = ?, branch = ?, pin_hash = ?, daily_quota = ?, active = ?
                WHERE coach_id = ?
                """,
                (clean_name, clean_branch, pin_hash_final, quota, active_val, clean_id),
            )
        else:
            if not new_pin_hash:
                raise ValueError("Tài khoản HLV mới bắt buộc phải đặt mã PIN (4-12 ký tự).")
            eq_default = json.dumps(DEFAULT_EQUIPMENT_IDS, ensure_ascii=False)
            conn.execute(
                """
                INSERT INTO coaches (coach_id, name, branch, role, pin_hash, equipment_json, daily_quota, active, created_at)
                VALUES (?, ?, ?, 'coach', ?, ?, ?, ?, ?)
                """,
                (clean_id, clean_name, clean_branch, new_pin_hash, eq_default, quota, 1 if active else 0, time.time()),
            )
        conn.commit()
        row = conn.execute("SELECT * FROM coaches WHERE coach_id = ?", (clean_id,)).fetchone()
        return _row_to_coach(row)


def _today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def get_coach_quota_status(coach_id: str, daily_quota: int) -> Dict[str, int]:
    today = _today_str()
    with _DB_LOCK:
        conn = _get_conn()
        row = conn.execute(
            "SELECT calls FROM api_usage_daily WHERE day = ? AND coach_id = ?",
            (today, coach_id),
        ).fetchone()
        used = int(row["calls"]) if row else 0
        total_row = conn.execute(
            "SELECT SUM(calls) AS total FROM api_usage_daily WHERE day = ?",
            (today,),
        ).fetchone()
        global_used = int(total_row["total"] or 0) if total_row else 0
        return {
            "used_today": used,
            "daily_quota": daily_quota,
            "remaining_today": max(0, daily_quota - used),
            "global_used_today": global_used,
            "global_cap": 300,
        }


def consume_coach_quota(coach_id: str, daily_quota: int) -> Tuple[bool, Dict[str, int]]:
    today = _today_str()
    with _DB_LOCK:
        conn = _get_conn()
        status = get_coach_quota_status(coach_id, daily_quota)
        if status["used_today"] >= daily_quota or status["global_used_today"] >= status["global_cap"]:
            return False, status
        conn.execute(
            """
            INSERT INTO api_usage_daily (day, coach_id, calls) VALUES (?, ?, 1)
            ON CONFLICT(day, coach_id) DO UPDATE SET calls = calls + 1
            """,
            (today, coach_id),
        )
        conn.commit()
        return True, get_coach_quota_status(coach_id, daily_quota)


def get_llm_cache(cache_key: str) -> Optional[Dict[str, Any]]:
    cutoff = time.time() - LLM_CACHE_TTL_SECONDS
    with _DB_LOCK:
        conn = _get_conn()
        row = conn.execute(
            "SELECT response_json, model_used, created_at FROM llm_cache WHERE cache_key = ? AND created_at > ?",
            (cache_key, cutoff),
        ).fetchone()
        if row:
            try:
                return {"data": json.loads(row["response_json"]), "model": row["model_used"]}
            except Exception:
                return None
    return None


def set_llm_cache(cache_key: str, data: Dict[str, Any], model_used: str) -> None:
    with _DB_LOCK:
        conn = _get_conn()
        conn.execute(
            """
            INSERT INTO llm_cache (cache_key, response_json, model_used, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
              response_json = excluded.response_json,
              model_used = excluded.model_used,
              created_at = excluded.created_at
            """,
            (cache_key, json.dumps(data, ensure_ascii=False), model_used, time.time()),
        )
        conn.commit()


def get_recent_locked_exercises(coach_id: str) -> List[Dict[str, Any]]:
    cutoff = time.time() - ANTI_REPEAT_SECONDS
    with _DB_LOCK:
        conn = _get_conn()
        rows = conn.execute(
            """
            SELECT exercise_id, MAX(performed_at) AS last_at
            FROM exercise_history
            WHERE coach_id = ? AND performed_at > ?
            GROUP BY exercise_id
            ORDER BY last_at DESC
            """,
            (coach_id, cutoff),
        ).fetchall()
        res = []
        for r in rows:
            ex = CATALOG_BY_ID.get(r["exercise_id"])
            res.append({
                "exercise_id": r["exercise_id"],
                "name_vi": ex["name_vi"] if ex else r["exercise_id"],
                "last_at": float(r["last_at"]),
            })
        return res


def clear_coach_anti_repeat(coach_id: str) -> int:
    with _DB_LOCK:
        conn = _get_conn()
        cur = conn.execute("DELETE FROM exercise_history WHERE coach_id = ?", (coach_id,))
        conn.execute("DELETE FROM track_history WHERE coach_id = ?", (coach_id,))
        conn.commit()
        return cur.rowcount


def select_smart_candidates(
    coach_id: str,
    focus: str,
    equipment_list: List[str],
    exclude_ids: Optional[List[str]] = None,
    avoid_joints: Optional[List[str]] = None,
    limit: int = 18,
    exclude_families: Optional[List[str]] = None,
) -> Tuple[List[Dict[str, Any]], bool]:
    """
    Lọc thông minh ứng viên bài tập cho riêng coach_id:
    1. Khớp dụng cụ hiện có (fallback về bodyweight nếu thiếu).
    2. Loại bỏ bài trong lịch sử chống lặp 72 giờ của chính coach đó + exclude_ids + exclude_families.
    3. Loại bỏ bài đang bị chặn 30 ngày do 'joint_pain' hoặc trùng khớp cổ/lưng nếu đang đau.
    4. Mỗi movement_family tối đa 1 ứng viên để AI KHÔNG BAO GIỜ chọn 2 bài cùng khuôn chuyển động.
    """
    eq_set = set(equipment_list or ["bodyweight"])
    excl = set(exclude_ids or [])
    excl_fam = set(exclude_families or [])
    avoid_j = set(avoid_joints or [])
    now = time.time()
    cutoff = now - ANTI_REPEAT_SECONDS
    hana_slugs = set(load_hana_clips_manifest().keys())

    with _DB_LOCK:
        conn = _get_conn()
        hist_rows = conn.execute(
            "SELECT DISTINCT exercise_id FROM exercise_history WHERE coach_id = ? AND performed_at > ?",
            (coach_id, cutoff),
        ).fetchall()
        recent_ids = {r["exercise_id"] for r in hist_rows}

        fb_rows = conn.execute(
            "SELECT * FROM exercise_feedback WHERE coach_id = ?",
            (coach_id,),
        ).fetchall()
        fb_map = {r["exercise_id"]: dict(r) for r in fb_rows}

        # Chống lặp mềm (Soft Anti-Repeat) theo 2 giáo án vừa bấm tạo gần nhất (kể cả chưa chốt 72h)
        draft_rows = conn.execute(
            """
            SELECT plan_json FROM workout_sessions
            WHERE coach_id = ?
            ORDER BY created_at DESC
            LIMIT 2
            """,
            (coach_id,),
        ).fetchall()
        recent_draft_penalty: Dict[str, float] = {}
        for idx_d, dr in enumerate(draft_rows):
            try:
                p_obj = json.loads(dr["plan_json"] or "{}")
                pen = 2.4 if idx_d == 0 else 1.2
                for ex_item in p_obj.get("exercises") or []:
                    eid_d = ex_item.get("id")
                    if eid_d:
                        recent_draft_penalty[eid_d] = max(recent_draft_penalty.get(eid_d, 0.0), pen)
            except Exception:
                pass

    def _matches_equipment(ex: Dict[str, Any]) -> bool:
        tags = set(ex.get("equipment_tags") or ["bodyweight"])
        return bool(tags & eq_set)

    def _score_ex(ex: Dict[str, Any], ignore_recent: bool = False) -> Optional[float]:
        eid = ex["id"]
        fam = ex.get("movement_family") or eid
        if is_exercise_blacklisted(eid) or eid in excl or fam in excl_fam:
            return None
        if not _matches_equipment(ex):
            return None
        if not ignore_recent and eid in recent_ids:
            return None
        fb = fb_map.get(eid)
        if fb and float(fb.get("blocked_until") or 0) > now:
            return None
        if avoid_j and (set(ex.get("joint_risk_tags") or []) & avoid_j):
            return None

        score = float(fb["score"]) if fb else 1.0
        fgroups = ex.get("focus_groups") or []
        if focus == "glutes_no_quad":
            # Loại bỏ Squat/Lunge thiên đùi trước trừ phi được gắn nhãn an toàn glutes_no_quad
            if "glutes_no_quad" not in fgroups and ex.get("plane") in ("squat", "lunge"):
                return None
            if "glutes_no_quad" in fgroups:
                score += 5.0
            elif "lower" in fgroups:
                score += 1.0
        elif focus == "recovery":
            if "recovery" in fgroups:
                score += 5.0
            elif "posture" in fgroups:
                score += 2.0
        elif focus in fgroups:
            score += 4.0
        elif focus == "fullbody":
            score += 1.5
        if ex.get("tier_type") == "compound":
            score += 0.6
        elif ex.get("tier_type") == "combo":
            score += 0.3
        if ex.get("push_pull_role") == "pull":
            score += 0.35
        if eid in hana_slugs or ex.get("real_video_source"):
            score += 1.5
        if eid in recent_draft_penalty:
            score -= recent_draft_penalty[eid]
        # Smart Random Jitter: xáo trộn đều các bài cùng hạng & cùng mục tiêu để mỗi lần bấm đều mới mẻ
        score += random.uniform(0.0, 1.35)
        return score

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for ex in EXERCISES_CATALOG:
        sc = _score_ex(ex, ignore_recent=False)
        if sc is not None:
            scored.append((sc, ex))

    relaxed = False
    # Nếu chọn khắt khe quá còn ít hơn 6 bài thì nới lỏng phần recent_ids (vẫn tôn trọng excl & injured block)
    if len(scored) < 6:
        relaxed = True
        scored = []
        for ex in EXERCISES_CATALOG:
            sc = _score_ex(ex, ignore_recent=True)
            if sc is not None:
                if ex["id"] in recent_ids:
                    sc -= 2.5
                scored.append((sc, ex))

    # Nếu vẫn ít do dụng cụ quá hẹp, cho phép thêm bodyweight an toàn
    if len(scored) < 4:
        for ex in EXERCISES_CATALOG:
            if ex["id"] not in excl and "bodyweight" in ex.get("equipment_tags", []):
                if not any(item["id"] == ex["id"] for _, item in scored):
                    scored.append((0.5, ex))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    # Đa dạng hóa mặt phẳng chuyển động (planes) & KHÓA CỨNG tối đa 1 bài mỗi movement_family
    selected: List[Dict[str, Any]] = []
    plane_counts: Dict[str, int] = {}
    seen_fams: set = set()
    for _, ex in scored:
        fam = ex.get("movement_family") or ex["id"]
        if fam in seen_fams:
            continue
        pl = ex.get("plane", "other")
        if plane_counts.get(pl, 0) < 3 or len(scored) <= limit:
            selected.append(ex)
            seen_fams.add(fam)
            plane_counts[pl] = plane_counts.get(pl, 0) + 1
        if len(selected) >= limit:
            break

    # Bù nếu chưa đủ limit (ưu tiên vẫn không trùng movement_family)
    if len(selected) < limit:
        chosen_ids = {s["id"] for s in selected}
        for _, ex in scored:
            fam = ex.get("movement_family") or ex["id"]
            if ex["id"] not in chosen_ids and fam not in seen_fams:
                selected.append(ex)
                chosen_ids.add(ex["id"])
                seen_fams.add(fam)
            if len(selected) >= limit:
                break

    return selected, relaxed


def select_music_tracks(
    coach_id: str,
    min_bpm: float,
    max_bpm: float,
    count: int = 4,
    exclude_tracks: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    tracks = load_spotify_tracks()
    excl = {t.lower().strip() for t in (exclude_tracks or []) if t}
    cutoff = time.time() - TRACK_ANTI_REPEAT_SECONDS

    with _DB_LOCK:
        conn = _get_conn()
        rows = conn.execute(
            "SELECT DISTINCT track_name FROM track_history WHERE coach_id = ? AND performed_at > ?",
            (coach_id, cutoff),
        ).fetchall()
        recent_tracks = {r["track_name"].lower().strip() for r in rows}

    target_mid = (min_bpm + max_bpm) / 2.0
    ranked: List[Tuple[float, Dict[str, Any]]] = []
    for t in tracks:
        bpm = float(t.get("bpm") or 0)
        if bpm <= 0:
            continue
        t_key = f"{t.get('name', '')} — {t.get('artists', '')}".lower().strip()
        if t.get("name", "").lower().strip() in excl or t_key in excl:
            continue
        dist = abs(bpm - target_mid)
        in_band = min_bpm <= bpm <= max_bpm
        penalty = 0.0 if in_band else (dist * 1.4 + 12.0)
        if t.get("name", "").lower().strip() in recent_tracks:
            penalty += 25.0
        # Ưu tiên bài có thời lượng phù hợp (135s - 255s)
        dur = float(t.get("duration_sec") or 180)
        if dur < 115 or dur > 290:
            penalty += 15.0
        # Thêm nhiễu ngẫu nhiên nhẹ trong cùng dải BPM để nhạc đổi mới mỗi lần tạo giáo án
        jitter = random.uniform(0.0, 2.5) if in_band else random.uniform(0.0, 1.0)
        ranked.append((penalty + dist + jitter, t))

    ranked.sort(key=lambda pair: pair[0])
    chosen: List[Dict[str, Any]] = []
    seen_names = set()
    for _, t in ranked:
        nm = t.get("name", "").strip()
        if nm in seen_names:
            continue
        seen_names.add(nm)
        item = dict(t)
        if not item.get("spotify_url"):
            item["spotify_url"] = find_playlist_url(item.get("playlist", ""))
        chosen.append(item)
        if len(chosen) >= count:
            break
    return chosen


def save_workout_session(
    coach_id: str,
    title: str,
    focus: str,
    equipment_list: List[str],
    prompt_text: str,
    used_model: str,
    plan_data: Dict[str, Any],
) -> Dict[str, Any]:
    session_id = f"pu_{secrets.token_hex(8)}"
    share_code = f"sf{secrets.token_hex(4)}"
    now = time.time()
    exercises = plan_data.get("exercises") or []
    plan_data["session_id"] = session_id
    plan_data["share_code"] = share_code
    plan_data["coach_id"] = coach_id
    plan_data["committed"] = False
    plan_data["created_at"] = now

    with _DB_LOCK:
        conn = _get_conn()
        conn.execute(
            """
            INSERT INTO workout_sessions
            (session_id, share_code, coach_id, title, focus, num_exercises, equipment_json, prompt_text, used_model, plan_json, committed, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                session_id,
                share_code,
                coach_id,
                title,
                focus,
                len(exercises),
                json.dumps(equipment_list, ensure_ascii=False),
                prompt_text or "",
                used_model,
                json.dumps(plan_data, ensure_ascii=False),
                now,
            ),
        )
        conn.commit()
    return plan_data


def update_workout_session_plan(session_id: str, coach_id: str, plan_data: Dict[str, Any]) -> bool:
    with _DB_LOCK:
        conn = _get_conn()
        cur = conn.execute(
            "UPDATE workout_sessions SET plan_json = ? WHERE session_id = ? AND coach_id = ?",
            (json.dumps(plan_data, ensure_ascii=False), session_id, coach_id),
        )
        conn.commit()
        return cur.rowcount > 0


def get_session_for_coach(session_id: str, coach_id: str) -> Optional[Dict[str, Any]]:
    with _DB_LOCK:
        conn = _get_conn()
        row = conn.execute(
            "SELECT * FROM workout_sessions WHERE session_id = ? AND coach_id = ?",
            (session_id, coach_id),
        ).fetchone()
        if not row:
            return None
        plan = json.loads(row["plan_json"])
        plan["committed"] = bool(row["committed"])
        return plan


def get_session_by_share_code(share_code: str) -> Optional[Dict[str, Any]]:
    clean = re.sub(r"[^a-zA-Z0-9_-]", "", (share_code or "").strip())
    if not clean:
        return None
    with _DB_LOCK:
        conn = _get_conn()
        row = conn.execute(
            """
            SELECT ws.*, c.name AS coach_name, c.branch AS coach_branch
            FROM workout_sessions ws
            LEFT JOIN coaches c ON ws.coach_id = c.coach_id
            WHERE ws.share_code = ?
            """,
            (clean,),
        ).fetchone()
        if not row:
            return None
        plan = json.loads(row["plan_json"])
        # Lọc ẩn thông tin nội bộ HLV, chỉ giữ nội dung giáo án + tên HLV hướng dẫn
        return {
            "share_code": row["share_code"],
            "title": plan.get("title") or row["title"],
            "focus": plan.get("focus") or row["focus"],
            "training_mode": plan.get("training_mode") or "music",
            "mode_label": plan.get("mode_label") or "Kháng Lực Với Nhạc",
            "intensive_config": plan.get("intensive_config") or {},
            "coach_name": row["coach_name"] or "HLV StyleFit",
            "coach_branch": row["coach_branch"] or "StyleFit StepHi",
            "coach_summary": plan.get("coach_summary", ""),
            "exercises": plan.get("exercises") or [],
            "created_at": float(row["created_at"]),
            "readonly": True,
        }


def list_coach_sessions(coach_id: str, limit: int = 20) -> List[Dict[str, Any]]:
    with _DB_LOCK:
        conn = _get_conn()
        rows = conn.execute(
            """
            SELECT session_id, share_code, title, focus, num_exercises, used_model, committed, created_at
            FROM workout_sessions
            WHERE coach_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (coach_id, limit),
        ).fetchall()
        return [
            {
                "session_id": r["session_id"],
                "share_code": r["share_code"],
                "title": r["title"],
                "focus": r["focus"],
                "num_exercises": int(r["num_exercises"]),
                "used_model": r["used_model"],
                "committed": bool(r["committed"]),
                "created_at": float(r["created_at"]),
            }
            for r in rows
        ]


def commit_workout_session(coach_id: str, session_id: str) -> Dict[str, Any]:
    plan = get_session_for_coach(session_id, coach_id)
    if not plan:
        raise ValueError("Không tìm thấy giáo án này.")
    now = time.time()
    exercises = plan.get("exercises") or []
    with _DB_LOCK:
        conn = _get_conn()
        if not plan.get("committed"):
            for ex in exercises:
                eid = ex.get("id")
                if eid:
                    conn.execute(
                        "INSERT INTO exercise_history (coach_id, exercise_id, session_id, performed_at) VALUES (?, ?, ?, ?)",
                        (coach_id, eid, session_id, now),
                    )
                t_name = ex.get("song_title") or ""
                if t_name:
                    conn.execute(
                        "INSERT INTO track_history (coach_id, track_name, performed_at) VALUES (?, ?, ?)",
                        (coach_id, t_name, now),
                    )
            plan["committed"] = True
            conn.execute(
                "UPDATE workout_sessions SET committed = 1, plan_json = ? WHERE session_id = ? AND coach_id = ?",
                (json.dumps(plan, ensure_ascii=False), session_id, coach_id),
            )
            conn.commit()
    return {"ok": True, "committed": True, "locked_count": len(exercises)}


def record_exercise_feedback(
    coach_id: str,
    exercise_id: str,
    kind: str,
    note: str = "",
) -> Dict[str, Any]:
    now = time.time()
    with _DB_LOCK:
        conn = _get_conn()
        row = conn.execute(
            "SELECT * FROM exercise_feedback WHERE coach_id = ? AND exercise_id = ?",
            (coach_id, exercise_id),
        ).fetchone()
        cur_score = float(row["score"]) if row else 1.0
        cur_blocked = float(row["blocked_until"]) if row else 0.0
        cur_kg = int(row["preferred_kg"]) if row else 0

        if kind == "great":
            cur_score = min(3.0, round(cur_score * 1.25 + 0.1, 2))
            cur_blocked = 0.0
        elif kind == "too_light":
            cur_score = min(2.5, round(cur_score + 0.15, 2))
            cur_kg = min(3, (cur_kg + 1) if cur_kg else 2)
        elif kind == "joint_pain":
            cur_score = 0.1
            cur_blocked = now + BLOCK_JOINT_SECONDS
        else:
            raise ValueError("Loại phản hồi không hợp lệ (chọn great, too_light hoặc joint_pain).")

        conn.execute(
            """
            INSERT INTO exercise_feedback (coach_id, exercise_id, score, last_feedback, note, blocked_until, preferred_kg, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(coach_id, exercise_id) DO UPDATE SET
              score = excluded.score,
              last_feedback = excluded.last_feedback,
              note = excluded.note,
              blocked_until = excluded.blocked_until,
              preferred_kg = excluded.preferred_kg,
              updated_at = excluded.updated_at
            """,
            (coach_id, exercise_id, cur_score, kind, (note or "")[:160], cur_blocked, cur_kg, now),
        )
        conn.commit()
    return {
        "ok": True,
        "exercise_id": exercise_id,
        "feedback": kind,
        "score": cur_score,
        "blocked_days": 30 if kind == "joint_pain" else 0,
    }
