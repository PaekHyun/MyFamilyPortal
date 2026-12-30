> Edu 포탈 전용(포트 8789).

# Module 6 — 녹음 & 채점 상세 (2026-12-16)

> 영어 학습(따라읽기·그림보고말하기)의 **제자리 녹음 → Azure 발음평가 + LLM 피드백 하이브리드 채점 → 시도 이력** 기능의 상세 문서.
> 전체 설계·구현 현황의 기준 문서인 [Module6-영어수업도구.md](Module6-영어수업도구.md) §6·§15.10과 함께 본다. (커밋 `9fd2309`)

---

## 1. 사용자 결정 (2026-12-16)

| # | 결정 | 내용 |
| --- | --- | --- |
| 1 | 분석 방식 | **C(하이브리드)** — Azure PA 객관 점수 + LLM 한국어 피드백 |
| 2 | 녹음 포맷 | **(a) 클라이언트 WAV 캡처** — 브라우저가 16kHz mono 16bit PCM WAV 직접 조립(서버 ffmpeg 변환 불필요) |
| 3 | 이력 | **english_attempts 저장 + 게이미피케이션 점수** — 3-1: 이력 **재생·정지**·**선택 삭제**·**📊 Azure 상세 표시(차원 점수·단어별)** |
| 4 | 그림 모드 참고 텍스트 | **AI 설명 전문 그대로 + 별도 짧은 목표 문장** 병행(드롭다운 선택) |

추가 요구(이전 턴): 녹음시작 시 **새창(모달) 금지** — 학습 화면 **제자리 3버튼**(녹음시작/정지/전송&분석).

---

## 2. 전체 아키텍처

```
[브라우저] english.js 학습 화면
  🎙 녹음 시작 → createMicRecorder() (recorder.js)
      ScriptProcessor PCM 캡처 → 16kHz mono 16bit WAV 조립
      (무음 3초 지속 → 자동 정지, RMS 0.012 — 일기 dialog와 동일 기준)
  ■ 정지 (또는 자동) → 📤 전송&분석
      │  multipart: file(WAV) + reference_text + mode + page_id + profile_id + level
      ▼
[서버] POST /english/assess  (english.py)
  ├─ ① Azure PA (app/pa.py)  — 발음평가 엔진=azure + 키일 때
  │      Accuracy / Fluency / Completeness / Prosody + PronScore 종합
  │      + 단어별 ErrorType·정확도 + 음소별 정확도 (Granularity=Phoneme)
  ├─ ② 폴백: PA 미설정·실패·SDK 미설치
  │      Groq Whisper STT(키 재사용) → 인식 텍스트
  │      → 참고텍스트와 difflib 단어 유사도 = "참조 점수"(Azure 점수 아님)
  ├─ ③ LLM(read 스코프) 한국어 피드백 생성 — 실패 시 템플릿(점수·나쁜 단어 조립)
  └─ english_attempts 저장 + 게이미피케이션 점수 부여
      ▼
[브라우저] 결과 카드 renderAssessResult()
      PronScore 배지 + 4차원 막대 + 단어 색 칩(🔍 음소 상세) + 인식 텍스트 + 🤖 피드백 + 다시 녹음
      하단 📜 지난 시도 카드 (▶ 재생 / ■ 정지 / ✕ 삭제 — 삭제 시 녹음 파일도 함께 삭제,
      각 행 아래 💬 피드백 2줄 클램프 표시(줄바꿈 발생)·클릭하면 전체 확장/접기 토글 — 글자 크기·줄간격은 설정→영어에서 조절)
```

---

## 3. 녹음 (프론트) — `recorder.js` `createMicRecorder(opts)`

- **기존 `recordDialog()`(일기 공용, MediaRecorder webm 모달)는 그대로 유지** — 채점 전용으로 분리된 신규 코어.
- 파이프라인: `getUserMedia({audio:true})` → `AudioContext` → `createMediaStreamSource` → `createScriptProcessor(4096)` → Float32 PCM 누적 → 정지 시 **선형 보간 리샘플(원래 샘플레이트→16kHz)** → 16bit PCM + RIFF header → `Blob(audio/wav)`.
- 옵션 콜백: `onState("recording")` / `onError(html)`(마이크 권한 거부 등 — `micHint()`·`micError()` 재사용) / `onDone(blob, seconds, autoStopped)`.
- 무음 자동 정지: RMS < 0.012 지속 3초 → `stop(true)`(자동 정지 배지 "🔇 무음 감지 —").

### 3버튼 상태 전이

