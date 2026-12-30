# 모듈 2 — Calendar (구글 캘린더 연동 + 첨부) 개발 명세

> 분리 후 상태(2026-12-30): Family 포탈 전용(포트 8990). 고아 파일 자동 정리(`cleanup_orphan_files`)는 **제거됨** — 참조 행 없는 DB가 공유 NAS 파일을 삭제할 수 있어 동기화와 분리됐다. 전체 동기화 시 구글에 없는 로컬 구글 행은 `cancelled` 처리한다.

> 출처: [roadmap.md](roadmap.md) §2.2 · §3 · §7 을 기준으로 작성한 **개발 상세 문서**.
> 상태: 초안 (2026-12-07)
> 선행: P0(서버 골격 + `data/portal.db` 초기화)
> 관련 실행 단계: **P1**(읽기 연동), **P2**(첨부 보강)

---

## 1. 목표와 핵심 원칙

- 구글 캘린더를 **대체하지 않고 활용**한다. 기존 습관(구글에서 일정 관리)을 유지한다.
- 구글 캘린더의 약점인 **파일 첨부**를 포털이 보강한다. (로컬 백업·고아 파일 자동 정리는 분리 후 제거됨)
  - 구글에는 **텍스트만** 기록하고, **파일(사진·문서)은 로컬에 저장**한다.
- 로드맵 전역 원칙을 따른다(roadmap §7):
  1. **파일이 진실의 원천** — 인덱스/캐시는 재생성 가능.
  2. **아무것도 잃어버리지 않는다** — 삭제는 휴지통, 변경 이력 보존.
  3. **리소스당 기록자는 하나** — 캘린더 데이터의 쓰기는 **단일 서비스 계층**을 통과.
  4. **바이트/한국어 안전** — 텍스트는 UTF-8, 이름 비교는 NFC.
  5. **환경 의존 값은 저장소에 두지 않는다** — 비밀값은 `secrets/`(git 제외).

---

## 2. 범위 (Scope)

| 포함 | 제외(현재) |
| --- | --- |
| 구글 캘린더 **읽기** 연동(일정 표시) | 구글 캘린더를 완전히 대체하는 자체 캘린더 엔진 |
| **주기적 동기화**(증분), **충돌 시 구글 우선** | 다중 사용자/멀티테넌트, 외부 공개 |
| 포털에서 일정 **추가/수정/삭제**(쓰기) | 구글 캘린더 웹 UI의 모든 기능(초대/회의실 등) |
| 로컬 **첨부 파일** 매핑·저장·백업 | 외부 서비스(드라이브 등)로의 첨부 업로드 |
| **첨부 자동화**: 업로드 시 구글 메모에 `attach:` 토큰 자동 기록(**P2 · 옵션, 기본 OFF** — §7.1.1) | — |
| 캘린더 텍스트 **로컬 백업**(DB) | — |

---

## 3. 아키텍처 개요

```
[브라우저: 포털 프론트 (모듈 1 홈 화면 포함)]
        │  REST (LAN, HTTP)
        ▼
[포털 서버 (FastAPI)]  ── 라우터: /api/v1/calendar/*
        │
        ├─ CalendarService (도메인 로직·동기화 오케스트레이션)
        │     ├─ GoogleCalendarClient  ──(HTTPS)──▶ Google Calendar API
        │     ├─ SyncEngine (증분 동기화 + 충돌 정책)
        │     ├─ AttachmentService (첨부 파일 ↔ 이벤트 매핑)
        │     └─ TokenStore (OAuth 토큰 암호화 저장)
        │
        └─ DB: data/portal.db (SQLite, 테이블 접두어 calendar_*)
           파일: data/files/calendar/<calendarId>/<eventId>/
```

- **언어/스택(제안)**: 참조 프로젝트 `../../../snap2read_v2`와 동일 계열인 **Python + FastAPI + Uvicorn**.
  - 이유: 기존 프로젝트와 자원(OCR/TTS 등)을 공유하기 쉽고, 로컬 서버 운용 경험이 이미 있음.
  - 확정 아님 — roadmap에 스택 미명시이므로 **P0에서 확정** 필요(§15 열린 질문).
- **DB**: 단일 SQLite `data/portal.db`. 캘린더 관련 테이블은 `calendar_` 접두어.
- **접속**: LAN 전용(roadmap §3). 외부 노출 없음. Google API 호출은 **서버(미니PC)에서만** 수행.

---

## 4. Google Calendar 연동

### 4.1 인증 방식 — OAuth 2.0 "사용자 1회 로그인"
- **서비스 계정 아님**. 사용자가 **1회** 브라우저로 동의하면, 이후 서버가 토큰으로 자동 접근.
- Google Cloud Console에서 **OAuth 2.0 클라이언트(ID: 데스크톱/웹)** 발급.
  - 포털은 로컬 서버(`http://localhost:<port>`)로 콜백을 받는다. 리다이렉트 URI 예: `https://127.0.0.1:8990/api/v1/calendar/oauth/callback`.
- 인증 파라미터:
  - `access_type=offline` (refresh_token 발급 위함)
  - `prompt=consent` (최초 1회 동의 강제)
  - `include_granted_scopes=true` (증분 권한)
