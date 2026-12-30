"""MyFamilyPortal 실행 스크립트 — python serve.py

기본은 HTTP, PORTAL_SSL=1 이면 자체 서명 HTTPS(모바일 마이크·HTTPS-First 대응).

사용(저장소 루트에서):
    python serve.py                 # HTTP  http://0.0.0.0:8990 (LAN 전체)
    python serve.py https           # HTTPS https://<LAN-IP>:8990  (0.0.0.0 바인딩)
    set PORTAL_SSL=1 & python serve.py   (Windows)

환경변수: PORTAL_HOST / PORTAL_PORT / PORTAL_SSL
"""
from __future__ import annotations

import os
import sys

# 이 파일이 있는 폴더(저장소 루트)를 최우선 모듈 경로로 둔다.
# (다른 곳에 동일 이름의 'app' 패키지가 있어도 우리 app을 쓰도록 함)
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE in sys.path:
    sys.path.remove(_HERE)
sys.path.insert(0, _HERE)

import uvicorn

from app import config

# 인자로 https 주면 켠다.
HTTPS = (len(sys.argv) > 1 and sys.argv[1].lower() in ("https", "ssl")) \
    or (len(sys.argv) > 1 and sys.argv[1].lower() in ("lan",))

# https/lan 이면 SSL 켜고 LAN 바인딩.
if len(sys.argv) > 1 and sys.argv[1].lower() in ("https", "ssl", "lan"):
    config.SSL_ENABLED = True
    config.HOST = "0.0.0.0"
    # BASE_URL/OAUTH_REDIRECT는 config import 시점에 http://127.0.0.1로 굳어 있다 —
    # 그대로 두면 OAuth callback이 http 포트로 보내져(서버는 HTTPS 전용)
    # "페이지가 작동하지 않습니다 / 전송한 데이터가 없습니다" 오류가 난다(2026-12-16 수정).
    # redirect 대상 = 같은 PC(127.0.0.1). PORTAL_BASE_URL env가 있으면 우선.
    config.BASE_URL = os.environ.get("PORTAL_BASE_URL", f"https://127.0.0.1:{config.PORT}")
    config.OAUTH_REDIRECT = config.BASE_URL.rstrip("/") + "/api/v1/calendar/oauth/callback"

ssl_kwargs = {}
if config.SSL_ENABLED:
    from app import tls

    cert, key = tls.ensure_cert()
    ssl_kwargs = {"ssl_certfile": cert, "ssl_keyfile": key}
    print(f"[MyFamilyPortal] HTTPS(자체 서명)")
    print(f"  - 같은 PC : https://127.0.0.1:{config.PORT}")
    for ip in tls.local_ips():
        print(f"  - 폰/태블릿 : https://{ip}:{config.PORT}")
    print(f"  - 인증서   : {cert}")
    print("  - 브라우저 경고가 뜨면 '고급 → 계속'을 누르면 됩니다.")
else:
    print("[MyFamilyPortal] HTTP")
    print(f"  - http://{config.HOST}:{config.PORT}")
print(f"  - OAuth redirect URI: {config.OAUTH_REDIRECT}")

if __name__ == "__main__":
    # Ctrl+C 로 종료할 때 SSE 등 열린 연결 때문에 'shutting down'에서 멈추지 않도록
    # 종료 유예를 0으로 둔다(keep-alive 연결도 즉시 정리).
    cfg = uvicorn.Config("app.main:app", host=config.HOST, port=config.PORT,
                         reload=False, timeout_graceful_shutdown=0,
                         # 기본 5초면 모바일이 잠시 쉬었다가 요청하면 브라우저가 죽은
                         # keep-alive 소켓을 재사용해 'failed to fetch'가 난다 — 30초로 연장.
                         timeout_keep_alive=30, **ssl_kwargs)
    uvicorn.Server(cfg).run()