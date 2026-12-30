# Google 캘린더 연동 체크리스트 (집에서 진행)

> 대상: MyFamilyPortal 포털 (구현: `app/gcal.py` + `app/modules/calendar.py`) · 포트 `8990`
> Edu 포탈(8789)과 인증서·토큰·`data/`를 공유하지 않는다. Edu 연동은 `MyBabyEduPortal/docs/GoogleCalendar-Setup.md` 참고.
> ⚠️ **최초 인증과 동기화는 구글 접속이 되는 네트워크(집/미니PC)에서** 해야 합니다. 회사·폐쇄망에서는 `accounts.google.com` 등이 막혀 실패합니다.
> ⚠️ 토큰은 **7일 만료**를 피하려면 OAuth 동의 화면을 **"프로덕션(In production)"으로 게시**하세요.

---

## 0. 준비물 요약
- [ ] Google 계정(캘린더를 쓰는 본인 계정) 1개
- [ ] Google Cloud 프로젝트 + **Google Calendar API** 사용 설정
- [ ] **OAuth 동의 화면** 구성 + **게시(프로덕션)** + 테스트 사용자(미게시 시)
- [ ] **OAuth 클라이언트 ID/보안키** — 유형 **"데스크톱 앱"**
- [ ] 캘린더 **4개**(가족·아이·엄마·아빠) 또는 사용 중인 캘린더의 **ID**
- [ ] `data/secrets/google_calendar.json` (client_id/secret + calendar_ids)
- [ ] (선택) `data/secrets/_cred_key.json` (LLM/STT 키)

---

## 1. Google Cloud 설정
1. [ ] https://console.cloud.google.com → **프로젝트 생성**
2. [ ] **API 및 서비스 → 라이브러리 → "Google Calendar API" → 사용 설정**
3. [ ] **OAuth 동의 화면**:
   - [ ] 사용자 유형: **외부(External)** (개인 계정) 또는 **내부** (Workspace)
   - [ ] 앱 이름/이메일 입력
   - [ ] **범위(Scopes)** 추가: `https://www.googleapis.com/auth/calendar` (읽기만이면 `.../calendar.readonly`)
   - [ ] (미게시 시) **테스트 사용자**에 본인 계정 추가
   - [ ] **게시 상태 → "프로덕션"** 으로 변경 (토큰 7일 만료 방지)
     - 현재 콘솔 경로: **Google Auth Platform → Audience → Publishing status → Publish app** (`console.cloud.google.com/auth/audience`)
     - "앱을 게시하려면 **브랜딩(Branding)** 페이지에서 구성을 완료해야 합니다" 메시지 → **Google Auth Platform → Branding** 에서 **앱 이름**(예: MyFamilyPortal) + **사용자 지원 이메일**(본인 메일) 입력·저장 후 다시 Publish app → "Push to production?" → Confirm (2026-12-16 실측: Testing 상태 확인됨 — 7일 만료가 400 invalid_grant의 원인)
     - 게시 후 재연결 동의 화면에 "구글이 이 앱을 검증하지 않았습니다" 경고 → **고급 → 계속** (개인 사용엔 정상)
4. [ ] **사용자 인증 정보 → OAuth 클라이언트 ID 만들기 → 애플리케이션 유형: 데스크톱 앱**
   - [ ] 발급된 **client_id**, **client_secret** 복사

---

## 2. 캘린더 ID 확인 (명시 지정)
Google 캘린더 웹 → 왼쪽 목록 → 해당 캘린더 **⋮ → 설정 및 공유 → "캘린더 통합"** 에서 **캘린더 ID** 복사.
| 용도 | 캘린더 예 | calendar_ids 키 |
|---|---|---|
| 일정(메인) | 가족 | `main` (기본 `primary` 가능) |
| 아이 일기 | 아이 | `diary_kid` |
| 엄마 일기 | 엄마 | `diary_mom` |
| 아빠 일기 | 아빠 | `diary_dad` |

---

## 3. 설정 파일 채우기
- [ ] `docs/google_calendar.example.json` → **`data/secrets/google_calendar.json`** 으로 **복사**
- [ ] 값을 채운다:
```json
{
  "client_id": "발급받은 client_id.apps.googleusercontent.com",
  "client_secret": "GOCSPX-발급받은_secret",
  "calendar_ids": {
    "main": "가족캘린더ID@group.calendar.google.com",
    "diary_kid": "아이캘린더ID@group.calendar.google.com",
    "diary_mom": "엄마캘린더ID@group.calendar.google.com",
    "diary_dad": "아빠캘린더ID@group.calendar.google.com"
  },
  "scopes": ["https://www.googleapis.com/auth/calendar"],
  "sync_minutes": 10
}
```
> `main` 이 개인 기본 캘린더면 `"primary"` 로 두어도 됩니다.
> 시크릿은 **`data/secrets/` 한 곳에만** 둡니다(**git 제외** — 절대 커밋 금지). 예시 템플릿은 `docs/`에 있습니다.

- [ ] (선택) `data/secrets/_cred_key.json` — LLM/STT 키 (예시는 `_cred_key.example.json`)

---

