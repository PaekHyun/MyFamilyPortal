"""모듈 3 — 아이 일기장 (그림·사진 일기 + 자동 크롭 + 음성 + AI 대화 가이드).

- 업로드 시 서버가 (가능하면) 원근 보정 크롭. cv2/PerspectiveCrop이 없으면 원본만 저장
  (crop_status='original_only').
- 음성은 파일로 저장(경로만 DB). AI 대화 가이드는 후속 단계(지금은 자리만).
- 영상 첨부(2026-12-16): role='video', 청크 스트리밍 저장(용량 제한 없음 — RAM 안전),
  크롭/썸네일/자동대표 제외, 재생은 <video>(FileResponse — Range 206 지원).
"""
from __future__ import annotations

import asyncio
import os
import shutil
import time
import re
import sys
import threading
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from .. import config, db, gcal, utils
from . import settings

router = APIRouter(prefix="/api/v1/diary-kid", tags=["diary-kid"])

# 원근 크롭 소스 탐색 순서:
#   1) 프로젝트 내부 app/perspective_crop.py (git 에 포함 — 기본)
#   2) PORTAL_PERSPECTIVE_CROP 환경변수 경로
#   3) 저장소 형제 폴더 PerspectiveCrop/ (호환)
def _pc_dirs() -> list:
    cands = [config.ROOT / "app"]   # 프로젝트 내장 app/perspective_crop.py
    env = os.environ.get("PORTAL_PERSPECTIVE_CROP")
    if env:
        cands.append(Path(env))
    root = config.ROOT
    cands += [
        root.parent.parent / "PerspectiveCrop",   # 저장소의 형제 폴더
        root.parent / "PerspectiveCrop",           # 저장소 안(MyFamilyPortal/)
        root / "PerspectiveCrop",
    ]
    return cands


def _find_pc_dir() -> "Path | None":
    for d in _pc_dirs():
        if (d / "perspective_crop.py").exists():
            return d
    return None


_PC_DIR = _find_pc_dir()


def _try_crop(data: bytes) -> bytes | None:
    """원근 보정 시도. cv2/PerspectiveCrop 없으면 None."""
    try:
        # HEIC(아이폰·삼성 고효율 사진) — cv2가 못 읽으므로 pillow-heif로 JPEG 바이트로 디코딩 먼저(2026-12-23).
        # ISO BMFF 매직: 바이트 4~7 = 'ftyp'. 미설치/실패 시 None(크롭 생략 — 원본만 저장되는 기존 동작).
        if data[4:8] == b"ftyp":
            import io as _io
            from PIL import Image as _PI, ImageOps as _PIO
            import pillow_heif as _ph
            _ph.register_heif_opener()
            _im = _PIO.exif_transpose(_PI.open(_io.BytesIO(data)))
            _jb = _io.BytesIO()
            _im.convert("RGB").save(_jb, format="JPEG", quality=92)
            data = _jb.getvalue()
        if _PC_DIR and str(_PC_DIR) not in sys.path:
            sys.path.insert(0, str(_PC_DIR))
        import cv2  # noqa: F401
        import numpy as np  # noqa: F401
        from perspective_crop import find_book_corners, load_image, warp_book  # type: ignore
        import io
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
            tf.write(data)
            tmp = tf.name
        try:
            img = load_image(tmp)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        if img is None:
            return None
        # 검출은 축소본에서(원본 6000px에서 AI 검출을 돌리면 RAM/CPU 폭증 → 서버 다운 위험).
        # 검출된 귀퉁이는 원본 좌표로 되돌려 워프는 원본 해상도로 한다.
        H, W = img.shape[:2]
        scale = 1.0
        if max(H, W) > 1600:
            scale = 1600 / max(H, W)
            small = cv2.resize(img, (round(W * scale), round(H * scale)), interpolation=cv2.INTER_AREA)
        else:
            small = img
        quad = find_book_corners(small)
        if quad is None:
            return None
        if scale != 1.0:
            quad = quad / scale
        # 불량 탐지 거부(2026-12-17 보정): 책이 아닌 사진(그림·밝은 물체)에서 오탐하면
        # Tiny 왜곡 출력 → 모자이크로 보임. 귀퉁이 이미지 밖 / 검출 면적 < 20% / 출력 < 0.45배면 거부 → original_only.
        qx, qy = quad[:, 0], quad[:, 1]
        if (qx.min() < -0.05 * W or qx.max() > 1.05 * W
                or qy.min() < -0.05 * H or qy.max() > 1.05 * H):
            return None
        quad_area = 0.5 * abs(float(np.dot(qx, np.roll(qy, -1)) - np.dot(qy, np.roll(qx, -1))))
        if quad_area < 0.20 * W * H:
            return None
        out = warp_book(img, quad)
        oh, ow = out.shape[:2]
        if ow < 0.45 * W or oh < 0.45 * H:
            return None
        import cv2 as _cv2
        ok, buf = _cv2.imencode(".jpg", out)
        return buf.tobytes() if ok else None
    except Exception:
        return None


