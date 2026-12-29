# MyFamilyPortal

가족 포털 웹앱 — 미니PC에서 FastAPI + SQLite로 실행하고, **집 안 LAN(WiFi)**으로 PC·거실 모니터·폰·태블릿에서 접속합니다. (외부 노출 없음, LAN 전용)

> 실행·설치 방법은 **[SETUP.md](SETUP.md)**, 구글 캘린더 연동은 **[docs/GoogleCalendar-Setup.md](docs/GoogleCalendar-Setup.md)** 를 참고하세요.

---

## 1. 한눈에 보기
- **프레임워크 최소화**: FastAPI + SQLite + 바닐라 JS SPA (프론트 빌드 단계 없음)
- **데이터 위치**: 텍스트·메타 = `data/portal.db`(SQLite), 첨부 = `data/files/`, 재생성 산출물 = `data/exports/` — **첨부 파일은 설정 → 저장소에서 NAS 직접 저장으로 전환 가능**(2026-12-21, DB·시크릿·인증서는 로컬 유지)
- **비밀값**: `data/secrets/` (예: `google_calendar.json`, `google_token.json`, `_cred_key.json`) — git 제외
- **디자인**: Paperlogy 폰트 + 따뜻한 파스텔 테마

## 2. 모듈 구성
| # | 모듈 | 상태 |
|---|---|---|
| 1 | 통합 홈 화면 (기념일 D-Day·일정·일기·게시판 위젯) | 동작 |
| 2 | Calendar (구글 캘린더 연동 + 첨부/백업, 기념일 D-Day) | 동작 |
| 3 | 아이 일기장 (사진·음성·영상, 캘린더형) | 동작 |
| 4 | 엄마아빠 일기장 (음성·영상·무드·좋아요/댓글, 캘린더형) | 동작 |
| 5 | 성장 (매일 공부 누적) | 히스토그램(1.0=만근) · 수동 입력 · 녹음 자동 합산 · LLM 평가 |
| 6 | 영어 수업 도구 (트리·단어장·LLM 설정) | 동작 |
| 7 | 가족 소통 게시판 (메모·공지·투표·체크리스트·SSE) | 동작 |
| 8 | 노트 | 기본 동작 |
| 9 | 통합 검색 (초성/자모 랭킹) | 동작 |
| 10 | 연간 앨범 (PDF 내보내기) | 동작 |
| ⚙️ | 설정 (동기화 주기 · 글쓴이 이름 · 줄간격) | 동작 |
| 12 | 여행 (일정 타임라인·사진·방문 도시 지도·엑셀 임포트/템플릿) | 동작 |

