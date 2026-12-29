"""MyFamilyPortal 포털 서버 진입점.

실행:  python -m app.main   (또는  uvicorn app.main:app --host 127.0.0.1 --port 8788)

LAN 전용(roadmap §3). 외부 노출 없음.
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from . import __version__, config, db, storage
from .favicon import router as favicon_router
from .modules import album, board, calendar, contest, diary_kid, diary_parents, english, home, notes, progress, search, settings, trips

# .js MIME 보정: Windows에서는 mimetypes가 레지스트리 때문에 .js를 text/plain으로
# 잡기도 하는데, 브라우저는 JavaScript가 아닌 MIME의 스크립트/ES 모듈을 실행을 차단한다.
import mimetypes
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")

app = FastAPI(title="MyFamilyPortal", version=__version__)

# DB 초기화(멱등)
db.migrate()

# NAS 저장소 반영(첨부 파일만 — DB·시크릿·인증서는 로컬). 켜져 있고 접속 가능하면 <NAS>/files로,
# 접속 불가하면 로컬로 폴백한다(앱은 항상 정상 동작). 설정 변경 시에는 저장소 탭 엔드포인트가 apply()한다.
_storage_state = storage.apply()
if _storage_state.get("active"):
    print(f"[storage] NAS 저장소 활성: {_storage_state.get('files')}")
elif _storage_state.get("error"):
    print(f"[storage] NAS 접속 실패 → 로컬 저장: {_storage_state.get('error')}")

# 모듈 라우터
for r in (home, calendar, diary_kid, diary_parents, progress, english, board, notes, search, album, trips, settings, contest):
    app.include_router(r.router)

# 파비콘(브라우저 자동 요청 404 방지)
app.include_router(favicon_router)


# 프론트 JS/CSS/HTML은 항상 재검증(no-cache) — 브라우저가 낡은 ES 모듈을 붙잡지 않게 한다.
# main.js?v=N 버스트는 import되는 모듈(./settings.js 등) 캐시를 못 잡아서, 낡은 저장 로직이
# 남으면 "설정이 안 반영됨"류 문제가 재발한다. no-cache = 변경 시에만 새 본문(304 재검증), LAN에선 무해.
@app.middleware("http")
async def _fresh_frontend(request, call_next):
    response = await call_next(request)
    ct = response.headers.get("content-type", "")
    if ct.startswith(("text/javascript", "text/css", "text/html")):
        response.headers["Cache-Control"] = "no-cache"
    return response


# ── 주기 자동 동기화(구글 → 로컬) ──────────────────
# 서버가 켜져 있는 동안 background task 가 sync_minutes(기본 10분)마다 동기화한다.
_sync_task = None


async def _auto_sync_loop():
    import asyncio as _asyncio
    while True:
        try:
            from . import gcal
            from .modules import calendar as cal_mod
            cfg = gcal.load_config()
            minutes = int(cfg.get("sync_minutes", 10) or 0)
            if minutes <= 0:
                await _asyncio.sleep(60)
                continue
            if not gcal.is_connected():
                # 구글 미연결: 자동 동기화는 생략 — 고아 파일 정리(B안)만 60초 주기로 돈다
                try:
                    await _asyncio.to_thread(cal_mod.cleanup_orphan_files)
                except Exception:
                    pass
                await _asyncio.sleep(60)
                continue
            await _asyncio.sleep(minutes * 60)
            if gcal.is_connected():
                await _asyncio.to_thread(cal_mod.run_sync, "main", False)
                # 아직 구글에 없는 일기(백그라운드 미러 실패·기존 데이터)를 재시도
                try:
                    from .modules import diary_kid as _dk, diary_parents as _dp
                    await _asyncio.to_thread(_dk.remirror_pending)
                    await _asyncio.to_thread(_dp.remirror_pending)
                    # 구글에서 수정/삭제된 일기를 포털에 반영(역방향)
                    await _asyncio.to_thread(_dk.pull_edits)
                    await _asyncio.to_thread(_dp.pull_edits)
                except Exception:  # noqa: BLE001
                    pass
        except Exception:  # noqa: BLE001
            await _asyncio.sleep(60)


@app.on_event("startup")
async def _start_auto_sync():
    global _sync_task
    import asyncio as _asyncio
    if _sync_task is None:
        _sync_task = _asyncio.create_task(_auto_sync_loop())


@app.on_event("shutdown")
async def _stop_auto_sync():
    global _sync_task
    if _sync_task is not None:
        _sync_task.cancel()
        _sync_task = None


@app.on_event("startup")
async def _install_quiet_loop():
    """Windows asyncio가 클라이언트 끊김(ConnectionReset)을 예외로 로깅하는 소음을 막는다."""
    import asyncio

    def _quiet(loop, context):
        exc = context.get("exception")
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        loop.default_exception_handler(context)

    asyncio.get_running_loop().set_exception_handler(_quiet)


# 종료 시 uvicorn이 내는 'timeout graceful shutdown exceeded' 소음 제거
import logging as _logging


class _NoGracefulNoise(_logging.Filter):
    def filter(self, record):
        msg = record.getMessage()
        return "timeout graceful shutdown exceeded" not in msg and "running task(s)" not in msg


_logging.getLogger("uvicorn.error").addFilter(_NoGracefulNoise())


@app.on_event("startup")
async def _warmup_ocr():
    """PaddleOCR 엔진·모델을 시작 시 백그라운드로 1회 미리 로드한다.

    - 첫 업로드가 느리지 않고, 모델 캐시 로그도 시작 시 한 번만 나온다(이후 재로딩 없음).
    - Paddle 미설치면 조용히 건너뛴다.
    """
    import threading

    def _warm():
        try:
            from . import ocr
            if ocr.available():
                ocr._get_engine("en")
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=_warm, daemon=True).start()


@app.on_event("startup")
async def _heal_bad_crops_bg():
    """무검증 크롭 시절의 불량 산물(모자이크처럼 보이는 cropped)을 백그라운드로 1회 제거. 원본·썸네일 보존."""
    import threading

    def _run():
        try:
            from .modules import diary_kid
            n0 = diary_kid.backfill_media_group_ids()
            n = diary_kid.heal_bad_crops()
            if n0 or n:
                print(f"[kid] group_id 백필 {n0}행, 불량 cropped 산물 {n}건 제거(원본 보존)", flush=True)
        except Exception:  # noqa: BLE001
            pass

        def _dur():
            try:
                from .modules import english
                nd = english.backfill_attempt_durations()
                if nd:
                    print(f"[english] 녹음 duration_sec 백필 {nd}행", flush=True)
            except Exception:  # noqa: BLE001
                pass

        _dur()

    threading.Thread(target=_run, daemon=True).start()


@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__}


@app.get("/api/v1/tls/cert")
def download_cert():
    """자체 서명 인증서를 내려준다(폰·태블릿에 설치해 경고 없애기)."""
    cert = config.CERTS_DIR / "server.crt"
    if not cert.exists():
        return Response(content="HTTPS 인증서가 아직 없습니다. python serve.py https 로 실행하세요.",
                        status_code=404, media_type="text/plain; charset=utf-8")
    data = cert.read_bytes()
    return Response(content=data, media_type="application/x-x509-ca-cert",
                    headers={"Content-Length": str(len(data)),
                             "Content-Disposition": 'attachment; filename="myfamilyportal.crt"'})


@app.get("/")
def index():
    html = (config.STATIC_DIR / "index.html").read_bytes()
    return Response(content=html, media_type="text/html; charset=utf-8",
                    headers={"Content-Length": str(len(html))})


# 정적 자원(프론트). 루트 마운트는 API보다 뒤에 둔다.
if config.STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")


if __name__ == "__main__":
    import uvicorn

    # PORTAL_SSL=1 이면 자체 서명 인증서로 HTTPS 기동(모바일 마이크·HTTPS-First 대응).
    ssl_kwargs = {}
    if config.SSL_ENABLED:
        from . import tls
        cert, key = tls.ensure_cert()
        ssl_kwargs = {"ssl_certfile": cert, "ssl_keyfile": key}
        print(f"🔒 HTTPS(자체 서명) — https://<LAN-IP>:{config.PORT}  (인증서: {cert})")

    # Ctrl+C 종료 시 'shutting down'에서 멈추지 않도록 유예 0.
    cfg = uvicorn.Config("app.main:app", host=config.HOST, port=config.PORT,
                         reload=False, timeout_graceful_shutdown=0, **ssl_kwargs)
    uvicorn.Server(cfg).run()