def backfill_media_group_ids() -> int:
    """group_id NULL인 이전 업로드 row에 그룹 키를 채운다 (마이그레이션 이전 업로드 대응).

    NULL이면 앨범 쿼리의 NOT EXISTS 짝지기가 깨져 원본+크롭본이 함께 수록된다.
    짝지 규칙: 같은 entry + 같은 파일명(업로드명) + created_at 5초 이내 클러스터.
    파일명 규칙(uploads 참고): original `{uuid8}_{filename}` / cropped `…_cropped_{filename}` / thumb `…_thumb_{filename}`.
    반환: 업데이트된 row 수.
    """
    from collections import defaultdict
    from datetime import datetime
    rows = db.query("SELECT id, role, rel_path, entry_id, created_at FROM diary_kid_media WHERE group_id IS NULL")
    if not rows:
        return 0

    def suffix(rel: str) -> str:
        base = rel.rsplit("/", 1)[-1]
        m = re.match(r"^[0-9a-fA-F]{8}_(?:cropped_|thumb_)?(.+)$", base)
        return m.group(1) if m else base

    def parse_t(s):
        try:
            return datetime.fromisoformat(s)
        except Exception:  # noqa: BLE001
            return None

    idx = defaultdict(list)
    for r in rows:
        idx[(r["entry_id"], suffix(r["rel_path"]))].append(r)

    updated = 0
    for key, rs in idx.items():
        rs.sort(key=lambda r: r["created_at"] or "")
        clusters, cluster = [], [rs[0]]
        for r in rs[1:]:
            t1, t2 = parse_t(cluster[-1]["created_at"]), parse_t(r["created_at"])
            if t1 and t2 and (t2 - t1).total_seconds() <= 5:
                cluster.append(r)
            else:
                clusters.append(cluster)
                cluster = [r]
        clusters.append(cluster)
        for cl in clusters:
            gid = uuid.uuid4().hex[:12]
            for r in cl:
                with db.tx() as conn:
                    conn.execute("UPDATE diary_kid_media SET group_id=? WHERE id=?", (gid, r["id"]))
                updated += 1
    return updated


def heal_bad_crops() -> int:
    """기존 불량 cropped 행+파일 제거 (검증 없던 시절의 오탐 산물).

    기준 = _try_crop 검증과 동일: cropped 출력이 원본 대비 폭/높이 0.45배 미만 또는 면적 20% 미만.
    원본이 없는 NULL-group row는 절대 하한(짧은 변 400px 미만) 사용. 원본·썸네일은 절대 보존 — 파생물만 제거.
    """
    from PIL import Image
    rows = db.query("SELECT id, role, rel_path, group_id FROM diary_kid_media WHERE role IN ('cropped','original')")
    originals = {}
    for r in rows:
        if r["role"] == "original" and r["group_id"] is not None:
            originals[r["group_id"]] = r["rel_path"]
    removed = 0
    for r in rows:
        if r["role"] != "cropped":
            continue
        fp = utils.abs_path(r["rel_path"])
        bad = False
        try:
            if not os.path.exists(fp):
                bad = True                       # 죽은 row (파일 이미 없음)
            else:
                cw, ch = Image.open(fp).size
                op = originals.get(r["group_id"]) if r["group_id"] is not None else None
                if op:
                    ofp = utils.abs_path(op)
                    if os.path.exists(ofp):
                        ow0, oh0 = Image.open(ofp).size
                        bad = (cw < 0.45 * ow0 or ch < 0.45 * oh0
                               or cw * ch < 0.20 * ow0 * oh0)
                else:
                    bad = min(cw, ch) < 400      # 원본 비교 불가 → 절대 하한
        except Exception:  # noqa: BLE001
            bad = False                          # 파일 읽기 실패면 건드리지 않음
        if bad:
            with db.tx() as c:
                c.execute("DELETE FROM diary_kid_media WHERE id=?", (r["id"],))
            utils.delete_file(r["rel_path"])
            removed += 1
    return removed