## 3. 주요 기능
- **캘린더**: 월 그리드, 날짜 클릭 → 우측 패널, **+일정**(캘린더 선택), 파일 첨부, **구글 캘린더 연동**(여러 캘린더 동시 표시, 🔄 전체 동기화)
- **기념일 D-Day**: 매년(당일 D-Day, 이전 D-n, 지나면 D-365) / 1회성(과거 D+n, 미래 D-n), **매년** 옵션. 홈 위젯에도 표시
- **일기(아이·부모)**: 캘린더형, 사진 업로드·**대표그림**·클릭 확대·삭제, **날짜 수정**, 음성 녹음. **구글 캘린더 양방향**(생성/수정/삭제/내용 미러, 로컬 우선·백그라운드)
- **게시판**: 글/메모/공지 구분, **[수정] 가능**, 줄바꿈 표시, 글쓴이 **드롭다운**(설정 목록), 투표·체크리스트·실시간(SSE)
- **영어**: 서브탭 `🎧 학습`/`🗂 자료관리`. 학습 3모드 = `🖼 그림 보고 말하기`(**비전 1~5단계**)·`📖 따라 읽기`(텍스트수정·정지·속도)·`📓 단어장`(사전→저장). **모드별 자료 분리**(read/picture). 자료관리 트리 = 시리즈/책/페이지 관리·삭제(**중복·빈 이름 차단**, 그림에 OCR·번역·말하기 배지). 그림 업로드 시 **OCR→번역→TTS**(**처리 중 서버 안 멈춤**·단계별 타임아웃), 일괄 재처리(**전부/OCR/번역/TTS**). **학습 녹음**: 제자리 3버튼(🎙시작/■정지/📤전송&분석) + **Azure 발음평가·LLM 채점**(선택 SDK — 미설치 시 STT 참조점수 폴백) + 시도 이력(▶재생/■정지/✕삭제 · 💬 피드백 행 — 글자 크기·줄간격 설정 조절) + 게이미 점수 · **속도별 TTS 네이티브 합성**(0.5/0.8/1.0/1.25× 4종 mp3 → 1.0× 재생, 배속 스트레칭 제거) · **LLM 대기시간(10~600초)·한자 방지 언어 규칙·말하기 문법 평가** 설정 가능
- **여행**: 일정 타임라인(카테고리 아이콘)·사진 갤러리(업로드/라이트박스/캡션)·**방문 도시 지도**(방문 횟수별 색칠+핀)·홈 여행 위젯(3등분)·**엑셀 임포트**(시트=여행, 멱등 등록)·**엑셀 템플릿 다운로드**(오류 사유 인라인 안내)
- **검색/앨범**: 초성 검색, 기간별 PDF 앨범
- **⚙️ 설정**: 구글 동기화 주기(5~120분), 게시판 글쓴이·줄간격, 부모일기 줄간격, **영어 LLM(용도별·3순위 폴백)·TTS·줄간격·권 끝 넘기기**·발음평가(Azure) 키(OCR은 PaddleOCR 전용). **탭당 저장 버튼 1개**

## 4. 빠른 시작
```bash
conda create -n myfamilyportal python=3.12 -y
conda activate myfamilyportal
cd MyFamilyPortal
pip install -r ../requirements.txt
python serve.py                 # http://127.0.0.1:8990
# 또는 HTTPS(자체 서명, 폰·마이크용):
python serve.py https           # https://<LAN-IP>:8990
```
→ 브라우저에서 http://127.0.0.1:8990 (자세한 내용은 [SETUP.md](SETUP.md))


> **OCR(따라 읽기)**: GPU/CPU 중 하나만 — `pip install -r ../requirements-ocr-cpu.txt`(CPU) 또는 `-r ../requirements-ocr-gpu.txt`(GPU). ⚠️ **RTX 50 시리즈(5090/5080/5070Ti, sm_120)는 cu129** 인덱스 필수(cu126/cu118은 커널 미지원). 앱은 기본 CPU, GPU는 `PORTAL_OCR_DEVICE=gpu`. 미설치면 OCR 미동작.

> **발음평가(Azure Speech, 선택)**: `pip install azure-cognitiveservices-speech` — 영어 학습 녹음·채점이 Azure PA 실채점(4차원+종합+단어별 음소)으로 동작합니다. 미설치면 Groq Whisper STT "참조 점수"로 자동 폴백(Groq 키 필요). 설치·키 설정 상세는 [SETUP.md §12](SETUP.md).

## 5. 폴더 구조
```
MyFamilyPortal/
├─ app/            # 서버(FastAPI) + 정적 SPA(app/static) + perspective_crop.py(내장 크롭)
├─ data/           # (git 제외) portal.db · files/ · exports/ · secrets/ · certs/(TLS)
├─ docs/           # 설계·가이드 문서
├─ scripts/        # 점검·스모크 스크립트 · DB 뷰어(db_view.py)
├─ fonts/          # Paperlogy (무료 폰트, git 포함)
├─ requirements.txt
├─ run.bat
├─ serve.py        # 실행 스크립트(HTTP/HTTPS)
├─ SETUP.md
└─ README.md       # 이 문서
```

## 6. LAN 접속 (폰·태블릿·거실 모니터)
**가장 쉬움 — 자체 서명 HTTPS로 한번에:**
```bash
python serve.py https     # 0.0.0.0 바인딩 + 자체 서명 인증서 자동 생성
```
→ 폰에서 `https://<미니PC-LAN-IP>:8990` (경고 시 "고급 → 계속"). **마이크 녹음도 동작**합니다.