- **scope(최소 권한 우선)**:
  - 읽기 전용 단계: `https://www.googleapis.com/auth/calendar.readonly`
  - 쓰기 필요 시: `https://www.googleapis.com/auth/calendar.events`
  - → **P1은 readonly**, **P2에서 events로 확장**.
- 라이브러리(제안): `google-auth`, `google-auth-oauthlib`, `google-api-python-client`.
- 토큰 저장: `calendar_accounts` 테이블에 **암호화하여** 저장(refresh_token). 평문 금지.
  - 암호화 키: `secrets/` 하위(예: `secrets/token.key`), **git 제외**.
  - 스코프 최소화·토큰 폐기(disconnect) 지원.

### 4.2 토큰 수명/갱신
- access_token은 만료(보통 1시간) → refresh_token으로 자동 갱신.
- `invalid_grant`(refresh_token 만료/철회) → 상태를 `needs_reauth`로 두고 **재로그인 안내**를 홈 화면에 표시.

---

## 5. 동기화 설계

### 5.1 방식 — 주기적 + 증분(incremental)
- **주기적**: 서버 스케줄러(예: APScheduler / asyncio task)로 N분마다 동기화.
  - 기본 주기 **후보**: 5~15분(확정 필요, §15). 홈 화면 표시는 짧게, 백그라운드 동기화는 길게 분리 가능.
- **증분 동기화(incremental sync)**: Google `events.list`의 **`syncToken`** 사용.
  - 최초: `timeMin`(예: 1년 전)부터 전체 조회 → `nextSyncToken` 저장.
  - 이후: 저장한 `syncToken`으로 변경분만 조회.
  - **`410 Gone`** 응답 = syncToken 무효 → **전체 재동기화** 후 토큰 재저장.
- 다중 캘린더: `calendarId`별로 sync 상태를 개별 관리(`primary` + 구독 캘린더).
- 삭제/취소 이벤트: `status == "cancelled"` 로 내려오면 로컬에서도 취소 반영(로우 삭제 대신 상태 `cancelled`로 이력 보존).

> 향후 확장(현재 제외): **push 알림**(`events.watch` + 채널)로 실시간 동기화. 로드맵은 "주기적"이므로 폴링 우선.

### 5.5 반복 일정(RRULE) 처리 — **조회 시 확장 + 캐시 (확정)**
- Google 반복 이벤트의 `recurrence`(RRULE)는 **원본 그대로 `calendar_events.recurrence_json`에 저장**한다(전개하지 않음).
- 화면/조회를 위해 **요청한 기간(`from`~`to`)만큼 인스턴스로 확장 계산**하여 보여준다.
  - 확장 결과는 **캐시**(예: 메모리 LRU/`calendar_expansions`)로 두고, 원본 수정 시 무효화한다. 예외(`EXDATE`, `RECURRENCE-ID`)를 확장 단계에 반영한다.
- 장점: 저장소 비증가(무한 반복도 원본 1행), 구글과 정합 유지. 단점: 조회 시 계산 비용 → 캐시로 상쇄.
- **수정 범위**(P2): 단일 인스턴스 / 이후 전체 / 전체 시리즈(Google 규칙) 중 선택을 사용자에게 묻고 해당 API 호출.

### 5.2 충돌 정책 — **구글 우선(Google wins)**
- 동일 이벤트를 양쪽에서 수정한 경우 **구글 값을 신뢰**하고 로컬을 갱신.
- 판단 기준: `updated`(구글 수정시각) / `etag` / `sequence` 비교.
  - 로컬 편집이 아직 push되지 않았고 구글에서 더 최근에 바뀌었다면 → **구글 덮어씀**, 로컬 편집은 폐기(로그 남김).
- **충돌 로그(확정)**: 구글 우선으로 로컬 편집이 폐기될 때마다 `calendar_sync_log`(§6.6)에 `(event_id, 구글값, 로컬값, 시각)` 를 기록한다. 사용자는 §9의 "무엇이 바뀌었나" 링크로 확인 → 데이터 유실 불안 해소.

### 5.3 쓰기 규칙 — "수정 전 먼저 동기화"
로드맵 규칙(roadmap §2.2): 포털에서 일정을 **추가/수정/삭제하기 전에 반드시 먼저 동기화**한다.
- 서버 시퀀스(추가 예시):
  1. `POST /api/v1/calendar/events` 수신
  2. **먼저 `sync()` 실행**(해당 캘린더) — 로컬이 최신임을 보장
  3. Google `events.insert` 호출
  4. 응답 반영(로컬 `calendar_events` upsert), syncToken 갱신
- 수정/삭제도 동일: **sync → Google 호출 → 로컬 반영**.
- 실패 시: 로컬은 바꾸지 않고 오류 반환(부분 반영 금지). 재시도 큐는 §5.4.

### 5.4 실패/재시도
- Google 호출 실패(네트워크/5xx/429): **지수 백오프** 재시도(예: 1s → 2s → 4s …, 최대 3~5회).
- `429` / quota 초과: `Retry-After` 존중, 동기화 주기 일시 확대.
- 동기화 실패는 **사용자 데이터 유실이 아니므로** 롤백 불필요 — 다음 주기에 회복.
- 모든 동기화는 **단일 큐**로 직렬화(원칙 3: 리소스당 기록자 하나).