| 상태 | 🎙 녹음 시작 | ■ 정지 | 📤 전송&분석 |
| --- | --- | --- | --- |
| 대기(speaking_ready) | 활성 | 비활성 | 비활성 |
| 녹음 중 | 비활성 | 활성 | 비활성 |
| 정지/자동정지 후 | 활성 | 비활성 | **활성**(WAV 보유) |
| 전송 중 | — | — | 비활성(응답 후 복귀) |

- `speaking_ready=false`(Azure도 LLM도 불가)면 시작 버튼 비활성 + 안내 문구.
- 마이크 권한 거부 → **인라인 안내**(모달 금지), 시작 버튼 다시 활성.

---

## 4. 채점 파이프라인 (백엔드)

### 4.1 Azure 발음평가(PA) — `app/pa.py`

| 항목 | 값 |
| --- | --- |
| SDK | `azure-cognitiveservices-speech` — **lazy import**(미설치여도 앱 기동·폴백 정상, `sdk_available()=False` → reason "Speech SDK 미설치") |
| PA 설정 | HundredMark(0~100) · Granularity=Phoneme · EnableMiscue=True · **Prosody 활성화**(`enable_prosody_assessment()`) |
| 로케일 | `en-US`(영어 학습 Locale — Prosody는 en-US 전용) |
| 입력 | 16bit PCM WAV(클라이언트 캡처가 정확히 이 형식) |
| 타임아웃 | 60초(`ThreadPoolExecutor`Future — 초과 시 "인식 타임아웃") |
| 실패 진단 | 인식 취소(`ResultReason.Canceled`)면 `cancellation_details`의 Reason+오류 상세를 reason에 실음 → **401 키 거부 즉시 구분**(test-azure와 동일 가치) |

**점수 5종** (정규화 출력 `scores`):

| 키 | Azure 명칭 | 의미 |
| --- | --- | --- |
| `accuracy` | AccuracyScore | 발음 정확도(음소 수준) |
| `fluency` | FluencyScore | 유창함(리듬·박자) |
| `completeness` | CompletenessScore | 완전성(제외·삽입 단어 보정) |
| `prosody` | ProsodyScore | 억양·리듬 자연스러움 |
| `pron` | PronScore | **종합 점수**(4차원 가중 조합) — 배지·게이미피케이션 기준 |

**ErrorType**(단어별, `words[].error`): `None`(정상) / `Mispronunciation`(오발음) / `Omission`(생략) / `Insertion(삽입)` / `UnexpectedBreak`(어색한 쉼) / `MissingBreak`(쉼 없음) / `Monotone(단조 억양)`.

**음소별**: `words[].phonemes[] = {phoneme, accuracy}` — Granularity=Phoneme일 때 단어 내부 음소 점수.

**scripted/unscripted**: `reference_text`가 있으면 scripted(기준문장 채점 — 따라읽기·그림 AI설명·목표문장), 없으면 **unscripted**(자유 말하기 — completeness/prosody 부재 가능, UI는 없는 막대를 숨김).

### 4.2 폴백 체인 (PA 불가·실패 시)

1. **Groq Whisper STT** (`_stt_whisper`): read→common 1~3순위 중 `engine=groq`이고 키 있는 설정 탐색(**새 시크릿 불필요 — 기존 LLM 키 재사용**), `whisper-large-v3`, 60초 타임아웃.
2. **참조 점수** (`_similar_score`): 참고텍스트 vs 인식텍스트 **단어 단위 difflib 유사도 × 100** — Azure 검증 점수가 **아님**, UI에 "(참조 점수)"·"대략적인 추정" 명시.
3. STT도 불가(키 없음·실패) → `source=none`, 인식 텍스트·점수 없음, **녹음·피드백만** 저장(note에 사유).

### 4.3 LLM 피드백 (`_llm_feedback`)

