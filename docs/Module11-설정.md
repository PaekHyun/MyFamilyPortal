# 모듈 11 — 설정 (⚙️) 개발 명세

> 상단 탭의 **⚙️** 아이콘. 관리자 코드 없이 진입한다.
> 모듈별 옵션을 탭으로 구분해 한 곳에서 관리한다.

## 1. 목표
- 캘린더/아이 일기/부모 일기/진도/영어/게시판/노트의 **모듈별 설정**을 한 화면에 모은다.
- 아직 정의되지 않은 모듈은 **"준비 중"** 자리만 둔다(추후 확장).

## 2. 탭 구성
`일반 · 캘린더 · 아이 일기 · 부모 일기 · 진도 · 영어 · 게시판 · 노트 · 저장소`

## 3. 항목
| 탭 | 항목 | 값 | 비고 |
|---|---|---|---|
| 캘린더 | 구글 동기화 주기 | 5~120분, 5분 단위(기본 10) | `google_calendar.json: sync_minutes` |
| 게시판 | 글쓴이 이름 | 이름 목록(기본 [엄마, 아빠, 시연]) | 게시판 글쓰기 **드롭다운**에 사용 |
| 게시판 | 본문 줄간격 | 1.0~3.0(기본 1.6) | 게시판 본문 표시 |
| 부모 일기 | 본문 줄간격 | 1.0~3.0(기본 1.6) | 부모 일기 목록 본문 표시 |
| **영어** | **LLM(번역·교정)** | 무료 API(Groq/Gemini)·유료 API·로컬(qwen3) + 폴백 순서 | 🧪 순위별 연결 테스트(공통/따라읽기/그림 × 1~3, 그림은 비전 검증). 키는 `data/secrets/_cred_key.json` |
| **영어** | **STT(음성→텍스트)** | Groq Whisper · 로컬 Whisper | — |
| **영어** | **발음평가** | 없음(기본, STT 보조) · 발음평가 API(Azure Speech 등) | 정밀 모드 |
| **영어** | **번역 프롬프트(영→한)** | 커스텀 시스템 프롬프트(기본=내장 문구) | `read_trans_prompt`(따라읽기) / `pic_trans_prompt`(그림 🈳 번역) **별도 지정**, 빈값→기본 |
| **아이 일기** | **원근 보정 기본값** | 꺼짐(기본) · 켜짐 | 일기 수정 창 체크박스 기본 상태 |
| **아이 일기** | **구글 일정 이모지** | 🖍(기본) | 구글 캘린더 종일 일정 제목 접두 |
| **아이 일기** | **아이 이름** | (없음) | 향후 기능(AI 대화 가이드 등)용 저장 |
| **부모 일기** | **엄마/아빠 구글 이모지** | 👩 / 👨 (기본) | 구글 종일 일정 제목 접두(작성자별; 그 외 📔) |
| 진도·노트 | (준비 중) | — | 추후 수정 예정 |

## 4. API (`/api/v1/settings`)
| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/settings` | 설정 조회(비밀값 아님) — 프론트 공용 |
| PUT | `/settings` | 설정 변경. 본문 JSON으로 항목 지정 |
| GET | `/settings/export` | **설정을 JSON으로 내보내기**(비밀값·API 키 제외) — 다른 PC 이관용 |
| POST | `/settings/import` | **설정 JSON 불러오기**. 키별로 적용, 실패 키는 리포트(`applied`/`failed`) |

### PUT 본문 예
```json
{ "sync_minutes": 15,
  "board_authors": ["엄마", "아빠", "시연"],
  "pa_line_height": 1.8,
  "bd_line_height": 2.0 }
```
검증: `sync_minutes` 5~120·5분단위, `board_authors` 최소 1개, `*_line_height` 1.0~3.0, `pic_level_count` 1~20.

### export/import 형식
```json
{ "app": "MyFamilyPortal", "export_version": 1, "exported_at": "...",
  "settings": { "sync_minutes": 10, "en_tts_rate": "1.25", "pic_level_count": "5", ... } }