---

## 6. 데이터 모델 (SQLite)

> 모든 텍스트/메타는 DB(roadmap §2 데이터 원칙). 실제 파일(첨부)은 `data/files/`에 저장하고 경로만 DB에 기록.

### 6.1 `calendar_accounts` — OAuth 계정/토큰
| 컬럼 | 타입 | 설명 |
| --- | --- | --- |
| id | INTEGER PK | |
| email | TEXT | 구글 계정 이메일 |
| refresh_token_enc | BLOB/TEXT | 암호화된 refresh token |
| access_token_enc | BLOB/TEXT | 암호화된 access token(선택 캐시) |
| token_expiry | TEXT | access token 만료시각(ISO) |
| scope | TEXT | 부여된 scope |
| status | TEXT | `active` / `needs_reauth` |
| created_at / updated_at | TEXT | ISO8601 |

### 6.2 `calendar_list` — 캘린더(구독) 목록
| 컬럼 | 타입 | 설명 |
| --- | --- | --- |
| calendar_id | TEXT PK | `primary` 또는 구글 calendarId |
| summary | TEXT | 표시 이름 |
| time_zone | TEXT | |
| selected | INTEGER | 포털에서 표시할지(0/1) |
| sync_token | TEXT | 증분 동기화 토큰 |
| last_sync_at | TEXT | 마지막 동기화 시각 |
| last_full_sync_at | TEXT | 마지막 전체 동기화 시각 |

### 6.3 `calendar_events` — 일정
| 컬럼 | 타입 | 설명 |
| --- | --- | --- |
| id | TEXT PK | 구글 event id |
| calendar_id | TEXT | FK |
| summary | TEXT | 제목 |
| description | TEXT | 메모(첨부 토큰 포함 가능) |
| location | TEXT | |
| start_at | TEXT | 시작(RFC3339). 종일이면 날짜 |
| end_at | TEXT | 종료 |
| is_all_day | INTEGER | 0/1 |
| status | TEXT | `confirmed`/`tentative`/`cancelled` |
| organizer | TEXT | |
| attendees_json | TEXT | 참석자(선택) |
| recurrence_json | TEXT | 반복 규칙(원본 RRULE) |
| expanded_from | TEXT | 반복 인스턴스 캐시일 때 원본 event id(선택) |
| updated_google | TEXT | 구글 updated |
| etag | TEXT | |
| sequence | INTEGER | |
| html_link | TEXT | 구글 웹 링크 |
| raw_json | TEXT | 원본(디버깅/누락 필드 보존) |
| local_dirty | INTEGER | 로컬 미반영 편집 여부(0/1) |
| synced_at | TEXT | |

- 인덱스: `(calendar_id, start_at)`, `(status)`.

### 6.4 `calendar_attachments` — 첨부(파일)
| 컬럼 | 타입 | 설명 |
| --- | --- | --- |
| id | INTEGER PK | |
| event_id | TEXT | FK → calendar_events.id |
| file_name | TEXT | 원본 파일명(NFC) |
| rel_path | TEXT | `data/files/calendar/<calendarId>/<eventId>/<file>` 상대경로 |
| mime | TEXT | |
| size | INTEGER | |
| sha256 | TEXT | 무결성/중복 |
| created_at | TEXT | |

### 6.5 `calendar_outbox` — 쓰기 재시도 큐(선택)
| 컬럼 | 타입 | 설명 |
| --- | --- | --- |
| id | INTEGER PK | |
| op | TEXT | `insert`/`update`/`delete` |
| event_id | TEXT | |
| payload_json | TEXT | |
| attempts | INTEGER | |
| last_error | TEXT | |
| created_at | TEXT | |

### 6.6 `calendar_sync_log` — 동기화/충돌 로그
| 컬럼 | 타입 | 설명 |
| --- | --- | --- |
| id | INTEGER PK | |
| event_id | TEXT | 대상 이벤트 |
| kind | TEXT | `conflict`(구글 우선 덮어씀) / `apply`(반영) / `cancel` |
| google_updated | TEXT | 구글 updated 시각 |
| local_snapshot_json | TEXT | 덮어쓰기 전 로컬 값(스냅샷) |
| applied | INTEGER | 로컬 반영 여부(0/1) |
| at | TEXT | 기록 시각(ISO) |

- 인덱스: `(event_id, at)`.

### 6.7 `calendar_key_dates` — 기념일/중요일 (모듈 1 알림 소스)
| 컬럼 | 타입 | 설명 |
| --- | --- | --- |
| id | INTEGER PK | |
| label | TEXT | 예: 결혼기념일, 아이 생일 |
| date | TEXT | 기준일(YYYY-MM-DD) |
| recurring | INTEGER | 매년 반복(0/1) |
| person | TEXT | 대상(선택) |
| created_at / updated_at | TEXT | |

> 중요일의 **정의/저장은 모듈 2**(이 테이블 + §8 API), **표시(전날 알림 배너)는 모듈 1 홈 화면**. 모듈 4(Flashback)·모듈 9(추천검색)은 같은 데이터를 소비만 한다.