- 스코프 **read**(따라읽기 1~3순위 폴백 체인 그대로 사용). 시스템 프롬프트는 **설정→영어→말하기 피드백 프롬프트**(`speak_fb_prompt`, 빈값→기본) — 기본값은 **① 발음·유창함(잘한 점 + 연습 제안 1개) ② 문법·표현(인식된 문장의 문법 평가 — 틀리면 고친 문장(영어) 제시, 맞으면 좋다고 알림) ③ 격려**를 한국어 3~5문장으로 요구(2026-12-22: 발음만 평가하던 것을 문법 평가로 보강). 인식 텍스트가 비어 있으면 문법 부분 건너뜀.
- 사용자 프롬프트에 모드·참고텍스트·인식텍스트·점수(출처 표기)·연습 단어 주입 → 600자 절단.
- **한자 방지 등 출력 언어 규칙**(`llm_lang_guard`)은 `llm._call_engine`이 시스템 프롬프트 끝에 자동 추가 — 모든 LLM 호출(번역·성장 평가·피드백·그림 설명·사전)에 공통 적용.
- **생성 주체 표시**: 응답 `fb_engine`(LLM이면 엔진 이름, 실패 시 `template`) + 이력 detail JSON `feedback_source`. **템플릿 폴백이면 결과 카드·이력 📊에 ⚠ 경고 표시** — "AI가 호출 안 되는 것 같음"을 화면에서 바로 진단 가능(2026-12-22).
- **실패 시 템플릿** (`_feedback_template`): 점수·차원·나쁜 단어(상위 3)로 한국어 문장 조립 + "오늘도 최고야! 💪".

### 4.4 게이미피케이션 점수 (`_award_attempt`)

| 종합 점수(pron) | 부여 |
| --- | --- |
| 90 이상 | **20pt** |
| 70 이상 | **10pt** |
| 그 외·무점수 | **5pt(참여)** |

- `gamification` 테이블 points 누적, `level = 1 + points // 100`(기존 `_bump_gamification` 규칙과 동일). 프로필 없으면(프로필 미선택) 0 — 시도 자체는 저장됨.
- **이력 삭제는 점수를 회수하지 않음**(과거 활동 기록).

---

## 5. 채점 참고 텍스트

| 모드 | 참고 텍스트 |
| --- | --- |
| 📖 따라 읽기 | 페이지 **OCR 원문**(`ocr_text`) — 자료관리에서 텍스트 확인 |
| 🖼 그림 보고 말하기 | **채점 참고 드롭다운**(학습 화면): ① **AI 설명 전문**(기본 — `english_phrase_cache.text_en`, '🔊 AI가 읽어주기'로 생성 필요) ② **짧은 목표 문장**(`POST /english/target-sentence` — LLM이 설명에서 5~12단어 목표 문장 생성, `english_targets` 페이지×단계 캐시) ③ **자유 말하기**(참고 없음 → unscripted) |

- 목표 문장 캐시: 같은 페이지×단계는 재호출 없이 캐시 문장 반환(`cached:true`). AI 설명이 없으면 400("먼저 설명 생성"), LLM 실패·빈 응답 502.
- 선택 값(`ENREFMODE`)은 프론트 메모리만 — 화면 새로고침 시 기본 "AI 설명 전문"으로 복귀.

---

## 6. API 명세

### `POST /english/assess` (multipart)

| 필드 | 타입 | 비고 |
| --- | --- | --- |
| `file` | WAV | 2KB 미만 → 400 "녹음이 너무 짧아요" |
| `reference_text` | string | 참고 텍스트(빈값 = unscripted) |
| `mode` | `read`\|`picture` | 이력 분류용 |
| `page_id` | int | 이력 필터·오디오 저장 폴더 |
| `profile_id` | int?(optional) | 게이미피케이션 대상 — 없으면 점수 0 |
| `level` | int | 그림 모드 단계(이력 참고) |

응답:
```json
{
  "ok": true, "id": 12,
  "source": "azure | llm | none",
  "score": 83,                       // pron(종합), 없으면 null
  "recognized": "The cat sits on the mat",
  "scores": {"accuracy": 87.5, "fluency": 76.2, "completeness": 100.0,
             "prosody": 68.4, "pron": 83.0},
  "words": [{"word": "cat", "error": "Mispronunciation", "accuracy": 42.0,
             "phonemes": [{"phoneme": "k", "accuracy": 88.0}, ...]}],
  "bad_words": ["cat", "sits"],
  "feedback": "고양이… (LLM 한국어 피드백)",
  "awarded": 10,                     // 부여 포인트
  "note": ""                        // PA 실패 사유·STT 오류(참고용)
}
```

### 이력 3종

| 메서드·경로 | 동작 |
| --- | --- |
| `GET /english/attempts?page_id=&mode=&limit=` | 목록(최대 100, 기본 20) — correction(시도별 저장 피드백)·**detail(scores/words/bad_words JSON 파싱)·reference_text** 포함, has_audio(audio_path 미노출). 학습 화면은 page_id당 최대 10건 + 📊 상세 패널(4차원 막대·단어별 ErrorType 칩·음소 점수) |
| `GET /english/attempts/{id}/audio` | WAV 서빙(**▶ 재생**) — 없으면 404 |
| `DELETE /english/attempts/{id}` | 행 + 오디오 파일 동시 삭제(**✕ 삭제**, confirm 후 호출) — 없으면 404 |