수동으로 하려면:
1. 서버를 **0.0.0.0**으로 실행: `set PORTAL_HOST=0.0.0.0` 후 `python -m uvicorn app.main:app --host 0.0.0.0 --port 8990`
2. 다른 기기에서 `http://<미니PC-LAN-IP>:8990` 접속
3. 방화벽이 막으면 **관리자 PowerShell**에서 인바운드 허용:
   ```powershell
   New-NetFirewallRule -DisplayName "MyFamilyPortal 8990" -Direction Inbound `
     -Protocol TCP -LocalPort 8990 -Action Allow -Profile Private -RemoteAddress LocalSubnet
   ```
- ⚠️ 평문 HTTP(`http://`)는 모바일 Chrome이 **https로 강제**하고 **마이크를 차단**합니다 → **`python serve.py https`** 를 사용하세요.
- 인증서는 `data/certs/`에 자동 생성되며 git에 올라가지 않습니다.
- **"안전하지 않음" 경고 없애기**: 기기별 인증서 신뢰 등록은 [SETUP.md §4.2](SETUP.md) 참고. 폰에서는 `https://<LAN-IP>:8990/api/v1/tls/cert` 로 인증서를 바로 내려받을 수 있습니다.

## 7. 데이터 보기 — DB 뷰어 (`scripts/db_view.py`)

`data/portal.db`는 SQLite(바이너리 B-tree)라 텍스트 에디터로 열리지 않는다. 스크립트가 보는 형태로 바꿔준다.

```bash
# HTML 뷰어 생성 (기본 DB: data/portal.db)
python scripts/db_view.py --db data/portal.db --out data/db_view.html

# 테이블별 CSV도 함께 (UTF-8 BOM — Excel에서 한글 안전)
python scripts/db_view.py --db data/portal.db --out data/db_view.html --csv data/csv

# 특정 테이블만 / 행 한도 없이 전체 (기본 5000행/테이블)
python scripts/db_view.py --db data/portal.db --out data/db_view.html --table diary_kid_entries,settings --limit 0
```

- **HTML**: 더블클릭으로 브라우저에서 열림 — 목차 칩(테이블·행 수) · 테이블별 검색 · 컬럼 클릭 정렬 · NULL/BLOB 표시. 완결된 단일 파일(서버·설치 불필요).
- **읽기 전용**(`mode=ro`) — DB를 절대 수정하지 않는다.
- `data/`는 git 제외라 생성물이 실수로 커밋되지 않는다. ⚠️ HTML에 전 데이터가 평문으로 들어가므로 **외부 업로드·공유 금지**(로컬 확인용).