# ── 구글 캘린더 미러(아이 일기 = 종일 일정) ──────────────
def _kid_calendar_id() -> str | None:
    cfg = gcal.load_config()
    ids = cfg.get("calendar_ids") or {}
    cid = ids.get("diary_kid")
    if not cid:
        return None
    return cid if isinstance(cid, str) else (cid[0] if cid else None)


def _kid_summary(e: dict) -> str:
    return settings.kid_calendar_emoji() + " " + (e.get("title") or "아이 일기")


def _kid_title_from_summary(summary: str) -> str:
    s = (summary or "").strip()
    prefix = settings.kid_calendar_emoji()
    if prefix and s.startswith(prefix):
        s = s[len(prefix):].strip()
    elif s.startswith("🖍"):   # 이모지를 바꾼 경우 구형 접두사 호환
        s = s[1:].strip()
    return s


def pull_edits() -> int:
    """구글에서 수정된 아이 일기(제목·날짜·본문)를 포털에 반영. 반영 건수 반환.

    로컬에 저장했지만 아직 구글에 못 올린 항목(mirror_dirty=1)은 덮어쓰지 않는다.
    날짜는 YYYY-MM-DD 형식일 때만 반영(잘못된 값 보호).
    """
    if not gcal.is_connected():
        return 0
    cal_id = _kid_calendar_id()
    if not cal_id:
        return 0
    n = 0
    rows = db.query("SELECT id, calendar_event_id FROM diary_kid_entries "
                    "WHERE deleted_at IS NULL AND calendar_event_id IS NOT NULL AND COALESCE(mirror_dirty,0)=0")
    for r in rows:
        ev = gcal.get_event(cal_id, r["calendar_event_id"])
        if not ev:      # 삭제 처리는 pull_deletions 담당
            continue
        gdate = (ev.get("start") or {}).get("date") or ((ev.get("start") or {}).get("dateTime") or "")[:10]
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", gdate or ""):
            continue
        gtitle = _kid_title_from_summary(ev.get("summary", ""))
        gnote = ev.get("description", "") or ""
        cur = db.query_one("SELECT diary_date, title, note FROM diary_kid_entries WHERE id=?", (r["id"],))
        if cur and (cur["diary_date"] != gdate or (cur["title"] or "") != gtitle or (cur["note"] or "") != gnote):
            with db.tx() as c:
                c.execute("UPDATE diary_kid_entries SET diary_date=?, title=?, note=?, updated_at=? WHERE id=?",
                          (gdate, gtitle, gnote, utils.now_iso(), r["id"]))
            n += 1
    return n


def _mirror_kid(eid: int) -> dict:
    """아이 일기를 구글 캘린더에 종일 일정으로 생성/갱신. 결과 상태 반환.

    동시 미러(사진추가/녹음 등)로 중복 생성되지 않도록 항목별 락으로 직렬화한다.
    """
    with _lock_for(eid):
        row = db.query_one("SELECT * FROM diary_kid_entries WHERE id=?", (eid,))
        if not row or row["deleted_at"]:
            return {"status": "skipped"}
        e = dict(row)
        if not gcal.is_connected():
            return {"status": "noauth"}
        cal_id = _kid_calendar_id()
        if not cal_id:
            return {"status": "noconfig"}
        body = gcal.build_event_body(_kid_summary(e), e.get("note") or "", None,
                                     e.get("diary_date"), None, True)
        try:
            if e.get("calendar_event_id"):
                gcal.patch_event(cal_id, e["calendar_event_id"], body)
                with db.tx() as c:
                    c.execute("UPDATE diary_kid_entries SET mirror_dirty=0, calendar_event_id=? WHERE id=?",
                              (e["calendar_event_id"], eid))
            else:
                ev = gcal.insert_event(cal_id, body)
                with db.tx() as c:
                    c.execute("UPDATE diary_kid_entries SET mirror_dirty=0, calendar_event_id=? WHERE id=?",
                              (ev["id"], eid))
            return {"status": "ok"}
        except Exception as ex:  # noqa: BLE001
            return {"status": "error", "detail": str(ex)[:200]}