```
- **비밀값(API 키)은 내보내지 않는다** — 키는 `data/secrets/_cred_key.json`을 별도 복사하거나 설정 화면에서 재입력.
- import는 키별로 `update_settings`를 호출 — 일부 키가 실패해도 나머지는 적용되고 실패 사유를 반환.

## 5. 저장 위치
- `sync_minutes` → `data/secrets/google_calendar.json`(기존 캘린더 설정과 공유)
- 그 외(`board_authors`, `pa_line_height`, `bd_line_height`, **영어 LLM/STT/발음 엔진 선택**) → `settings` 테이블(key-value)
- **API 키 자체**는 `data/secrets/_cred_key.json`(git 제외)에만 저장. `settings`엔 **엔진·폴백 순서**만 기록.
- **NAS 저장소**(2026-12-21): `nas_enabled`/`nas_path` → `settings` 테이블, 자격증명(`user`/`password`) → `data/secrets/nas.json`(git 제외·내보내기 제외). 첨부 파일을 NAS에 저장 — 상세 §11.

## 6. 프론트
- 파일: `app/static/js/settings.js` — `viewSettings()` (공통 유틸 `loadCfg()`, `lhOf()`는 `app/static/js/core.js`)
- 줄바꿈 표시 공용 헬퍼: `nl2br()` (esc 후 `\n` → `<br>`)

## 7. 구현 현황 (2026-12-14 · MyFamilyPortal)
- **동작**: 설정 탭(코드 없이 진입), 캘린더 동기화 주기, 게시판 글쓴이·줄간격, 부모 일기 줄간격, 아이 일기 옵션
- **저장 UI**: **탭당 저장 버튼 1개**(`💾 설정 저장`). 영어 탭은 모든 입력(발음평가·줄간격·TTS·권끝 넘기기·LLM)을 **한 번에 저장**
- **아이 일기 탭(동작)**:
  - **원근 보정 기본 켜짐/꺼짐**(`kid_crop_default`) — 일기 수정 창 "원근 보정" 체크박스 기본 상태
  - **아이 이름**(`kid_name`) — 향후 기능(AI 대화 가이드 등)에서 사용
  - **구글 캘린더 이모지**(`kid_calendar_emoji`, 기본 🖍) — 구글 종일 일정 제목 접두. 이모지를 바꾸면 구형 🖍 접두사도 제목 복원 시 호환 처리
- **부모 일기 탭(동작)**:
  - **본문 줄간격**(`pa_line_height`)
  - **엄마/아빠 구글 이모지**(`parent_emoji_mom` 기본 👩 / `parent_emoji_dad` 기본 👨) — 작성자별 구글 일정 제목 접두(그 외 작성자 📔)
  - **이모지 모음 팔레트** — 약 70개 이모지 버튼, 클릭하면 입력창에 삽입(아이 일기 탭 이모지와 공용). LAN(http)에서도 클립보드 권한 불필요
- **영어 탭(동작)**:
  - **LLM 용도별(공통/따라읽기/그림보고말하기) × 1·2·3순위 폴백**(groq/gemini/openai/ollama, base_url·model). 그림보고 말하기는 **비전 모델** 지정
  - **TTS**: 목소리(여/남)·**기준속도(1.25×, mp3 생성)**·**권 끝에서 넘기기**. 학습 화면 1.0× = TTS 자연속도의 75%(25% 느림)
  - **줄간격**: 영어·한글 본문 줄간격(1.0~3.0)
  - **한국어 글자 크기**: 따라읽기·그림모드 번역(한글) 글자(14~40px, 기본 22, `en_ko_font_size`)
  - **녹음 피드백 글자·줄간격**: 녹음 채점 결과 피드백(결과 카드 🤖·이력 💬) 글자 크기(14~40px, 기본 18, `en_fb_font_size`) + 줄간격(1.0~3.0, 기본 1.8, `en_fb_line_height`)
  - **그림 보고 말하기 단계 프롬프트**: **사용 단계 수(1~20, 기본 5)** + **역할/지시** + **단계별 프롬프트(1~20, ➕추가/🔄기본값)** + **공통 규칙** — AI 프롬프트를 직접 편집(`pic_role`/`pic_level_prompts`/`pic_rules`/`pic_level_count`)
  - **번역 프롬프트(영→한)**: **따라 읽기**(업로드 OCR 후 번역·번역 재처리)와 **그림 보고 말하기**(자료관리 🈳 번역 버튼)가 **각각 따로** 저장(`read_trans_prompt`/`pic_trans_prompt`, 🔄기본값 버튼). 그림 **생성**(통합·글자로 읽어주기)의 번역은 단계 프롬프트의 text_ko 지시 사용
  - **LLM 연결 테스트(🧪)**: 순위 행별 테스트 버튼(**공통/따라읽기/그림 × 1~3순위**) — 화면 **현재 입력값 기준**으로 연결 테스트(저장 안 했어도 가능, 키 빈칸 = 저장된 키 사용). **그림 용도는 초소형 이미지를 실제로 보내 비전 검증**, 나머지는 텍스트 ping. 결과 인라인 표시(성공: 엔진·모델·소요시간·응답 / 실패: 사유). 용도 엔진 'none'이면 공통 폴백 설정으로 테스트(런타임과 동일 경로) — `POST /settings/test-llm`. **공통 1순위 엔진 출처 안내**(2026-12-16): DB 저장값이 none/빈값이면 화면에 "⚠ 시크릿 파일의 엔진 사용 중 — 저장하면 DB 값이 우선" 안내(GET `english_llm_engine_src`: db/file) — "강제로 groq"로 보이는 착시 방지
  - **발음평가(Azure Speech Pronunciation)**: 리전·키. **키 없으면 말하기 평가 체크박스 비활성**(백엔드 400). **🧪 키 테스트 버튼**(2026-12-16): 현재 입력한 리전·키로 연결 테스트(TTS 합성 1회 요청 — **저장하지 않음**, 키 빈칸 = 저장된 키 사용) — 200=정상 / 401=키 거부 / 기타=리전·네트워크 확인 — `POST /settings/test-azure`
- **일반 탭(동작)**: **설정 JSON 내보내기/불러오기** — 다른 PC에서 동일하게 사용(API 키 제외, `data/secrets/_cred_key.json` 별도 복사). 내보내기 후 메시지에 **파일명 + 저장 위치(브라우저 다운로드 폴더, 기록 Ctrl+J)** 안내. 내보내기는 API 키 제외 **전체 설정 키** 포함(불리언 3종 `en_wrap_pages`·`english_speaking_enabled`·`kid_crop_default` / JSON 2종 `board_authors`·`pic_level_prompts` 타입 변환)
- **자격증명 파일**: `data/secrets/_cred_key.json` — **유일한 위치**(2026-12-16부터 루트 `secrets/`는 읽지 않음). 화면 입력 > 파일, git 제외. **파일 없으면 💾 설정 저장 시 현재 설정으로 자동 생성**(기존 파일은 절대 덮어쓰지 않음 — PUT /settings 응답 `cred_key_file_created`) — 2026-12-16. LLM 섹션: `llm`/`llm2`/`llm3`(공통 1~3)·`llm_read`/`llm_read2`/`llm_read3`(따라읽기)·`llm_picture`/`llm_picture2`/`llm_picture3`(그림)·`llm_eval`/`llm_eval2`/`llm_eval3`(성장 평가, 2026-12-18) — **1순위는 번호 없는 키**(`llm_read`), 2·3순위는 선택(없으면 공통 폴백)
- **검증**: `GET/PUT /settings` 실행(줄간격·TTS·wrap·LLM 용도별·키 파일 인식) 통과
- **미구현**: 진도·노트 세부 설정(자리만)

## 8. 참고
- [Module2-Calendar.md](Module2-Calendar.md) · [Module3-아이일기장.md](Module3-아이일기장.md) · [Module4-엄마아빠일기장.md](Module4-엄마아빠일기장.md) · [Module7-가족게시판.md](Module7-가족게시판.md)

## 9. 부모 일기 달력 색 (2026-12-17)

- `parent_color_mom` / `parent_color_dad`: 부모 일기 달력 칩을 작성자(엄마·아빠)별로 구분하는 색(`#rrggbb`). 기본값 `#e88f6a` / `#7aa8e8`(캘린더 팔레트 1·2번색).
- **설정 → 부모 일기 탭**: 색 입력 ×2 + 설명 문구("모바일·PC 모두 적용돼요"). 저장 시 검증 — 잘못된 값은 400("부모 일기 색은 #rrggbb 형식이어야 해요").
- 부모 일기 달력(모바일 + PC)의 칩 테두리·배경 + 범례에 반영됩니다. 아이 일기 칩에는 색을 쓰지 않습니다(모바일은 이모지만 표시).