> DDL은 마이그레이션 도구(예: 경량 `schema_version` 테이블 + 순차 SQL)로 관리. 최신 버전에서 `CREATE TABLE IF NOT EXISTS`.

---

## 7. 첨부 보강 설계 (핵심)

구글 캘린더에는 **텍스트만** 두고, 파일은 로컬에 저장한다.

### 7.1 매핑 방식 — `attach:` 토큰
- 일정의 description(또는 사용자 규약 위치)에 아래 토큰을 남긴다:
  ```
  attach: diary-photo-2026-12-01.jpg
  ```
- 포털이 이 토큰을 파싱하여 `calendar_attachments`와 연결.
- 토큰이 없어도 포털에서 직접 업로드한 첨부는 `event_id`로 연결(토큰은 구글→로컬 역매핑용).

### 7.1.1 첨부 자동화 — 업로드 시 토큰 자동 기록 (P2 · 옵션, 기본 OFF)
- **개요**: 포털에서 첨부를 업로드하면 서버가 해당 이벤트의 구글 `description`에 `attach:<파일명>` 토큰을 **자동 추가**한다(수동 입력 제거).
- **전제**: 구글 쓰기 scope(`calendar.events`) 필요 → **P2 범위**.
- **동작 순서**:
  1. (업로드) 파일을 `data/files/calendar/...`에 저장 → `calendar_attachments` 기록.
  2. (토큰) `attach:<파일명>` 문자열이 없으면 description 끝에 추가(있는 줄바꿈/텍스트 유지).
  3. (반영) Google `events.patch`로 description 갱신 → 응답 반영(로컬 upsert), syncToken 유지.
- **규칙**:
  - 기존 메모 텍스트를 보존한다(덮어쓰기 금지, 토큰만 append).
  - 같은 파일 토큰은 **중복 기록 금지**(존재 검사).
  - 설정 옵션으로 켜고 끈다. **기본값 OFF**(파일명이 구글에 기록되는 민감정보 노출 회피).
- **표시 처리**: 토큰 줄은 포털에서 **메모 표시 시 숨김/제거**(사용자는 실제 메모만 봄).
- **실패 처리**: 토큰 기록 실패 시 **로컬 첨부는 그대로 유지**, 토큰 기록만 outbox(§6.5)로 재시도. 데이터 유실 없음.
- **대안(자동화 미사용)**: 사용자가 구글 메모에 수동 입력(§7.1).

### 7.2 저장 경로
```
data/files/calendar/<calendarId>/<eventId>/<원본파일명>
```
- 파일명은 NFC 정규화, 경로 이탈(`..`) 차단.
- 허용 MIME 화이트리스트(이미지/PDF/문서), 최대 크기 제한.
- 업로드 시 **썸네일 생성**(roadmap §3 이미지 파이프라인) → 홈 화면/모바일 표시용.

### 7.3 백업
- `data/` 전체가 NAS로 백업 대상(roadmap §3). 첨부도 자동 포함.
- 이벤트 삭제 시 첨부는 **즉시 삭제하지 않고 휴지통 이동**(원칙 2), N일 후 정리(정책 확정 필요).

---

## 8. 백엔드 API 명세

> 기본 프리픽스 `/api/v1/calendar`. 응답 JSON, 오류는 `{ "error": { "code", "message" } }`.

### 8.1 인증/상태
| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| GET | `/oauth/start` | Google 동의 화면으로 리다이렉트(URL 반환) |
| GET | `/oauth/callback` | 콜백 수신 → 토큰 저장 → 성공 페이지 |
| POST | `/oauth/disconnect` | 토큰 폐기 + `calendar_accounts` 정리 |
| GET | `/status` | 인증 상태, 마지막 동기화 시각, 다음 동기화 예정 |

### 8.2 동기화
| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| POST | `/sync` | 수동 1회 동기화(전체/증분 자동 판단). 응답: 변경 건수 |
| GET | `/sync/history` | 최근 동기화/충돌 로그(`calendar_sync_log`, §6.6) |
| GET | `/key-dates` · POST · DELETE | 기념일/중요일 관리(§6.7) — 모듈 1 알림 소스 |

### 8.3 일정 조회
| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| GET | `/events?from=&to=&calendar=` | 기간/캘린더별 목록(홈 화면·캘린더 뷰) |
| GET | `/events/{id}` | 단건(첨부 포함) |

### 8.4 일정 쓰기 (P2)
| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| POST | `/events` | 생성 — **내부에서 먼저 sync()** 수행 후 구글 insert |
| PATCH | `/events/{id}` | 수정 — sync → 구글 patch |
| DELETE | `/events/{id}` | 삭제 — sync → 구글 delete |

### 8.5 첨부
| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| POST | `/events/{id}/attachments` | multipart 업로드 → `data/files/calendar/...` |
| GET | `/events/{id}/attachments` | 첨부 목록 |
| GET | `/attachments/{attId}` | 파일 다운로드(스트리밍) |
| DELETE | `/attachments/{attId}` | **파일 + DB 행 삭제**(일기 media 삭제와 동일 관례 — 그전에는 DB 행만 삭제해 고아 파일 잔존) |