## 8. 변경 이력 (요약)
- 캘린더 월 그리드 · 날짜 클릭 패널 · 일정 등록/수정/삭제(5분 단위, 종료=시작+1시간) · 첨부
- 구글 캘린더 연동(OAuth + **양방향**): 포털→구글 **즉시**, 구글→포털 **주기(sync_minutes)** + 수동 🔄(일기 포함)
- 여러 캘린더(main 목록) 통합 표시 · 캘린더별 색/범례 필터 · 이름 자동 · **기간 일정** 각 날짜 표시
- 기념일 D-Day(매년/1회성) · 홈 위젯(1회성 D+ 포함)
- **아이/부모 일기**: 캘린더형, 사진 업로드(크롭 선택/기본 끔)·대표그림·확대·삭제, **영상 첨부**(용량 제한 없음·인라인 재생·즉시 삭제), **날짜 수정**(달력 피커), 구글 **종일 일정 미러**(생성/수정/삭제/내용)
- **구글 양방향 동기화**: 포털→구글(미러) + 구글→포털(수정·삭제 반영, `mirror_dirty`로 로컬 편집 보호), 미반영분 자동 재시도
- **일기 저장 안정화**: 미러를 백그라운드로 분리(저장 지연/실패 해소), 중복 생성 방지(항목별 락)
- **게시판**: 글 수정 UI, 종류 라벨(글/메모/공지), 시간 표시 `T` 제거, 줄바꿈 표시, 글쓴이 드롭다운
- **⚙️ 설정 탭**: 동기화 주기·글쓴이 이름·줄간격(게시판/부모일기). 관리자 코드 없이 진입
- Paperlogy 폰트 + 따뜻한 파스텔 테마 · 비밀값 `data/secrets/` 이관
- 성능: 캘린더 조회 날짜 필터·N+1 제거·구글 목록 캐시
- **자체 서명 HTTPS**(`python serve.py https`) — 모바일 접속·마이크
- **원근 크롭 소스 내장**(`app/perspective_crop.py`) — 별도 clone 불필요
- **영어 자료관리 안정화**: 따라읽기 일괄 재처리 **OCR 재처리** 추가(`step=ocr`) · 시리즈/책 **중복·빈 이름 차단**(400+화면 안내, 다른 kind·시리즈 동일 이름은 허용) · 에러 메시지 정화(원문 JSON 가림)
- **업로드 안정화**: 따라읽기 업로드 처리 **서버 안 멈춤**(별도 스레드) · 콘솔 단계 로그(`[proc]`/`[ocr]`/`[tts]` — 마지막 줄이 멈춘 단계) · **단계별 ~60초 타임아웃**(LLM 번역 25→60초, TTS 60초→브라우저 폴백, OCR 무제한) · 진행 경과 시간 표시
- **영어 학습 녹음·채점**: 제자리 녹음 3버튼 + **Azure 발음평가·LLM 채점 하이브리드**(선택 SDK `azure-cognitiveservices-speech` — 미설치 시 Groq Whisper STT 참조점수 폴백) + 시도 이력(▶재생/■정지/✕삭제 · 피드백 글자·줄간격 옵션) + 게이미 점수(90+ 20pt/70+ 10pt/참여 5pt)
- **여행 모듈(12)**: 여행 탭(목록·상세 타임라인·사진 갤러리·방문 도시 지도 색칠+핀) · 홈 여행 위젯(3등분: 다가오는 여행/지도/통계) · xlsx 임포트(국내 시트=여행·해외 파일=여행, 멱등) · 엑셀 템플릿 다운로드(fetch→blob + 실패 사유 인라인 — 503 openpyxl 안내) — 상세 `docs/Module12-여행.md`
- **영어 4건(2026-12-22)**: LLM 응답 대기시간 설정화(10~600초, 매 호출 반영) · 한자 방지 출력 언어 규칙(전 LLM 호출 자동 결합, 설정 편집) · 자료관리 시리즈→책→파일 캐스케이드 등록(시리즈별 동일 책 이름 허용) · 말하기 피드백 문법 평가 추가(AI 실패 시 ⚠ 템플릿 경고)
- **속도별 TTS 네이티브 합성(2026-12-22)**: 0.5/0.8/1.0/1.25×가 각각 mp3 4종으로 합성되어 1.0× 재생(재생 배속 스트레칭 제거 — '테이프 늘림' 아티팩트 해소) · `?rate=` 속도별 서빙 + 변형 온디맨드 합성 · 따라읽기·그림 단계 모두 적용 · 일괄 재생성 `python -m app.tts_regen`

## 9. 문서
- 설치·실행·LAN·HTTPS·방화벽: **[SETUP.md](SETUP.md)**
- 구글 캘린더 연동: **[docs/GoogleCalendar-Setup.md](docs/GoogleCalendar-Setup.md)**
- 모듈별 설계·구현 현황: `docs/Module1-통합홈화면.md`, `docs/Module2-Calendar.md`, `docs/Module3-아이일기장.md`, `docs/Module4-엄마아빠일기장.md`, `docs/Module7-가족게시판.md`, `docs/Module8-노트.md`, `docs/Module9-통합검색.md`, `docs/Module10-연간앨범.md`, `docs/Module11-설정.md`, `docs/Module12-여행.md`
- 로드맵: `docs/roadmap.md` · 포탈 분리 검토/확인: `docs/2026-12-29-포탈-분리-검토.md`, `docs/2026-12-30-분리-후-확인-체크리스트.md`
- 변경 이력: git 커밋 로그(`git log --oneline`) 참조.
