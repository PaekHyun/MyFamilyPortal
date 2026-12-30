"""두 포탈 실행 진입점 (저장소 루트에서 실행).

사용:
    python serve.py                    # Family HTTPS https://<LAN-IP>:8990 (기본)
    python serve.py --edu              # Edu    HTTPS https://<LAN-IP>:8789
    python serve.py --http             # Family HTTP  http://0.0.0.0:8990
    python serve.py --edu --port 9000  # Edu    HTTP  http://0.0.0.0:9000 (기본 HTTPS 끄려면 --http)
    python serve.py https --edu        # 위치 인자 https 도 허용

기본값: --family, HTTPS. 포트 기본값은 각 앱 config(PORTAL_PORT env 가능).
환경변수: PORTAL_HOST / PORTAL_PORT / PORTAL_SSL (앱별로 PORTAL_PORT만 적용됨)
"""
from __future__ import annotations

import argparse
import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
APPS = {"family": "MyFamilyPortal", "edu": "MyBabyEduPortal"}


def main() -> int:
    ap = argparse.ArgumentParser(description="MyFamilyPortal / MyBabyEduPortal 실행")
    ap.add_argument("legacy", nargs="?", default=None,
                    help="하위 호환: 'https'/'ssl'/'lan' 위치 인자")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--family", action="store_true", help="MyFamilyPortal (기본값, 8990)")
    group.add_argument("--edu", action="store_true", help="MyBabyEduPortal (8789)")
    ap.add_argument("--https", action="store_true", help="자체 서명 HTTPS (기본값)")
    ap.add_argument("--http", action="store_true", help="HTTP로 실행 (기본 HTTPS 끄기)")
    ap.add_argument("--port", type=int, default=None, help="포트 오버라이드")
    ap.add_argument("--host", default=None, help="바인딩 주소 오버라이드 (기본 0.0.0.0)")
    args = ap.parse_args()

    app_key = "edu" if args.edu else "family"
    app_dir = os.path.join(_ROOT, APPS[app_key])
    if not os.path.isdir(os.path.join(app_dir, "app")):
        print(f"오류: 앱 폴더를 찾을 수 없습니다: {app_dir}")
        return 1

    https = not args.http  # 기본 HTTPS; --http로만 끈다.
    if https:
        os.environ["PORTAL_SSL"] = "1"
    if args.port:
        os.environ["PORTAL_PORT"] = str(args.port)
    if args.host:
        os.environ["PORTAL_HOST"] = args.host

    # 선택한 앱 폴더를 최우선 모듈 경로로 둔다(다른 app 패키지와 충돌 방지).
    if app_dir in sys.path:
        sys.path.remove(app_dir)
    sys.path.insert(0, app_dir)

    import uvicorn
    from app import config

    if https:
        config.SSL_ENABLED = True
        config.HOST = "0.0.0.0"
        # BASE_URL/OAUTH_REDIRECT는 config import 시점에 http로 굳어 있다 —
        # 그대로 두면 OAuth callback이 http 포트로 보내져 오류가 난다(2026-12-16 수정).
        config.BASE_URL = os.environ.get("PORTAL_BASE_URL", f"https://127.0.0.1:{config.PORT}")
        config.OAUTH_REDIRECT = config.BASE_URL.rstrip("/") + "/api/v1/calendar/oauth/callback"

    ssl_kwargs = {}
    if config.SSL_ENABLED:
        from app import tls

        cert, key = tls.ensure_cert()
        ssl_kwargs = {"ssl_certfile": cert, "ssl_keyfile": key}
        print(f"[{config.APP_SLUG}] HTTPS(자체 서명)")
        print(f"  - 같은 PC : https://127.0.0.1:{config.PORT}")
        for ip in tls.local_ips():
            print(f"  - 폰/태블릿 : https://{ip}:{config.PORT}")
        print(f"  - 인증서   : {cert}")
        print("  - 브라우저 경고가 뜨면 '고급 → 계속'을 누르면 됩니다.")
    else:
        print(f"[{config.APP_SLUG}] HTTP")
        print(f"  - http://{config.HOST}:{config.PORT}")
    print(f"  - OAuth redirect URI: {config.OAUTH_REDIRECT}")

    cfg = uvicorn.Config("app.main:app", host=config.HOST, port=config.PORT,
                         reload=False, timeout_graceful_shutdown=0,
                         timeout_keep_alive=30, **ssl_kwargs)
    uvicorn.Server(cfg).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