### 8.6 예시 (조회)
```jsonc
// GET /api/v1/calendar/events?from=2026-12-01&to=2026-12-31
{
  "events": [
    {
      "id": "abc123",
      "summary": "유치원 소풍",
      "start_at": "2026-12-05T09:00:00+09:00",
      "end_at": "2026-12-05T15:00:00+09:00",
      "is_all_day": false,
      "status": "confirmed",
      "attachments": [
        { "id": 7, "file_name": "diary-photo-2026-12-01.jpg", "mime": "image/jpeg", "size": 342119 }
      ]
    }
  ]
}
```

---

## 9. 프론트엔드 설계

- **캘린더 뷰**: 월/주/목록(리스트) 보기. 라이브러리 후보: FullCalendar(월·주·일) 또는 경량 커스텀.
  - 로드맵 §2.2의 "오늘 일정" 위젯은 **모듈 1 홈 화면**에서 재사용.
- **이벤트 상세 패널**: 제목/시간/메모 + **첨부 썸네일 갤러리** + 업로드 버튼.
- **편집/추가 대화상자(2026-12-17)**: 우상단 **✕**(닫기와 동일 동작) + 하단 버튼 순서 **삭제 → 저장 → 닫기**로 통일(상세: 일정 삭제/저장/닫기 한 줄, 추가: 저장/취소).
- **첨부 업로드 진행률(2026-12-17)**: `upload()` 선택 `onProgress`(XHR) — "업로드 중… N%" 표시(응답 전까지 99% 상한·다중 파일 합산). 큰 동영상 첨부 시 무반응처럼 보이지 않는다.
- **상태 표시**: "마지막 동기화: n분 전", 수동 "지금 동기화" 버튼, `needs_reauth` 배너.
- **편집 UX**: 저장 시 서버가 먼저 sync하므로, 충돌(구글 우선)로 인한 덮어쓰기 시 **토스트로 안내** + **"무엇이 바뀌었나" 링크**(`/sync/history`, §6.6).
- **퀵 일정 추가(확정)**: 홈 화면(모듈 1) 위젯에서 오늘 날짜를 클릭하면 **제목만 입력해 즉시 추가**(폼 최소화). 서버는 "수정 전 sync"(§5.3) 후 insert.
- **딥링크(모듈 3 연동)**: 일정이 `그림일기` 태그/속성을 가지면 클릭 시 **아이 일기장(모듈 3) 작성 화면으로 이동**.
- **기념일 알림(표시는 모듈 1)**: `calendar_key_dates`(§6.7)를 홈 화면이 읽어 **전날 배너/디데이**를 띄운다. 모듈 2은 데이터·API만 제공.
- **반응형**: 홈 화면(키오스크)·태블릿·폰 공통. 터치 친화 버튼.
- **표시 형식**: 한국어. 종일/시간 일정 구분, 반복 표시.

---

## 10. 모듈 구조 (파일 레이아웃 제안)

```
app/
├─ main.py                      # FastAPI 앱 생성, 라우터 등록
├─ db.py                        # SQLite 연결, 마이그레이션(schema_version)
├─ config.py                    # 설정(포트, 동기화 주기, 경로) — 비밀값은 data/secrets/
├─ modules/
│  └─ calendar/
│     ├─ router.py              # /api/v1/calendar/* 엔드포인트
│     ├─ service.py             # CalendarService (오케스트레이션)
│     ├─ google_client.py       # GoogleCalendarClient (API 래퍼)
│     ├─ sync.py                # SyncEngine (증분/충돌/재시도)
│     ├─ attachments.py         # AttachmentService
│     ├─ tokens.py              # TokenStore (암호화)
│     ├─ models.py              # 스키마/데이터클래스
│     └─ scheduler.py           # 주기 동기화 스케줄러
└─ web/                         # 프론트엔드 정적 자원/뷰
```

---

## 11. 보안

- **서버는 LAN에서만** 수신(로드맵 §3, 외부 노출 없음). Google 호출은 서버에서만.
- OAuth 토큰/암호화 키는 **`secrets/`(git 제외)**. 평문 저장·로그 출력 금지.
- OAuth `state` 파라미터로 CSRF 방지(콜백 검증).
- 첨부 업로드: MIME 화이트리스트, 크기 제한, 경로 이탈 차단, 실행 파일 금지.
- 최소 scope 사용(readonly → 필요 시 events).
- 로그에 이메일/토큰/이벤트 원문 전체를 남기지 않는다(민감정보 마스킹).

---

## 12. 에러 처리 · 엣지 케이스

| 상황 | 처리 |
| --- | --- |
| syncToken 410 Gone | 전체 재동기화, 토큰 재저장 |
| refresh_token 무효 | `needs_reauth` 상태 + 홈 화면 배너, 재로그인 유도 |
| Google 429/quota | `Retry-After` 존중, 지수 백오프, 주기 확대 |
| 네트워크 단절 | 로컬 DB로 화면 유지(마지막 동기화 데이터 표시), 재시도 큐 |
| 쓰기 도중 동기화 실패 | 쓰기 중단, 오류 반환(부분 반영 금지) |
| 반복 일정 수정 | Google 규칙(단일/이후/전체) 처리 — P2 범위 |
| 반복 인스턴스 확장 | 조회 기간만 확장+캐시(§5.5). 대량 반복 시 상한/지연 로드, `EXDATE` 반영 |
| 시간대(DST) | 이벤트 TZ 보존, 표시는 로컬 TZ, 저장은 RFC3339 |
| 종일 일정 | `is_all_day` 구분(날짜만) |
| 한국어/이모지 | UTF-8 유지, 파일명 NFC, 검색 대비 |
| 이벤트 삭제 | `status=cancelled`로 이력 보존, 첨부는 휴지통 |
| `attach:` 토큰 자동 기록 실패 | 로컬은 그대로 유지, 토큰 기록만 outbox로 재시도(§7.1.1, §5.4) |