# 항목별 미러 직렬화 락 — 동시 저장 시 중복 캘린더 생성 방지
_mirror_locks: dict = {}
_locks_guard = threading.Lock()


def _lock_for(eid: int) -> threading.Lock:
    with _locks_guard:
        lk = _mirror_locks.get(eid)
        if lk is None:
            lk = threading.Lock()
            _mirror_locks[eid] = lk
        return lk


def _mirror_kid_bg(eid: int) -> None:
    """로컬 우선 저장을 막지 않도록 미러를 백그라운드 스레드에서 실행한다."""
    try:
        threading.Thread(target=_mirror_kid, args=(eid,), daemon=True).start()
    except Exception:  # noqa: BLE001
        pass


def _delete_kid_event(cal_id: str, event_id: str) -> bool:
    """구글 이벤트 삭제. 성공 여부 반환(404/410은 이미 없음 → 성공)."""
    try:
        gcal.delete_event(cal_id, event_id)
        return True
    except Exception:  # noqa: BLE001
        return False


def pull_deletions() -> int:
    """구글에서 지워진 아이 일기를 포털에도 반영.

    각 미러 일기의 calendar_event_id가 구글에 없으면(cancelled/404) 로컬을 soft-delete.
    반환: 반영된 건수. (주기 동기화에서 호출)
    """
    if not gcal.is_connected():
        return 0
    cal_id = _kid_calendar_id()
    if not cal_id:
        return 0
    n = 0
    rows = db.query("SELECT id, calendar_event_id FROM diary_kid_entries "
                    "WHERE deleted_at IS NULL AND calendar_event_id IS NOT NULL")
    for r in rows:
        if gcal.event_exists(cal_id, r["calendar_event_id"]) is False:
            with db.tx() as c:
                c.execute("UPDATE diary_kid_entries SET deleted_at=?, updated_at=? WHERE id=?",
                          (utils.now_iso(), utils.now_iso(), r["id"]))
            n += 1
    return n


def remirror_pending() -> int:
    """미러 재시도: (1) 구글에서 아직 못 지운 삭제분 (2) 아직 구글에 없는 일기."""
    if not gcal.is_connected():
        return 0
    pull_deletions()
    cal_id_all = _kid_calendar_id()
    if cal_id_all:
        for r in db.query("SELECT id, calendar_event_id FROM diary_kid_entries "
                         "WHERE deleted_at IS NOT NULL AND calendar_event_id IS NOT NULL"):
            if r["calendar_event_id"] and _delete_kid_event(cal_id_all, r["calendar_event_id"]):
                with db.tx() as c:
                    c.execute("UPDATE diary_kid_entries SET calendar_event_id=NULL WHERE id=?", (r["id"],))
    n = 0
    for r in db.query("SELECT id FROM diary_kid_entries WHERE deleted_at IS NULL AND calendar_event_id IS NULL"):
        if _mirror_kid(r["id"]).get("status") == "ok":
            n += 1
    return n


@router.get("/entries")
def list_entries(from_: str | None = None, to: str | None = None):
    sql = "SELECT * FROM diary_kid_entries WHERE deleted_at IS NULL"
    params: list = []
    if from_:
        sql += " AND diary_date >= ?"
        params.append(from_)
    if to:
        sql += " AND diary_date <= ?"
        params.append(to)
    sql += " ORDER BY diary_date DESC"
    entries = [dict(r) for r in db.query(sql, tuple(params))]
    for e in entries:
        e["media"] = [dict(m) for m in db.query(
            "SELECT * FROM diary_kid_media WHERE entry_id = ?", (e["id"],))]
    return {"entries": entries}


@router.get("/entries/{eid}")
def get_entry(eid: int):
    row = db.query_one("SELECT * FROM diary_kid_entries WHERE id = ?", (eid,))
    if not row or row["deleted_at"]:
        raise HTTPException(404, "entry not found")
    out = dict(row)
    out["media"] = [dict(m) for m in db.query(
        "SELECT * FROM diary_kid_media WHERE entry_id = ?", (eid,))]
    return out


@router.post("/entries")
def create_entry(payload: dict):
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO diary_kid_entries(diary_date, title, note, album_pick, mirror_dirty, created_at, updated_at) "
            "VALUES (?,?,?,?,1,?,?)",
            (payload.get("diary_date") or utils.now_iso()[:10], payload.get("title", ""),
             payload.get("note", ""), 1 if payload.get("album_pick") else 0,
             utils.now_iso(), utils.now_iso()),
        )
        eid = cur.lastrowid
    if payload.get("mirror", True):
        _mirror_kid_bg(eid)   # 백그라운드(저장을 막지 않음)
    return {"id": eid, "crop_status": "none", "mirror": {"status": "queued"}}