## 10. 성장 · 과목 관리 (2026-12-17)

- 서브탭 "**성장**" (`_setTab === "progress"`) — 과목 관리 UI.
- **과목 목록**: 행당 이름 · 종류(분/권/개) · 기준값 입력 + 저장/삭제 버튼.
- **과목 추가**: 이름 + 종류 + 기준값 → `POST /api/v1/progress/subjects` (검증: 이름 필수 · 종류 ∈ 분/권/개 · 기준값 > 0).
- **자동 과목(영어 말하기)**: 이름·종류 입력 비활성 + 🎙 자동 배지 + 삭제 버튼 없음 — **기준값만 조정 가능**.
- **삭제 보호**: 기록이 있는 과목은 서버 409 → 프론트가 메시지 그대로 표시.
- **성장 평가 LLM (2026-12-18)**: 성장 서브탭의 **🤖 성장 평가 LLM 카드** — 1·2·3순위 순차 폴백(`llm_eval_*`, 영어 학습 LLM과 동일 체계: 순위별 엔진·API 키·모델·base_url + 🧪 테스트 + 💾 저장). 순위별 엔진 `none` = 공통 LLM 폴백. JSON 내보내기는 키 제외(엔진·모델·base_url은 포함).
- 관련 명세: [Module5-성장.md](Module5-성장.md).