### `POST /english/target-sentence` (JSON `{page_id, level}`)

- 캐시 적중 → `{sentence, cached:true}` / 생성 → `{sentence, cached:false}`(english_targets UPSERT).
- 400: page_id 없음·AI 설명 없음 / 502: LLM 실패·빈 응답.

---

## 7. DB

### `english_attempts` (기존 테이블 확장 — CREATE 신규 정의 + `_add_column_if_missing` 멱등 migrate)

| 컬럼 | 용도 |
| --- | --- |
| `profile_id`·`prompt_text`·`recognized_text`·`correction`·`score`·`created_at` | 기존(재활용 — prompt_text=참고 텍스트, correction=LLM 피드백, score=pron) |
| `mode` | `read` / `picture` |
| `page_id` | 페이지 이력 필터 |
| `audio_path` | `data/files/english-attempts/{page_id}/{uid}_rec.wav` |
| `detail` | JSON — scores·words(음소 포함)·bad_words·pa_reason·stt_error 전체 |
| `reference_text` | 당시 참고 텍스트(보존) |
| `source` | `azure` / `llm` / `none` |

### `english_targets` (신규)

`id, page_id, level, sentence, created_at, UNIQUE(page_id, level)` — 그림 모드 짧은 목표 문장 LLM 캐시.

---

## 8. 결과 카드 UI (`renderAssessResult`)

1. **종합 배지**: PronScore 원형(64px) — 90↑ 금색🌟 / 70↑ 초록👍 / 이하 주황💪, `source≠azure`면 "(참조 점수)" 표지 + 부여 포인트 칩 "🎉 +Npt".
2. **4차원 막대**: 파스텔(80↑ 초록 `#a8d5ba` / 60↑ 노랑 `#ffe0a3` / 이하 빨강 `#f4b8b0`) — **없는 차원은 숨김**(unscripted 등).
3. **단어 칩**: ErrorType 색(Mispronunciation 빨강 / Omission·Insertion 회색 / Break·Monotone 노랑 / 정상·accuracy≥80 초록) — **🔍 접힘**으로 음소별 점수(같은 색 기준).
4. **인식 텍스트** 🗣 + **LLM 피드백** 🤖(크림 배경 `#fdf6e3`) +note(참고 사유).
5. **🎙 다시 녹음** 버튼 — 상태만 초기화(버튼 재활성).

---

## 9. 프로덕션 설정 가이드 (실제 Azure 채점 사용 시)

```bash
conda activate myfamilyportal
pip install azure-cognitiveservices-speech     # 선택 — 미설치면 폴백 체인으로 동작
```

1. Azure portal → **Speech 서비스**(F0 무료 티어 포함) → 키 1개 + 리전 확인.
2. 포털 **설정 → 영어**: 발음 평가를 **azure**로 + 키 입력(저장 시 `data/secrets/_cred_key.json`의 `azure_speech` 섹션으로 미러) — 또는 파일 직접 편집.
3. 🧪 **키 테스트** 버튼으로 연결 확인(401=키 거부).
4. 이 문헌 §4.1 제약 확인 후 사용.

### Azure PA 제약·참고

- 입력: **16bit PCM WAV**(클라이언트 캡처가 정확히 이 형식 — 서버 변환 단계 없음). 30초 초과 오디오는 continuous 모드 필요(아이 문장은 짧아 미사용).
- **Prosody는 en-US 전용** — 현재 로케일 en-US로 고정.
- 요금: STT Standard 할당량과 동일(무료 F0 5시간/월 이내). 한 번의 채점 = 발화 길이만큼 STT 분 소비.
- SDK 지원 언어 중 한국어는 발음평가 대상 언어가 아님(영어 학습이므로 무관) — Azure가 인식한 언어는 응답 `recognized`로 확인 가능.
- **검증 환경과 프로덕션의 python 상이**: 검증은 hermes 커널(3.14, SDK 없음) + Python312(SDK 설치)로 분리 수행 — lazy import 설계 때문에 어느 쪽이든 앱은 정상 기동.

---

## 10. 검증 결과 (2026-12-16)