@router.patch("/entries/{eid}")
def update_entry(eid: int, payload: dict):
    fields = ["title", "note", "diary_date", "album_pick"]
    sets, params = [], []
    for f in fields:
        if f in payload:
            sets.append(f"{f} = ?")
            params.append(1 if f == "album_pick" and payload[f] else payload[f])
    if sets:
        sets.append("mirror_dirty=1")
        sets.append("updated_at = ?")
        params += [utils.now_iso(), eid]
        with db.tx() as c:
            c.execute(f"UPDATE diary_kid_entries SET {', '.join(sets)} WHERE id = ?", tuple(params))
    if payload.get("mirror", True):
        _mirror_kid_bg(eid)   # 백그라운드(수정 저장을 막지 않음)
    return {"ok": True, "mirror": {"status": "queued"}}


@router.delete("/entries/{eid}")
def delete_entry(eid: int):
    """아이 일기 삭제(soft) + 구글 이벤트 삭제. 삭제 실패 시 재시도 대상으로 남긴다."""
    e = db.query_one("SELECT calendar_event_id FROM diary_kid_entries WHERE id=?", (eid,))
    cleared = False
    if e and e["calendar_event_id"] and gcal.is_connected():
        cal_id = _kid_calendar_id()
        if cal_id:
            cleared = _delete_kid_event(cal_id, e["calendar_event_id"])
    with db.tx() as c:
        if cleared:
            c.execute("UPDATE diary_kid_entries SET deleted_at=?, updated_at=?, calendar_event_id=NULL WHERE id=?",
                      (utils.now_iso(), utils.now_iso(), eid))
        else:
            c.execute("UPDATE diary_kid_entries SET deleted_at=?, updated_at=? WHERE id=?",
                      (utils.now_iso(), utils.now_iso(), eid))
    return {"ok": True, "google_deleted": cleared}


async def _process_photo(eid: int, meta: dict, fname: str, gid: str, crop: bool) -> tuple[list, bool]:
    """저장된 원본 파일에서 크롭/썸네일 생성 → (saved extras, crop_ok).

    처리 실패는 잡아서 콘솔에 기록하고 원본만 남긴다(업로드 전체 실패로 번지지 않게).
    """
    try:
        data = utils.abs_path(meta["rel_path"]).read_bytes()
    except OSError:
        data = b""
    try:
        # cv2/PIL 처리는 동기·CPU 집약이라 스레드에서 실행한다(막히면 다음 요청이 함께 실패함).
        cropped = await asyncio.to_thread(_try_crop, data) if (crop and data) else None
        extras = []
        crop_ok = False
        if cropped:
            cm = utils.save_upload("diary-kid", f"cropped_{fname}", cropped, str(eid))
            with db.tx() as c:
                c.execute("INSERT INTO diary_kid_media(entry_id, role, rel_path, mime, bytes, group_id, created_at) "
                          "VALUES (?,?,?,?,?,?,?)",
                          (eid, "cropped", cm["rel_path"], cm["mime"], cm["bytes"], gid, utils.now_iso()))
            extras.append({"role": "cropped", "rel_path": cm["rel_path"]})
            crop_ok = True
        thumb = await asyncio.to_thread(utils.make_thumb, cropped or data) if data else None
        if thumb:
            tm = utils.save_upload("diary-kid", f"thumb_{fname}", thumb, str(eid))
            with db.tx() as c:
                c.execute("INSERT INTO diary_kid_media(entry_id, role, rel_path, mime, bytes, group_id, created_at) "
                          "VALUES (?,?,?,?,?,?,?)",
                          (eid, "thumb", tm["rel_path"], "image/jpeg", tm["bytes"], gid, utils.now_iso()))
            extras.append({"role": "thumb", "rel_path": tm["rel_path"]})
        return extras, crop_ok
    except Exception as e:  # noqa: BLE001
        print(f"[diary-kid] crop/thumb failed eid={eid} file={fname!r}: {type(e).__name__}: {e}", flush=True)
        return [], False