---

## 13. 테스트 계획

- **단위 테스트**
  - syncToken 증분 로직(최초/변경/410).
  - 충돌 정책(구글 우선) 판정 로직.
  - `attach:` 토큰 파싱, 경로 생성/NFC, 경로 이탈 차단.
  - 토큰 암호화/복호화 라운드트립.
- **통합 테스트(모킹)**
  - Google API는 **목(mock)** 으로 대체(`events.list/insert/patch/delete`).
  - 시나리오: 최초 동기화 → 증분 → 취소 이벤트 → 410 재동기화 → 쓰기 전 sync.
- **API 테스트**: FastAPI TestClient로 엔드포인트 계약 검증.
- **수동 체크리스트**
  - 실제 구글 계정으로 OAuth 1회 로그인 → 일정 표시.
  - 포털에서 생성/수정/삭제가 구글에 반영되는지.
  - 첨부 업로드 → 경로/썸네일/백업 포함 확인.
  - 토큰 철회 후 `needs_reauth` 동작.

> 참고: 현재 저장소에는 실행 가능한 테스트 러너가 없음(문서만). 서버 골격(P0) 시 `pytest` 도입.

---

## 14. 개발 순서 (Task 브레이크다운)

**P1 — 읽기 연동 (우선)**
1. `calendar_*` 스키마 + 마이그레이션 초기화.
2. OAuth (`/oauth/start`,`/callback`,`/disconnect`) + TokenStore.
3. GoogleCalendarClient(events.list) + SyncEngine(최초/증분/410).
4. 주기 동기화 스케줄러 + `POST /sync`.
5. `GET /events` 조회 API + 캘린더 뷰(월/목록) + 홈 위젯.
6. 상태 표시(마지막 동기화, 수동 동기화).

**P2 — 쓰기 + 첨부 보강**
7. 쓰기 API(생성/수정/삭제) + "수정 전 sync" 규칙 + outbox.
8. 첨부 업로드/조회/다운로드 + `attach:` 토큰 매핑 + 썸네일.
9. **첨부 자동화**: 업로드 시 구글 메모(description)에 `attach:` 토큰 자동 기록(옵션, 기본 OFF — §7.1.1).
10. scope `calendar.events`로 확장, 충돌 토스트 UX + **충돌 로그(`calendar_sync_log`)**.
11. **반복 일정 확장 캐시**(§5.5) + 수정 범위(단일/이후/전체).
12. 휴지통/정리 정책.

**공통**
13. **기념일/중요일**(`calendar_key_dates` + API) — P1(조회)에서도 노출 가능.
14. 테스트(단위/통합), 에러 배너(`needs_reauth`), 로그 마스킹.

---

## 15. 열린 질문 (확정 필요)

