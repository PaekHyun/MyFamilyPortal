"""NAS 저장소(첨부 파일만) — 설정·연동·테스트·기존 파일 이전.

역할(2026-12-21 결정): 사진·영상·음성 등 **첨부 파일만** NAS에 저장한다.
**DB(portal.db)·시크릿(data/secrets)·인증서(data/certs)는 항상 로컬** 유지(SQLite 공유 폴더 손상 방지).

- config.FILES_DIR/EXPORTS_DIR는 모듈 __getattr__(PEP 562)로 동적 — 이 모듈의 apply()가 오버라이드를 켜고 끈다.
- 자격증명(user/password)은 data/secrets/nas.json(비밀값, git 제외) — 설정 DB·JSON 내보내기에는 절대 넣지 않는다.
- 인증은 Windows `net use`(UNC 세션 확립) — 서버 프로세스 세션에서 공유 폴더 접속을 만든다.
- 기존 파일 이전: 로컬 data/files → <NAS>/files 를 백그라운드 복사(진행률) + 크기 검증 + 재정합 후 전환.
  전환 전까지 앱은 로컬을 그대로 쓰므로 깨지는 구간이 없고, 복사가 끝나면 새 파일도 NAS에 저장된다.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import config, db

# 이전(마이그레이션) 진행 상태 — GET /settings/nas/status 가 읽는다(인메모리, 서버 재시작 시 초기화).
_mig: dict = {"running": False, "done": 0, "total": 0, "percent": 0,
              "copied": 0, "skipped": 0, "error": None, "phase": "", "finished_at": None}
_mig_lock = threading.Lock()


# ── 설정 저장/조회(settings 테이블 — storage는 settings 모듈을 import 하지 않는다(순환 방지)) ──
def _get(key: str, default: str | None = None) -> str | None:
    row = db.query_one("SELECT value FROM settings WHERE key=?", (key,))
    return row["value"] if row else default


def _set(key: str, value: str) -> None:
    with db.tx() as c:
        c.execute("INSERT INTO settings(key,value) VALUES(?,?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def _load_creds() -> dict:
    """data/secrets/nas.json — {user, password}. 없거나 손상되면 빈 dict."""
    try:
        if config.NAS_SECRETS_FILE.exists():
            data = json.loads(config.NAS_SECRETS_FILE.read_text(encoding="utf-8")) or {}
            return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        pass
    return {}


def _save_creds(user: str, password: str) -> None:
    config.NAS_SECRETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.NAS_SECRETS_FILE.write_text(
        json.dumps({"user": user or "", "password": password or ""}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")


def get_config() -> dict:
    """현재 NAS 저장소 설정 — DB(nas_enabled/nas_path) + secrets(nas.json 자격증명)."""
    creds = _load_creds()
    return {
        "enabled": (_get("nas_enabled") or "0") == "1",
        "path": (_get("nas_path") or "").strip(),
        "user": str(creds.get("user") or ""),
        "has_password": bool(creds.get("password")),
    }


def status() -> dict:
    """화면용 저장소 상태 — 활성 여부·경로·이전 진행률."""
    cfg = get_config()
    files = config.files_dir()
    active = files != config.local_files_dir()
    return {**cfg, "active": active, "files_dir": str(files), "migration": dict(_mig)}


# ── 인증(Windows net use — UNC 세션 확립) ──────────────────────────────
def _share_root(path: str) -> str | None:
    """UNC 경로에서 \\\\server\\share 추출. 매핑 드라이브(Z:\\..)·로컬 경로면 None."""
    s = str(path).strip().replace("/", "\\")
    if not s.startswith("\\\\"):
        return None
    parts = [p for p in s.split("\\") if p]
    if len(parts) < 2:
        return None
    return "\\\\" + parts[0] + "\\" + parts[1]


def connect(path: str, user: str, password: str) -> tuple[bool, str]:
    """공유 폴더 접속 확립. 자격증명이 없으면(익명/기존 세션) 성공으로 간주."""
    share = _share_root(path)
    if share is None:
        return True, "매핑 드라이브/로컬 경로 — 별도 접속 확립 불필요(Windows 매핑·자격증명으로 접속 확인)"
    if not user:
        return True, "자격증명 없음 — 익명/기존 세션으로 시도"
    try:
        # 기존 접속 삭제(자격증명 갱신) — 없으면 에러(무시). 같은 서버에 다른 자격증명 충돌(1219) 방지.
        subprocess.run(["net", "use", share, "/delete", "/y"],
                       capture_output=True, text=True, errors="replace", timeout=20)
        r = subprocess.run(["net", "use", share, password or "", f"/user:{user}", "/persistent:no"],
                           capture_output=True, text=True, errors="replace", timeout=20)
        if r.returncode == 0:
            return True, f"접속 확립됨: {share} (사용자: {user})"
        err = " ".join((r.stderr or r.stdout or "").split())
        return False, f"접속 실패(종료 {r.returncode}): {err[:200] or '원인 미상'} — 사용자명·비밀번호·공유 폴더 경로 확인"
    except FileNotFoundError:
        return False, "net 명령을 찾을 수 없음 — Windows 서버에서만 NAS 접속을 확립할 수 있습니다"
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {str(e)[:160]}"


def test_connection(path: str, user: str, password: str) -> dict:
    """주소·자격증명으로 접속 + 쓰기/읽기 검증. **저장하지 않는다.**"""
    path = (path or "").strip()
    if not path:
        return {"ok": False, "detail": "NAS 주소를 입력하세요 — UNC(공유 폴더) 또는 매핑 드라이브 경로"}
    ok, msg = connect(path, user, password)
    if not ok:
        return {"ok": False, "detail": msg}
    t0 = time.time()
    try:
        root = Path(path)
        root.mkdir(parents=True, exist_ok=True)
        tf = root / "_portal_conn_test.tmp"
        payload = "portal-nas-test"
        tf.write_text(payload, encoding="utf-8")
        got = tf.read_text(encoding="utf-8")
        tf.unlink()
        ms = int((time.time() - t0) * 1000)
        if got != payload:
            return {"ok": False, "ms": ms, "detail": "쓰기/읽기 검증 실패 — 공유 폴더 쓰기 권한 확인"}
        return {"ok": True, "ms": ms, "detail": f"연결·쓰기/읽기 정상 — {path}"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "detail": f"{type(e).__name__}: {str(e)[:160]} — 경로·쓰기 권한·네트워크(공유 폴더 존재/접속) 확인"}


# ── 저장소 전환 ──────────────────────────────
def apply() -> dict:
    """저장소 설정 반영 — NAS면 config 오버라이드를 <NAS>/files 로, 아니면 로컬로. DB·시크릿은 항상 로컬.

    시작업(main)과 저장소 설정 변경 시 호출. NAS에 접속 못 하면 **로컬로 폴백**(앱은 정상 동작).
    쓰기 실패 시 자격증명으로 `net use` 접속을 **재확립하고 재시도**한다 — 재부팅 후(persistent:no로
    세션 접속이 사라진 경우)에도 자동 복구되기 위함.
    """
    cfg = get_config()
    if not (cfg["enabled"] and cfg["path"]):
        config._set_storage_override(None, None)
        return {"active": False, "root": "", "error": None}
    root = Path(cfg["path"])

    def _probe():
        root.mkdir(parents=True, exist_ok=True)
        t = root / "_portal_write_test.tmp"
        t.write_text("ok", encoding="utf-8")
        t.unlink()

    err = None
    try:
        _probe()
    except Exception as e:  # noqa: BLE001
        err = e
        creds = _load_creds()
        if creds.get("user"):   # 접속 재확립(자격증명 있을 때만) 후 재시도
            connect(str(root), str(creds.get("user", "")), str(creds.get("password", "")))
            try:
                _probe()
                err = None
            except Exception as e2:  # noqa: BLE001
                err = e2
    if err is not None:
        config._set_storage_override(None, None)
        return {"active": False, "root": str(root),
                "error": f"{type(err).__name__}: {str(err)[:140]} — NAS 접속 확인(서버 켜짐·공유 폴더·자격증명)"}
    try:
        files = root / config.APP_SLUG / "files"
        # 분리 전(Old) 포탈은 슬러그 없이 <루트>/files를 썼다. 슬러그 폴더가 비어 있고
        # 구 폴더에 파일이 있으면 1회 이전해 복사한다(DB의 rel_path는 그대로 유지).
        legacy = root / "files"
        if legacy.is_dir() and any(p.is_file() for p in legacy.rglob("*")) and not any(p.is_file() for p in files.rglob("*")):
            try:
                n = 0
                for f in legacy.rglob("*"):
                    if f.is_file():
                        d = files / f.relative_to(legacy)
                        d.parent.mkdir(parents=True, exist_ok=True)
                        if not d.exists() or d.stat().st_size != f.stat().st_size:
                            shutil.copy2(f, d); n += 1
                print(f"[storage] 분리 전 NAS 파일 {n}개를 {files} 로 이전", flush=True)
            except Exception as e:  # noqa: BLE001 — 이전 실패 시 구 폴더로 폴백
                print(f"[storage] 구 폴더 이전 실패({e}) — 구 폴더 사용", flush=True)
                files = legacy
        files.mkdir(parents=True, exist_ok=True)
        for sub in config.FILES_SUBDIRS:
            (files / sub).mkdir(parents=True, exist_ok=True)
        (files / "exports").mkdir(parents=True, exist_ok=True)
        config._set_storage_override(files, None)
        return {"active": True, "root": str(root), "files": str(files), "error": None}
    except Exception as e:  # noqa: BLE001
        config._set_storage_override(None, None)
        return {"active": False, "root": str(root),
                "error": f"{type(e).__name__}: {str(e)[:140]} — NAS 폴더 생성 실패"}


# ── 기존 파일 이전(로컬 data/files → <NAS>/files) ─────────────────────────
def _copy_tree_verify(src: Path, dst: Path, progress_cb=None) -> tuple[int, int]:
    """src 트리 전체를 dst로 복사(크기 검증·멱등). (복사 수, 스킵 수) 반환."""
    files = [p for p in src.rglob("*") if p.is_file()]
    total = len(files)
    copied = skipped = 0
    for i, p in enumerate(files, 1):
        rel = p.relative_to(src)
        target = dst / rel
        if target.exists() and target.stat().st_size == p.stat().st_size:
            skipped += 1   # 동일 크기 이미 있음 — 재복사 생략(재시도·이어서 하기)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)
            if target.stat().st_size != p.stat().st_size:
                raise IOError(f"복사 검증 실패(크기 불일치): {rel}")
            copied += 1
        if progress_cb:
            progress_cb(i, total)
    return copied, skipped


def start_migration() -> dict:
    """로컬 data/files → <NAS>/files 백그라운드 복사. 완료·검증되면 apply()로 전환. 이미 떠 있으면 현재 상태."""
    with _mig_lock:
        if _mig["running"]:
            return dict(_mig)
        cfg = get_config()
        if not (cfg["enabled"] and cfg["path"]):
            return {"running": False, "error": "NAS 저장소가 켜지지 않았어요"}
        _mig.update({"running": True, "done": 0, "total": 0, "percent": 0,
                     "copied": 0, "skipped": 0, "error": None, "phase": "준비", "finished_at": None})
        threading.Thread(target=_migration_worker, args=(cfg["path"],), daemon=True).start()
        return dict(_mig)


def _migration_worker(nas_path: str) -> None:
    src = config.local_files_dir()
    dst = Path(nas_path) / "files"
    try:
        dst.mkdir(parents=True, exist_ok=True)

        def cb(done: int, total: int) -> None:
            with _mig_lock:
                _mig["done"] = done
                _mig["total"] = total
                _mig["percent"] = int(done * 100 / total) if total else 100
                _mig["phase"] = "복사 중"

        copied, skipped = _copy_tree_verify(src, dst, cb)
        with _mig_lock:
            _mig["copied"] = copied
            _mig["skipped"] = skipped
        # 재정합: 복사 동안 새로 생긴 파일(업로드) 보강 — 새 파일이 없을 때까지(최대 5회).
        for _ in range(5):
            again_c, again_s = _copy_tree_verify(src, dst, cb)
            if again_c == 0:
                break
            with _mig_lock:
                _mig["copied"] += again_c
                _mig["skipped"] += again_s
            time.sleep(0.5)
        # 검증 끝 — 저장소를 NAS로 전환(이 순간부터 새 파일도 NAS에 저장).
        res = apply()
        with _mig_lock:
            _mig["running"] = False
            _mig["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            if res.get("active"):
                _mig["phase"] = "완료"
            else:
                _mig["phase"] = "전환 실패"
                _mig["error"] = res.get("error") or "저장소 전환 실패"
    except Exception as e:  # noqa: BLE001
        with _mig_lock:
            _mig["running"] = False
            _mig["phase"] = "실패"
            _mig["error"] = f"{type(e).__name__}: {str(e)[:200]}"
            _mig["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")