def _after_photo(eid: int, crop: bool, crop_ok: bool) -> str:
    """사진 저장 후 마무리: 대표그림 자동 지정 + crop_status 갱신. 반환값은 crop_status."""
    if not crop:
        crop_status = "skipped"
    elif crop_ok:
        crop_status = "ok"
    else:
        crop_status = "original_only"
    row = db.query_one("SELECT cover_media_id FROM diary_kid_entries WHERE id=?", (eid,))
    if row is not None and not row["cover_media_id"]:
        first = db.query_one("SELECT id FROM diary_kid_media WHERE entry_id=? AND role NOT IN ('voice','video') "
                             "ORDER BY id ASC LIMIT 1", (eid,))
        if first:
            with db.tx() as c:
                c.execute("UPDATE diary_kid_entries SET cover_media_id=? WHERE id=?", (first["id"], eid))
    with db.tx() as c:
        c.execute("UPDATE diary_kid_entries SET crop_status=?, updated_at=? WHERE id=?",
                  (crop_status, utils.now_iso(), eid))
    return crop_status


# ── 청크 업로드(모바일/Tailscale 등 불안정 링크용): 2MB 단위로 보내 끊겨도 그 청크만 재시도 ──
_CHUNK_SIZE = 2 * 1024 * 1024
_UPLOADS: dict[str, dict] = {}


def _upload_part_path(upload_id: str) -> Path:
    return config.FILES_DIR / ".uploads" / f"{upload_id}.part"


def _get_upload(upload_id: str) -> dict:
    info = _UPLOADS.get(upload_id)
    if not info:
        raise HTTPException(404, "upload not found (서버가 재시작됐을 수 있어요 — 처음부터 다시 시도하세요)")
    return info


@router.post("/entries/{eid}/upload/init")
def upload_init(eid: int, payload: dict):
    if not db.query_one("SELECT id FROM diary_kid_entries WHERE id=? AND deleted_at IS NULL", (eid,)):
        raise HTTPException(404, "entry not found")
    print(f"[diary-kid] upload/init eid={eid} file={payload.get('filename')!r} size={payload.get('size')}", flush=True)
    # 만료 정리(1시간 지난 미완성 업로드)
    now = time.time()
    for k in [k for k, v in _UPLOADS.items() if now - v["created"] > 3600]:
        try: _upload_part_path(k).unlink(missing_ok=True)
        except OSError: pass
        _UPLOADS.pop(k, None)
    uid = uuid.uuid4().hex[:16]
    folder = config.FILES_DIR / ".uploads"; folder.mkdir(parents=True, exist_ok=True)
    _upload_part_path(uid).write_bytes(b"")
    _UPLOADS[uid] = {"eid": eid, "filename": payload.get("filename") or "img.jpg",
                     "size": int(payload.get("size") or 0), "mime": payload.get("mime") or None,
                     "created": now}
    return {"upload_id": uid, "chunk_size": _CHUNK_SIZE}


@router.post("/entries/{eid}/upload/chunk")
async def upload_chunk(eid: int, request: Request, upload_id: str, offset: int):
    info = _get_upload(upload_id)
    if info["eid"] != eid:
        raise HTTPException(403, "upload belongs to another entry")
    part = _upload_part_path(upload_id)
    received = part.stat().st_size if part.exists() else 0
    if offset != received:
        raise HTTPException(409, f"offset mismatch (서버는 {received}바이트까지 받음)")
    body = await request.body()
    if not body:
        raise HTTPException(400, "empty chunk")
    with open(part, "ab") as out:
        out.write(body)
    print(f"[diary-kid] upload/chunk {upload_id} offset={offset} +{len(body)}B -> {received + len(body)}B", flush=True)
    return {"upload_id": upload_id, "received": received + len(body)}