| 영역 | 방법 | 결과 |
| --- | --- | --- |
| pa.py 파서 | NBest result JSON 피처스트(4차원·words·phonemes·ErrorType·실패 status) | **8/8 PASS** |
| SDK 실제 호출 | Python312 + 가짜 키 → WebSocket 401 | reason에 `Authentication error (401)` 정확 추출(API 사용법 실증) |
| 서버 E2E | uvicorn 8796, SDK 없음 + azure 엔진 설정 + groq 키 없음 | **18/18 PASS** — 폴백 체인(source=none)·저장(확장 컬럼)·이력 목록·오디오 200·삭제(DB+wav)·target-sentence 400/502·게이미 5pt |
| 브라우저 UI | headless Chrome | 3버튼 존재·상태 전이(시작 활성/정지·전송 비활성)·**모달 없음**·마이크 거부 인라인 안내·그림 모드 참고 드롭다운 3옵션·이력 ▶/✕ 실제 삭제 동작 |

미검증(환경 한계): **실제 Azure 키·실제 목소리**로 만든 실점수 품질 — 파서 단위 + SDK 폴백 경로까지 검증. 프로덕션에서 키 설정 후 첫 시시로 확인 권장.

---

## 11. 관련 파일·커밋

- 커밋: `9fd2309`(기능) — `app/pa.py`(신규)·`app/modules/english.py`·`app/db.py`·`app/modules/settings.py`·`app/static/js/english.js`·`app/static/js/recorder.js`·`app/static/index.html`(v=100)·`requirements.txt`·`docs/Module6-영어수업도구.md`
- 설정 연동: [Module11-설정.md](Module11-설정.md)(발음평가 엔진·Azure 키·🧪 키 테스트) — `GET /settings`의 `speaking_available`/`speaking_ready`
- 일기 녹음(별도): `recordDialog()`(recorder.js 공용 모달) — 이번 변경과 무관하게 유지

## 12. 모바일 레이아웃 — 이력 행 적층 (2026-12-17)

- ≤600px(모바일)에서 **지난 시도 이력 행이 세로 적층**: 날짜+태그+점수 / 인식 텍스트(줄바꿈) / 버튼(▶ ■ 📊 ✕) / 💬 피드백. 데스크톱(>600px)은 기존 flex 행 그대로(행 내 ellipsis, 피드백 left 100px 정렬).
- 구현: 이력 행 인라인 스타일 → `.att-row`/`.att-date`/`.att-score`/`.att-text`/`.att-fb`/`.att-det` 클래스(`index.html` 베이스 + ≤600 오버라이드). 인식 텍스트의 `min-width:auto`(min-content)가 그리드 컬럼을 신장시켜 따라읽기(긴 텍스트)에서 가로 넘침 → `min-width:0` + `.en-study`를 `minmax(0,1fr)`로.
- 📊 상세 패널(결과 카드와 공용 `paBars`/`paWordChips`)은 390px에서 막대·칩 래핑으로 넘침 없음(실측 right ≤ viewport).
- 검증: 390px scan n=0·pageScroll false, 데스크톱 1280px 회귀 zero(flex 행·nowrap·100px·2컬럼). `main.js?v=114`

### 데스크톱 이력 텍스트 줄바꿈 (2026-12-17 2차)

- 데스크톱 지난 시도 행의 인식 텍스트 `.att-text`: `white-space:nowrap` + `text-overflow:ellipsis`(긴 텍스트 `...` 잘림) → **`white-space:normal` + `overflow-wrap:anywhere`로 줄바꿈 전체 표시**(모바일 적층과 동일한 가독성). 행의 flex 레이아웃(날짜+태그+점수+텍스트+버튼)은 유지 — 텍스트만 여러 줄로 신장.

### 데스크톱 이력 텍스트 재배치 (2026-12-17 3차)

- 인식 텍스트가 Azure 태그·재생버튼 사이 **인라인 13px**로 작고 어색하다는 피드백 → **평가 글씨(💬) 바로 위 들여쓰기(100px) 독립 행**으로 이동. 크기 = 평가 글씨 설정(`en_fb_font_size`, 기본 18) **−2px**(기본 16px, 설정 변경 시 자동 추적 — `--fb-fs` CSS 변수 + `max(12px, calc(...))` 최소 보장), 아래 여백 6px(평가 글씨와 간격 8px).
- 첫 줄 = 날짜+태그+점수+버튼 유지: `order:99` flex 트릭(DOM 순서 불변 → 모바일 적층 순서 날짜→텍스트→버튼→평가·13px 그대로). `flex:1 1 calc(100% - 100px)` + `margin:0 0 6px 100px`로 2행 래핑.
- 검증(로컬 실측): 1280px 텍스트 16px/평가 18px·2행·AboveFb·간격 8px·잘림 없음·pageScroll false, 설정 연동(22 → 텍스트 20/평가 22 → 18 복원), 모바일 390px 13px·순서 유지·scroll 없음, 스크린샷 vision 3건 통과. `main.js?v=117`