## 4. 서버 실행
- [ ] `MyFamilyPortal` 폴더에서 실행:
  - `python -m uvicorn app.main:app --host 127.0.0.1 --port 8990` (또는 `run.bat`)
- [ ] 브라우저에서 `http://127.0.0.1:8990` 접속 → 화면 정상 표시

---

## 5. 구글 연결 (최초 1회)
- [ ] 브라우저 주소창에 **`http://127.0.0.1:8990/api/v1/calendar/oauth/start`** 접속
- [ ] Google 로그인 → **권한 동의(허용)**
- [ ] 자동으로 콜백 처리 → 토큰이 **`data/secrets/google_token.json`** 에 저장됨
- [ ] 상태 확인: **`http://127.0.0.1:8990/api/v1/calendar/status`**
  - [ ] `"configured": true` (설정 파일 읽힘)
  - [ ] `"connected": true` (토큰 유효)

> 🔎 `oauth/start` 가 400 → `client_id/client_secret 미설정` (3단계 확인)
> 🔎 `calendars`/`sync` 가 "미인증" → 아직 5단계(동의) 전

---

## 6. 동기화 · 확인
- [ ] 캘린더 목록 자동 조회: `GET /api/v1/calendar/calendars` (연결 확인용)
- [ ] 동기화 실행: `POST /api/v1/calendar/sync?calendar=main`
- [ ] 다시 `GET /api/v1/calendar/events` → 구글 일정이 로컬 DB로 들어왔는지 확인
- [ ] 포털 **캘린더** 탭에서 일정이 달력에 표시되는지 확인

---

## 7. 자주 막히는 곳 (문제 해결)
| 증상 | 원인 / 조치 |
|---|---|
| `oauth/start` 400 "client_id/client_secret" | `data/secrets/google_calendar.json` 미작성 또는 오타 |
| `sync`/`calendars` "미인증" | 5단계 OAuth 미수행 → `/oauth/start` 먼저 |
| 로그인이 안 됨 / 연결 끊김(회사망) | 회사·폐쇄망에서 구글 도메인 차단 → **집/허용망**에서 진행 |
| 며칠 뒤 연결이 풀림 | 동의 화면 **테스트** 상태(토큰 7일 만료) → **프로덕션 게시**. 즉석 복구는 캘린더 화면 배너의 **🔄 구글 재연결(새 창)** 버튼 |
| 배너 "구글 재인증이 필요합니다 — 리프레시 토큰이 만료…(invalid_grant)" | **🔄 구글 재연결(새 창)** → 동의 → '✅ 연결 완료' 후 포털에서 "🔄 구글 동기화". 재발 방지: 동의 화면 **프로덕션 게시**(위 row) |
| `redirect_uri_mismatch` | 클라이언트 유형이 **데스크톱 앱**인지 확인(웹 앱이면 루프백 불가). serve.py https 모드 수정(2026-12-16) 후 redirect가 `https://127.0.0.1:8990/...`로 바뀌었으므로, 콘솔의 **승인된 리다이렉트 URI**에 `https://127.0.0.1:8990/api/v1/calendar/oauth/callback` 등록 추가 필요 |
| 재연결 동의 후 "페이지가 작동하지 않습니다 / 127.0.0.1에서 전송한 데이터가 없습니다" | callback 주소가 **http**인데 서버가 **HTTPS 전용**(구 serve.py 버그 — redirect URI가 import 시점에 http로 고정) → 수정: serve.py https 모드가 `https://127.0.0.1:8990/...`로 재계산 + 기동 시 redirect URI 출력.**응급**: `python serve.py`(HTTP)로 기동 → `http://127.0.0.1:8990/api/v1/calendar/oauth/start` 재연결 → "✅ 연결 완료" 확인 후 `python serve.py https`로 복귀 |
| 일정이 안 보임 | 동기화 후 **캘린더 탭 새로고침**(캐시면 F5) |
| 마이크(음성 일기) 안 됨 | 미리보기 창은 차단 → **`http://127.0.0.1:8990` 직접** 열고 허용 |

---

## 8. 관련 엔드포인트 (요약)
| 기능 | 메서드/경로 |
|---|---|
| OAuth 시작(동의 화면으로) | `GET /api/v1/calendar/oauth/start` |
| OAuth 콜백(자동) | `GET /api/v1/calendar/oauth/callback` |
| 연결 상태 | `GET /api/v1/calendar/status` |
| 캘린더 목록(자동 발견) | `GET /api/v1/calendar/calendars` |
| 증분 동기화 | `POST /api/v1/calendar/sync?calendar=main` |
| 일정 조회 | `GET /api/v1/calendar/events?from=&to=` |

---

## 9. 참고
- 구현: `app/gcal.py`(OAuth/토큰/동기화), `app/modules/calendar.py`(엔드포인트)
- 설계 문서: [Module2-Calendar.md](Module2-Calendar.md) §4(연동)·§5(동기화)
- **미구현(추후)**: 토큰 암호화 저장, 자동 주기 동기화 스케줄러, 첨부 `attach:` 자동 기록, 프론트 "구글 연결/동기화" 버튼