@router.post("/entries/{eid}/upload/complete")
async def upload_complete(eid: int, payload: dict):
    uid = payload.get("upload_id") or ""
    info = _get_upload(uid)
    if info["eid"] != eid:
        raise HTTPException(403, "upload belongs to another entry")
    part = _upload_part_path(uid)
    if not part.exists():
        raise HTTPException(404, "upload part missing")
    if info["size"] and part.stat().st_size != info["size"]:
        raise HTTPException(400, f"size mismatch: 기대 {info['size']}바이트, 받은 {part.stat().st_size}바이트")
    fname = utils.safe_name(info["filename"])
    folder = config.FILES_DIR / "diary-kid" / str(eid); folder.mkdir(parents=True, exist_ok=True)
    final = folder / f"{uuid.uuid4().hex[:8]}_{fname}"
    shutil.move(str(part), str(final))
    meta = {"rel_path": f"diary-kid/{eid}/{final.name}", "bytes": final.stat().st_size,
            "mime": info["mime"] or utils.guess_mime(fname)}
    gid = uuid.uuid4().hex[:12]
    with db.tx() as c:
        c.execute("INSERT INTO diary_kid_media(entry_id, role, rel_path, mime, bytes, group_id, created_at) "
                  "VALUES (?,?,?,?,?,?,?)",
                  (eid, "original", meta["rel_path"], meta["mime"], meta["bytes"], gid, utils.now_iso()))
    extras, crop_ok = await _process_photo(eid, meta, fname, gid, bool(payload.get("crop", True)))
    crop_status = _after_photo(eid, bool(payload.get("crop", True)), crop_ok)
    print(f"[diary-kid] upload/complete eid={eid} file={fname!r} bytes={meta['bytes']} crop={crop_status}", flush=True)
    _UPLOADS.pop(uid, None)
    return {"entry_id": eid, "crop_status": crop_status,
            "media": [{"role": "original", "rel_path": meta["rel_path"]}] + extras}


@router.post("/entries/{eid}/images")
async def upload_images(eid: int, files: list[UploadFile] = File(...), crop: bool = True):
    if not db.query_one("SELECT id FROM diary_kid_entries WHERE id=? AND deleted_at IS NULL", (eid,)):
        raise HTTPException(404, "entry not found")
    saved, crop_ok = [], False
    for uf in files:
        fname = uf.filename or "img.jpg"
        ctype = (uf.content_type or "").split(";")[0].strip().lower()
        if utils.is_video(fname, ctype):
            # 영상: 청크 스트리밍 저장(용량 제한 없음 — RAM 안전), 크롭/썸네일/그룹 없음
            meta = await utils.save_upload_stream("diary-kid", fname, uf, str(eid), mime=ctype or None)
            with db.tx() as c:
                c.execute("INSERT INTO diary_kid_media(entry_id, role, rel_path, mime, bytes, created_at) "
                          "VALUES (?,?,?,?,?,?)",
                          (eid, "video", meta["rel_path"], ctype or meta["mime"], meta["bytes"], utils.now_iso()))
            saved.append({"role": "video", "rel_path": meta["rel_path"]})
            continue
        # 사진: 청크 스트리밍 저장(대용량 휴대폰 사진도 RAM에 통째로 올리지 않음 — 영상과 동일)
        gid = uuid.uuid4().hex[:12]     # 같은 업로드(원본+크롭+썸네일) 묶음 키
        meta = await utils.save_upload_stream("diary-kid", uf.filename or "img.jpg", uf, str(eid), mime=ctype or None)
        with db.tx() as c:
            c.execute("INSERT INTO diary_kid_media(entry_id, role, rel_path, mime, bytes, group_id, created_at) "
                      "VALUES (?,?,?,?,?,?,?)",
                      (eid, "original", meta["rel_path"], meta["mime"], meta["bytes"], gid, utils.now_iso()))
        saved.append({"role": "original", "rel_path": meta["rel_path"]})
        extras, ok = await _process_photo(eid, meta, fname, gid, crop)
        saved.extend(extras)
        crop_ok = crop_ok or ok
    crop_status = _after_photo(eid, crop, crop_ok)
    return {"entry_id": eid, "crop_status": crop_status, "media": saved}


@router.delete("/media/{mid}")
def delete_media(mid: int):
    """업로드한 사진/음성/영상 삭제. 사진은 같은 업로드(원본+크롭+썸네일; group_id)를 함께 삭제한다."""
    row = db.query_one("SELECT * FROM diary_kid_media WHERE id = ?", (mid,))
    if not row:
        raise HTTPException(404, "media not found")
    gid = row["group_id"]
    if gid:                                             # 사진 그룹
        rows = [dict(r) for r in db.query("SELECT * FROM diary_kid_media WHERE entry_id=? AND group_id=?",
                                          (row["entry_id"], gid))]
    else:                                               # 음성 등 단일(구데이터 포함)
        rows = [dict(row)]
    ids = [r["id"] for r in rows]
    for r in rows:
        utils.delete_file(r["rel_path"])
    with db.tx() as c:
        for i in ids:
            c.execute("DELETE FROM diary_kid_media WHERE id = ?", (i,))
        placeholders = ",".join("?" * len(ids))
        c.execute(f"UPDATE diary_kid_entries SET cover_media_id=NULL WHERE cover_media_id IN ({placeholders})",
                  tuple(ids))
    return {"ok": True, "deleted": ids}


