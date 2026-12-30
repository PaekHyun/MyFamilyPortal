# Google 캘린더 연동 체크리스트 (Edu)

> 대상: MyBabyEduPortal (구현: `app/gcal.py` + `app/modules/calendar.py`) · 포트 `8789`
> Family 포탈(8990)과 인증서·토큰·`data/`를 공유하지 않는다. Edu 전용으로 연결한다.

## 1. 자격증명

- [ ] Google Cloud Console에서 OAuth 클라이언트 ID(데스크톱 앱) 발급
- [ ] `data/secrets/google_calendar.json`에 클라이언트 ID/비밀, `calendar_ids.main`에 학원 캘린더 ID(여러 개 가능) 입력
- [ ] 승인된 리다이렉트 URI에 `https://127.0.0.1:8789/api/v1/calendar/oauth/callback` 등록

## 2. 연결

- [ ] `python serve.py --edu` (루트) 또는 Edu 폴더에서 `python serve.py https`로 기동
- [ ] `http://127.0.0.1:8789/api/v1/calendar/oauth/start` 접속 → 동의 → `https://127.0.0.1:8789/...` 콜백으로 돌아옴
- [ ] `http://127.0.0.1:8789/api/v1/calendar/status`에서 연결 확인
- [ ] 홈 캘린더에 `calendar_ids.main` 캘린더의 일정만 표시되는지 확인 (가족 캘린더는 보이면 안 됨)

## 3. 문제 해결

| 증상 | 확인 |
| --- | --- |
| `redirect_uri_mismatch` | 데스크톱 앱 유형인지, 콜백 URI가 `https://127.0.0.1:8789/...`로 등록됐는지 |
| 콜백이 http로 가서 실패 | HTTPS로 기동했는지 (`serve.py https`) |
| 폰에서 인증서 경고 | Edu 자체 서명 인증서를 폰에 별도 신뢰 등록 |
| 일정이 2개로 보임 | 전체 동기화(`POST /api/v1/calendar/sync?full=true`) 한 번 실행 — 구글에 없는 로컬 구글 행이 취소된다 |