1. **기술 스택 확정**: FastAPI(+Uvicorn)로 진행? (참조 프로젝트와 일치 제안)
2. **동기화 주기**: 백그라운드 몇 분? 홈 화면 갱신 주기?
3. **캘린더 범위**: `primary`만 vs 구독 캘린더 다수? 표시할 캘린더 선택 UI?
4. **쓰기 범위**: P2에서 생성/수정/삭제 모두? 반복 일정 수정 범위(단일/이후/전체).
5. **첨부 규약**: `attach:` 토큰을 description에 둘지, 별도 규약(제목 접미사 등)인지. **자동 기록(§7.1.1)의 기본값을 ON/OFF 중 무엇으로?**(권장: OFF)
6. **첨부 보존**: 삭제 후 휴지통 보존 기간, 정리 정책.
7. **과거 데이터 범위**: 최초 전체 동기화 기간(1년? 전체?) — 용량/token 크기 고려.
8. **푸시 알림**: 향후 events.watch 도입 시점(현재는 폴링).
9. **시간대**: 저장/표시 TZ 정책(한국 표준시 고정 여부).
10. **기념일 소스**: 로컬 등록(§6.7)으로 시작(권장). 구글 이벤트 태그(#birthday 등) 병용? **알림 시점**은 전날 기본/3일 전/당일 중?

---

## 16. 참고
- roadmap: [roadmap.md](roadmap.md) §2.2 · §3 · §4(P1,P2) · §7
- 런북: Google Calendar API — `events.list`(syncToken), OAuth 2.0 for desktop/web apps.


---

## 17. 구현 현황 (2026-12 기준 · MyFamilyPortal)

> 실제 구현된 내용을 요약한다. (상세 사양과 다를 수 있는 부분은 여기서 갱신)

### 17.1 완료
- **로컬 CRUD**: 월 그리드, 날짜 클릭 → 오른쪽 패널(그날 일정), `+일정` 등록/수정/삭제.
- **일정 등록/수정 UI**: 시작·종료(5분 단위), 종료 기본 = 시작+1시간(시작 변경 시 자동, 이후 수동 변경 가능), **파일 첨부**, **일정 수정(제목·시간·장소·메모)**.
- **여러 캘린더 통합**: `calendar_ids.main`을 **목록**으로 지정 → 가족·정민·현·시연 등 **한 화면에 통합 표시**. 캘린더별 색상, 상단 **범례 클릭 필터**(표시/숨김).
- **캘린더 이름 표시**: `calendar_labels` 우선, 없으면 **구글 실제 이름(summary)** 으로 자동 폴백. `"primary"` 별칭은 실제 primary 캘린더 이름으로 해석(2026-12-16 수정 — 그전엔 리터럴 "primary"가 그대로 노출됨). 구글 연결 실패 시 캘린더 화면에 **연결 문제 배너**(재연결·라벨 키 확인 안내) + **🔄 구글 재연결(새 창) 버튼**(`/api/v1/calendar/oauth/start` — 새 창 동의 → '✅ 연결 완료' 후 포털로 돌아와 "🔄 구글 동기화") 표시(2026-12-16). 토큰 거부(400)는 **응답 본문 사유로 매핑**해 표시: `invalid_grant` → "구글 재인증이 필요합니다 — 리프레시 토큰이 만료(동의화면 테스트 상태 7일) 또는 폐기됨", `invalid_client` → "client_id/client_secret 불일치"(2026-12-16 — 그전엔 httpx 일반 메시지 '400 Bad Request'가 그대로 노출).
- **기간 일정**: 여러 날 일정이 **모든 해당 날짜에 표시**(종료일 배타 처리 보정).
- **구글 캘린더 연동**:
  - OAuth(`/oauth/start` → 동의 → 토큰 저장)
  - **포털 → 구글 즉시 반영**: 일정 등록/수정/삭제 시 구글에도 생성/패치/삭제
  - **구글 → 포털 주기 동기화**: `sync_minutes`(기본 10분)마다 자동, 수동 **🔄 구글 동기화** 버튼
  - 여러 캘린더 페이지네이션 전체 수집(`full=true` 재동기화)
- **기념일(D-Day)**: 매년(당일 D-Day, 이전 D-n, 지나면 다음 해 D-n) / 1회성(과거 D+n, 미래 D-n), **매년** 옵션, 날짜/이름 검증, 홈 위젯 표시(1회성 D+ 포함).
- **성능**: `events` 조회 날짜 필터(파라미터 명 수정), N+1 제거, 캘린더 목록 TTL 캐시, 인덱스 추가.

### 17.2 미완/보류
- 충돌 해소(구글 우선) 세밀 정책, `calendar_sync_log` 활용, 기념일 알림 배너.


---

## 17.3 구현 현황 갱신 (2026-12-11 · MyFamilyPortal)

- **🔄 구글 동기화 버튼**: `POST /calendar/sync?calendar=main&full=true` 가 캘린더에 더해 **일기**까지 처리
  (`remirror_pending` + `pull_edits` + `pull_deletions`). 응답에 `diary: {kid_mirrored, kid_edited, parent_mirrored, parent_edited}` 포함.
- **주기 자동 동기화**: `sync_minutes`(설정 ⚙️에서 5~120분·5분 단위) 마다 구글→로컬 + 일기 반영.
- 캘린더 설정(동기화 주기)은 **설정 탭**에서 변경 → [Module11-설정.md](Module11-설정.md)

## 17.4 구현 현황 갱신 (2026-12-17 · MyFamilyPortal)

- **대화상자 통일**: 일정 추가/수정 대화상자에 우상단 **✕**, 버튼 순서 **삭제→저장→닫기**(아이/부모 일기와 통일).
- **첨부 업로드 진행률 %**: `core.js` `upload(path, files, onProgress?)` — onProgress가 있으면 **XHR** 경로(`xhr.upload.onprogress`, fetch에는 진행 이벤트 없음). 응답 전까지 **99% 상한**, 다중 파일 합산 %. 추가(evProg)·수정(detProg) 대화상자에 "업로드 중… N%" 표시.
- 검증: node --check ×4 + 브라우저(버튼 순서·✕ 닫기·진행 레이블 `0%→99%` 갱신 관찰·30MB 전체 저장·첨부 API 등록 확인).
- **첨부 삭제 수정(같은 날 후속)**: 일정 수정창 첨부 '삭제'가 무반응이던 문제 — `data-aDel` 속성은 HTML 파싱 때 소문자화(`data-adel`)되는데 코드는 `dataset.aDel`을 읽어 `undefined` → `/calendar/attachments/undefined` → 422 → async 핸들러가 조용히 죽었음. `data-adel`/`dataset.adel`로 통일. 아울러 DELETE가 **DB 행만 삭제**해 고아 파일이 남던 것 → 일기 media 삭제 관례처럼 **파일(`utils.delete_file`) + 행 동시 삭제** + 없는 행 404. `main.js?v=112`
- **모바일(≤600px) 점 뱃지**(2026-12-17): 좁은 화면에서 칸 안 일정 제목 칩이 점 뱃지(최대 4개+"+N", 색=캘린더 색)로 대체 — 선택 날짜 상세는 하단 패널(`.cal-side`는 ≤760에서 이미 1컬럼 적층). `calendar.js` `cellHTML`의 `matchMedia` 분기 + `main.js` 브레이크포인트 재렌더. 함께 `.cal-grid`/`.cal-week`를 `minmax(0,1fr)`로(맨 오른쪽 열 잘림 방지). 검증: 390/360px에서 gridRight ≤ viewport·dots=1·chips=0, 데스크톱은 제목 칩 그대로. `main.js?v=113`

## 17.5 구현 현황 갱신 (2026-12-17 · 고아 파일 정리 — B안)

일정·일기를 **어디서**(구글 캘린더/포털) 삭제하든 첨부·미디어 파일은 디스크에 남는 고아 파일이었다. B안으로 **동기화 연동 자동 정리**를 추가했다:

- `calendar.cleanup_orphan_files()` — ① `status='cancelled'` 일정의 첨부 ② `deleted_at` 아이일기의 미디어 ③ `deleted_at` 부모일기의 미디어 → **파일 + DB 행 동시 삭제 + 빈 폴더 rmdir**. 유예 없음(soft 삭제 행은 UI 복구가 불가하므로 즉시 정리).
- 호출 지점: ① `run_sync()` 함수 최초 — 수동 "🔄 구글 동기화" 버튼·자동 루프 공용, **구글 미연결 상태에서도 동작** ② 자동 루프(`main.py`)의 구글 미연결 분기 — 60초 주기(정리만, 동기화 생략). `sync_minutes<=0`(자동 동기화 꺼짐)이면 루프 정지도 하지 않는다.
- 검증(로컬 실증, 구글 미연결): 삭제→동기화→파일/행/빈 폴더 전부 제거, 멱등(재동기화 0건), 신규 고아 즉시 정리, 자동 루프 훅 발동 확인.
- 한계: "구글에서 삭제 → `pull_deletions`가 soft 삭제" 트리거 자체는 구글 자격증명이 필요해 로컬 미검증(기존 코드). soft 삭제 후 파일 정리는 별도 검증 완료. 전체 동기화 시 구글에서 완전히 사라진 일정의 로컬 행 잔존 갭은 별도 건(미수정).

## 18. 고아 파일 정리 확장 — dead row + stray files (2026-12-17)

- 배경: 앨범 PDF 생성 시 "아이 일기에서 삭제한 그림"이 포함되는 보고. 원인으로 추정되는 두 가지 불일치 유형을cleanup이 bidirectional 청소:
  - **④ dead row(파일은 사라졌는데 행 잔존)**: 아이/부모 미디어·일정 첨부의 `rel_path` 파일이 디스크에 없으면 **행만 삭제** —.album 쿼리는 행 기반이라 dead row가 PDF에 노출되던 경로 차단.
  - **⑤ stray file(행은 있는데 파일 잔존 반대 방향 — 행 없는 파일)**: `files/{diary-kid,diary-parents,calendar}` 트리에서 DB 어느 테이블의 `rel_path`에도 참조되지 않는 파일 삭제. **최근 10분 내 수정 파일은 보호**(진행 중 업로드 유예 — save_upload 후 행 INSERT 직전 인터셉트 방지, 다음 주기에 처리).
- 그룹 삭제 맥락: 사진 업로드 1건 = original+cropped+thumb 행(`group_id` 공유) — `DELETE /diary-kid/media/{id}`는 그룹 전체+파일 삭제(현재 코드). 단 **`group_id` 컬럼 도입 이전 구데이터는 group_id=NULL** → UI가 solo 행으로 각각 표시·삭제 1개=1개 삭제 → 형제 행+파일 잔존 가능(사용자 앨범 incident 추정 원인). 잔여 solo 행은 수정창에서 ✕ 각각 삭제 또는 ④⑤ sweep이 행↔파일 불일치 청소.
- 빈 폴더 정리: 기존 "삭제 파일의 부모 폴더만" → **bottom-up walk rmdir**(모듈 루트 `files/<모듈>` 은 유지). 중첩 빈 폴더도 한 번에 제거.
- 동기화 버튼 피드백 수정: `viewCalendar()`가 응답 직후 **즉시 re-render**되어 "완료(N)" 피드백이 한 번의 렌더로 지워지던 것(기존 결함) → `setTimeout` 안으로 이동 — "완료(N) · 일기(...) · **정리 M**"이 1.5초 표시 후 리렌더. M = calendar+kid+parents+dead_rows+stray_files 합(0이면 미표시).
- 검증(로컬 실측, 구글 미연결): live 일기(행2+파일2) **생존** / dead row(파일 disk 제거) 행 삭제 / soft 삭제 kid·parents 행+파일 제거 / cancelled 첨부 제거 / stray old 삭제+**new(유예) 보호** / 멱등(2번째 sync 전부 0) / 빈 폴더 4+1개 rmdir / album PDF 200(25KB, deleted 항목 구조적 제외) / 버튼 "정리 1" 표시 확인.