@router.post("/entries/{eid}/cover")
def set_cover(eid: int, payload: dict):
    """대표그림 지정. media_id 미지정/null 이면 해제."""
    mid = payload.get("media_id")
    if mid in ("", 0, "0"):
        mid = None
    if mid is not None:
        m = db.query_one("SELECT id FROM diary_kid_media WHERE id=? AND entry_id=? AND role NOT IN ('voice','video')", (mid, eid))
        if not m:
            raise HTTPException(400, "해당 일기의 사진이 아닙니다")
    with db.tx() as c:
        c.execute("UPDATE diary_kid_entries SET cover_media_id=?, updated_at=? WHERE id=?",
                  (mid, utils.now_iso(), eid))
    return {"ok": True, "cover_media_id": mid}


@router.post("/entries/{eid}/voice")
async def upload_voice(eid: int, file: UploadFile = File(...)):
    if not db.query_one("SELECT id FROM diary_kid_entries WHERE id=? AND deleted_at IS NULL", (eid,)):
        raise HTTPException(404, "entry not found")
    ctype = (file.content_type or "").split(";")[0].strip().lower()
    if not utils.is_audio(file.filename, ctype):
        raise HTTPException(400, "음성 파일이 아니에요 (mp3·wav·m4a·webm·ogg·opus·aac·flac)")
    # 청크 스트리밍 저장 — 메모리에 통째로 올리지 않는다(영상과 동일 방식)
    meta = await utils.save_upload_stream("diary-kid", file.filename or "voice.webm", file, str(eid),
                                          mime=ctype or None)
    with db.tx() as c:
        cur = c.execute("INSERT INTO diary_kid_media(entry_id, role, rel_path, mime, bytes, created_at) "
                        "VALUES (?,?,?,?,?,?)",
                        (eid, "voice", meta["rel_path"], ctype or meta["mime"], meta["bytes"], utils.now_iso()))
    return {"id": cur.lastrowid, "rel_path": meta["rel_path"]}


@router.post("/remirror")
def remirror_all():
    """구글에서 지워지거나 수정된 일기를 반영(pulled)한 뒤, 구글에 없는 일기를 등록(mirrored)."""
    pulled = pull_deletions() + pull_edits()
    return {"ok": True, "mirrored": remirror_pending(), "pulled": pulled}


@router.get("/media/{mid}")
def serve_media(mid: int):
    row = db.query_one("SELECT rel_path, mime FROM diary_kid_media WHERE id = ?", (mid,))
    if not row:
        raise HTTPException(404, "media not found")
    try:
        if (row["mime"] or "").startswith(("video/", "audio/")):
            # 영상·음성: FileResponse 스트리밍 + Range(206) — 대용량 파일 탐색(2026-12-16)
            # 음성은 녹음과 동일 경로로 <audio controls> 재생(파일 업로드 음성 포함)
            fp = utils.abs_path(row["rel_path"])
            if not fp.exists():
                raise FileNotFoundError(row["rel_path"])
            return FileResponse(fp, media_type=row["mime"])
        mime = (row["mime"] or "").lower()
        if mime.startswith("image/heic") or mime.startswith("image/heif"):
            # HEIC는 크롬계 브라우저가 렌더 못 함 — pillow-heif 있으면 JPEG로 즉시 변환해 서빙(2026-12-23).
            # 기존에 업로드된 HEIC(썸네일 없는 구데이터)도 이 경로로 복구된다. 변환 실패 시 원본 서빙(다운로드는 가능).
            try:
                import io
                from PIL import Image, ImageOps
                import pillow_heif
                pillow_heif.register_heif_opener()
                fp0 = utils.abs_path(row["rel_path"])
                if fp0.exists():
                    him = ImageOps.exif_transpose(Image.open(fp0))
                    ob = io.BytesIO()
                    him.convert("RGB").save(ob, format="JPEG", quality=88)
                    from fastapi.responses import Response
                    return Response(content=ob.getvalue(), media_type="image/jpeg")
            except Exception:  # noqa: BLE001
                pass
        return utils.file_response(row["rel_path"], row["mime"])
    except FileNotFoundError:
        raise HTTPException(404, "file missing")
