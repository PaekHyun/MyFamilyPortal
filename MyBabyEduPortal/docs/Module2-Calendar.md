# 모듈 2 — 캘린더 (Edu 홈 화면)

> 상태: 구현 완료. Edu 포탈의 홈(`#home`)이 캘린더 화면이다. 백엔드: `app/modules/calendar.py`, `app/gcal.py` · 프론트: `app/static/js/calendar.js`
> 포트: 기본 `0.0.0.0:8789` · 저장소: `<NAS 루트>/MyBabyEduPortal/files` (로컬이면 `data/files/`)

## 1. 범위

- 홈 = 월간 캘린더. 기념일(D-Day) UI는 없다(백엔드 `calendar_key_dates` 테이블은 잔존).
- 구글 캘린더는 `data/secrets/google_calendar.json`의 `calendar_ids.main` 목록(학원 등 지정 캘린더)만 표시한다. Google `calendarList` 전체를 받아오지 않는다.
- 매일 성장 바: 날짜 아래 첫 줄 가로 바. 너비는 과목별 `units × 50%`(1.0 = 셀 너비 절반), 과목별 색은 `progress.js`의 `PALETTE`와 동일하고, 평가가 있는 날은 선명한 색(`vivid()`), 없으면 연한 파스텔.
- 일기 연동(아이/부모 일기장 미러링)은 없다. 동기화는 구글 캘린더 → 로컬 `calendar_events`만 수행한다.

## 2. API

| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| GET | `/api/v1/calendar/events?from&to&calendar` | 일정 조회(취소 제외) |
| GET | `/api/v1/calendar/events/{id}` | 일정 상세 |
| POST | `/api/v1/calendar/events` | 일정 생성(연결 시 구글에도 생성) |
| PATCH | `/api/v1/calendar/events/{id}` | 일정 수정(구글 원본이면 구글도 수정) |
| DELETE | `/api/v1/calendar/events/{id}` | 취소 처리(구글 원본이면 구글도 삭제) |
| GET | `/api/v1/calendar/calendars` | `catalog`(등록 캘린더) + `discovered`(구글 전체) |
| GET | `/api/v1/calendar/status` | 연결 상태 |
| GET | `/api/v1/calendar/oauth/start` · `/oauth/callback` | OAuth(루프백 `https://127.0.0.1:8789/...`) |
| POST | `/api/v1/calendar/sync?calendar=main&full=` | 동기화 |
| GET | `/api/v1/calendar/days?from&to` | 날짜별 성장 바 집계 |

## 3. 동기화 규칙

- `run_sync(calendar="main")`는 `calendar_ids.main` 목록의 모든 캘린더를 동기화한다.
- `singleEvents=true`로 가져와 반복 일정을 인스턴스별 행으로 저장한다.
- 전체 동기화(`full=true` 또는 syncToken 만료 후 재조회) 시, 해당 캘린더의 로컬 `source='google'` 행 중 구글 응답에 없는 행은 `cancelled` 처리한다. 폰에서 한 회차를 수정하면 구글은 예외 인스턴스를 새 id로 내리므로, 이 정리가 없으면 포탈에 2개로 보인다. 증분 동기화에서는 행을 지우지 않는다.
- `source='local'` 행은 동기화가 절대 건드리지 않는다.
- 자동 동기화 루프: 연결된 상태에서는 60초마다 `run_sync` 실행. 미연결 시에는 아무것도 하지 않는다.
- 고아 파일 정리(`cleanup_orphan_files`)는 동기화와 무관하게 삭제됐다. 파일 정리는 사람이 직접 한다.

## 4. 첨부

- `calendar_attachments`에 일정별 첨부 저장. 업로드는 `config.FILES_DIR`(`<저장소 루트>/MyBabyEduPortal/files/calendar/...`)에 쓴다.
- 첨부 백업은 별도 기능이 없다. 파일은 저장소 루트에 그대로 둔다.