## 11. NAS 저장소 (2026-12-21)

- **목적**: 사진·영상·음성 등 용량 큰 **첨부 파일만** NAS에 바로 저장. **DB(`portal.db`)·시크릿·인증서는 항상 로컬** 유지(SQLite를 공유 폴더에 올리면 동시 쓰기에서 손상될 수 있음).
- **저장소 탭** (`_setTab === "storage"`): NAS 주소 · 사용자 이름 · 비밀번호 입력 + 🧪 연결 테스트 + 💾 NAS에 저장 사용 + (활성 시) 🔙 로컬로 돌아가기.
- **주소**: UNC 공유 폴더(`\\NAS\public\MyFamilyPortal`) 또는 Windows 매핑 드라이브(`Z:\MyFamilyPortal`). UNC는 서버 프로세스가 **`net use`** 로 공유 접속을 확립(자격증명은 그 세션용).
- **자격증명**: `data/secrets/nas.json` (`{user,password}`) — **비밀값(git 제외 · JSON 내보내기 제외)**. `nas_enabled`/`nas_path`는 `settings` 테이블.
- **기존 파일 이전**: [💾 NAS에 저장 사용] → 접속 확인 → **로컬 `data/files` → `<NAS>/files` 백그라운드 복사**(진행률 폴링) → 복사+크기 검증+재정합 후 **자동 전환**(`storage.apply()`). 전환 전까지 앱은 로컬을 그대로 써서 깨지는 구간이 없고, **로컬 원본은 백업으로 보존**.
- **런타임 전환**: `config.FILES_DIR`/`EXPORTS_DIR`를 모듈 `__getattr__`(PEP 562)로 동적 해석 — `storage.apply()`가 인메모리 오버라이드를 켜고 끄므로 **호출부(~15곳) 수정 불필요**. 시작업에 `main.py`가 `apply()` 호출(NAS 접속 불가 시 **로컬 폴백**).
- **API**: `GET /settings/nas/status` · `POST /settings/nas/test`(저장 안 함) · `POST /settings/nas/enable`(저장+접속+이전) · `POST /settings/nas/disable`(로컬 복귀).
- **주의**: NAS 사용 중 올라간 파일은 로컬 복귀 시 **NAS에 남는다**. `net use` 접속은 **Windows 세션 단위** — 서버를 서비스/다른 세션으로 돌리면 그 세션의 매핑 드라이브·자격증명을 써야 한다.
- **검증**(2026-12-21): 단위 7건(동적 경로 · abs_path 가드 · 복사 멱등 · 연결 · UNC 추출 · apply/migrate/disable · 폴백) + API 라운드트립(실제 파일 1,414개 전체 migration·전환·복귀) + 브라우저(저장소 탭 폼 렌더).
