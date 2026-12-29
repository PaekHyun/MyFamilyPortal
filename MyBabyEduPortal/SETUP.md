# MyFamilyPortal 설치 · 실행 가이드

> 가족 포털(웹) — 미니PC에서 실행하고 **집 안 LAN(WiFi)**으로 PC·거실 모니터·폰·태블릿에서 접속합니다.
> **외부(집 밖) 노출 없음**(LAN 전용). 데이터는 `data/`(로컬 DB + 첨부)에 저장되고 git에는 올라가지 않습니다.

---

## 1. 사전 준비
- **Miniforge**(또는 Anaconda) 설치 — `conda` 사용 가능
- Python **3.12 권장**(3.10~3.12 무난)
- (선택) 구글 캘린더 연동 → 먼저 [GoogleCalendar-Setup.md](docs/GoogleCalendar-Setup.md) 참고
- (선택) 영어 발음평가(Azure Speech) → SDK 설치 + 키 필요, **§12** 참고 (미설치면 녹음·채점이 STT 참조점수로 폴백)

---

## 2. 설치 (Miniforge 가상환경)
```bash
conda create -n myfamilyportal python=3.12 -y
conda activate myfamilyportal

cd MyFamilyPortal
pip install -r ../requirements.txt
```
- `../requirements.txt` = 필수 패키지(fastapi, uvicorn, python-multipart, pillow, reportlab, httpx) + 아이일기 자동크롭용(opencv-python, numpy)
- conda로 설치해도 됩니다:
  `conda install fastapi uvicorn httpx pillow reportlab python-multipart`
  (opencv·numpy는 `conda install -c conda-forge opencv numpy` 권장)

---

## 3. 실행
저장소 루트(`MyFamilyPortal`) 폴더에서 (가상환경 활성화 상태):

**① 가장 쉬움 — `run.bat` 더블클릭**
```bat
python -m uvicorn app.main:app --host 127.0.0.1 --port 8788
```

**② 터미널에서 직접**
```bash
cd MyFamilyPortal
python -m uvicorn app.main:app --host 127.0.0.1 --port 8788
```

**②-b HTTPS(자체 서명) — 모바일에서 접속·녹음할 때 (권장)**
```bash
cd MyFamilyPortal
python serve.py https          # https://<LAN-IP>:8788 (0.0.0.0 바인딩, 자체 서명 인증서 자동 생성)
# 또는
set PORTAL_SSL=1 && python serve.py
#   http 로만 쓰려면:  python serve.py            (http://127.0.0.1:8788)
```
- 인증서는 `data/certs/`에 **자동 생성**(cryptography 사용, openssl 불필요). SAN에 localhost·127.0.0.1·이 PC의 LAN IP 포함.
- 폰에서 `https://192.168.x.x:8788` 접속 → **"안전하지 않음" 경고 → 고급 → 계속** 1회.
- 이 방식이면 **모바일 Chrome의 https 강제 포워딩 문제와 마이크(녹음) 차단이 모두 해결**됩니다.
- 인증서를 새로 만들려면 `data/certs/` 를 지우고 다시 실행.

**③ 모듈로 실행**
```bash
cd MyFamilyPortal
python -m app.main
```

- ⚠️ `python app/main.py` 처럼 **파일 경로로 직접** 실행하면 상대 import(`from . import ...`) 때문에 실패할 수 있습니다 → 위 ①~③ 중 하나를 사용하세요.
- 창에 `Uvicorn running on http://127.0.0.1:8788` 이 뜨면 성공.
- 브라우저에서 **http://127.0.0.1:8788** 접속.
- 종료: 서버 창에서 **Ctrl+C**.

> 첫 실행 시 `data/portal.db`(SQLite)와 폴더 구조가 **자동 생성**됩니다. 별도 준비 불필요.

---

## 4. 접속 주소 · 포트
| 항목 | 값 | 변경 방법(환경변수) |
|---|---|---|
| 호스트 | `127.0.0.1` | `PORTAL_HOST` |
| 포트 | `8788` | `PORTAL_PORT` |
| 외부접속 base | 자동 | `PORTAL_BASE_URL` (QR/딥링크용) |

- 같은 PC: **http://127.0.0.1:8788**
- 같은 공유기의 폰/태블릿: 미니PC의 **LAN IP** 사용 → `http://192.168.x.x:8788`
  - ⚠️ **마이크(음성 일기)는 `127.0.0.1` 또는 https에서만** 허용됩니다. 폰에서 녹음하려면 **HTTPS**(§3 ②-b / §4.1)로 접속하세요.

### 4.1 LAN(pc·폰·태블릿)에서 접속하려면
1. 서버를 **0.0.0.0**으로 실행(127.0.0.1은 그 PC에서만 접속됨):
   ```bat
   set PORTAL_HOST=0.0.0.0
   python -m uvicorn app.main:app --host 0.0.0.0 --port 8788
   ```
   또는 **HTTPS로 한번에**(권장) : `python serve.py https`
2. 이 PC의 IPv4 주소 확인: `ipconfig` → 예: `192.168.0.10`
3. 다른 기기 브라우저: `http://192.168.0.10:8788` (HTTPS면 `https://...`)

> 모바일 Chrome이 `http://` 주소를 **https로 강제**하면 `chrome://settings/security`에서 "항상 보안 연결"을 끄거나, **`python serve.py https`** 로 진짜 HTTPS로 띄우세요. 후자는 **마이크 녹음도 가능**해집니다.

### 4.2 "안전하지 않음" 경고 없애기 — 인증서를 기기에 신뢰 등록
자체 서명 인증서는 기본적으로 경고가 뜹니다. `data/certs/server.crt` 를 **각 기기의 신뢰할 수 있는 루트(CA)** 로 설치하면 경고가 사라집니다. (한 번만 하면 됨)

> 인증서 파일: `data/certs/server.crt` (서버 PC에 있음). 또는 서버가 켜져 있으면 브라우저에서 **`https://<LAN-IP>:8788/api/v1/tls/cert`** 를 열어 **바로 내려받을 수 있습니다**(폰에서 설치하기 편함).

**Windows (서버 PC·PC)**
1. `server.crt` 더블클릭 → **인증서 설치** → 저장 위치 **로컬 컴퓨터**
2. **모든 인증서를 다음 저장소에** → **신뢰할 수 있는 루트 인증 기관** → 완료
3. 브라우저 재시작 → 경고 없음

**Android (Chrome)**
1. `server.crt` 를 폰으로 전송(메일·USB·서버 내려받기)
2. `설정 → 보안 및 개인정보 → 추가 설정 → 자격 증명/암호화 → 인증서 설치 → CA 인증서`
3. `server.crt` 선택 → 경고 확인 → 설치
4. Chrome 완전 종료 후 재실행 → 경고 없음
   (제조사에 따라 메뉴 위치가 다름: "자물쇠·보안 → 암호화 및 자격 증명")

**iPhone / iPad (Safari·Chrome)**
1. `server.crt` 열기(AirDrop·메일) → **프로파일 다운로드됨** → `설정 → 일반 → VPN 및 기기 관리` 에서 **설치**
2. `설정 → 일반 → 정보 → 인증서 신뢰 설정` → **MyFamilyPortal** 을 **켜기**
3. Safari 재실행 → 경고 없음

**내려받기**
서버가 켜져 있으면 폰·PC 브라우저에서 **`https://<LAN-IP>:8788/api/v1/tls/cert`** 를 열면 인증서 파일(`myfamilyportal.crt`)이 바로 내려받아집니다. 또는 서버 PC의 `data/certs/server.crt` 파일을 직접 복사하세요.

> IP가 바뀌면(공유기 재할당 등) 인증서의 SAN과 어긋나 경고가 다시날 수 있습니다. `data/certs/` 를 지우고 `python serve.py https` 를 다시 실행하면 새 IP로 재생성됩니다.

### 4.3 방화벽 열기 (LAN 접속이 안 될 때)

**관리자 PowerShell**에서 사설망으로만 허용(권장):
```powershell
New-NetFirewallRule -DisplayName "MyFamilyPortal 8788" -Direction Inbound `
  -Protocol TCP -LocalPort 8788 -Action Allow -Profile Private -RemoteAddress LocalSubnet
```
- 확인: `Get-NetTCPConnection -LocalPort 8788 -State Listen` → `0.0.0.0:8788` 이어야 LAN 가능
- 다른 기기에서: `Test-NetConnection 192.168.0.10 -Port 8788` → `TcpTestSucceeded: True`
- 되돌리기: `Remove-NetFirewallRule -DisplayName "MyFamilyPortal 8788"`
- GUI: `wf.msc` → 인바운드 규칙 → 새 규칙 → 포트 → TCP 8788 → 허용
- ⚠️ `0.0.0.0`는 같은 WiFi의 누구나 접속 가능 → **Private + LocalSubnet** 제한 유지

---

## 5. 폴더 구조
```
MyFamilyPortal/    # 저장소 루트(python serve.py)
├─ app/            # 서버·프론트(FastAPI + 정적 SPA, app/static)
├─ data/           # (git 제외) portal.db + files/ 첨부 + secrets/(인증정보) + certs/(TLS)
├─ docs/           # 설계 문서, 가이드
├─ fonts/          # Paperlogy (무료 폰트, git 포함)
├─ scripts/        # 점검·스모크 스크립트
├─ requirements.txt
├─ run.bat
├─ serve.py        # 실행 스크립트(HTTP/HTTPS)
├─ SETUP.md        # 이 문서
└─ README.md       # 개요·기능 요약
```

---

## 6. 첫 사용 점검
1. 브라우저에서 홈 화면이 뜨는지
2. **캘린더** 탭 → 날짜 클릭 → 오른쪽 패널 → **+ 일정** 등록
3. **아이 일기 / 부모 일기** 탭 → **+ 일기**(저장 시에만 생성됨) → 사진·**🎙 음성**(127.0.0.1로 접속)
4. **게시판 / 노트 / 검색** 탭 동작
5. 서버 창 로그에 에러가 없는지

---

## 7. 구글 캘린더 연동 (선택)
→ **[GoogleCalendar-Setup.md](docs/GoogleCalendar-Setup.md)** 참고
- 요약: Cloud에서 OAuth(데스크톱 앱) 발급 → `data/secrets/google_calendar.json` 작성 → `/api/v1/calendar/oauth/start` 접속 → 동의 → 캘린더 탭의 **🔄 구글 동기화** 버튼(또는 `POST /api/v1/calendar/sync?calendar=main&full=true`)
- 여러 캘린더(가족·정민·현·시연 등)는 `calendar_ids.main` 목록으로 지정하면 **한 화면에 통합 표시**됩니다.
- **주기 자동 동기화**: 서버가 켜져 있는 동안 `sync_minutes`(기본 10분)마다 구글 변경분을 자동으로 가져옵니다(`0`이면 끔).
- 포털에서 만든 일정은 **즉시** 구글에도 생성됩니다(수동 동기화 불필요).

---

## 8. 자주 겪는 문제
| 증상 | 조치 |
|---|---|
| `python` 인식 안 됨 | Miniforge Prompt에서 실행 / PATH 확인 / `conda activate myfamilyportal` |
| 실행 시 `ModuleNotFoundError` | `pip install -r ../requirements.txt` 재실행(가상환경 활성 상태에서) |
| 화면이 안 바뀜 | **강력 새로고침(F5)** — 프론트 캐시 (`index.html`의 `js/main.js?v=` 올림) |
| 마이크(녹음) 무반응 | 미리보기 창은 마이크 차단 → **http://127.0.0.1:8788** 또는 HTTPS로 직접 열고 "허용" |
| 폰/태블릿에서 안 열림 | 서버를 `--host 0.0.0.0`으로 실행 + §4.3 방화벽 규칙 추가 |
| "안전하지 않음" 경고 | §4.2 기기별 인증서 신뢰 등록(폰은 `/api/v1/tls/cert` 내려받기) |
| 폰에서 https로 강제 이동 | 평문 http 대신 **`python serve.py https`** 사용(§3 ②-b) |
| 캘린더가 느림 | 날짜 필터가 적용되는지 확인(이미 최적화됨). 구글 동기화는 🔄 버튼 사용 |
| 구글 동기화 실패 | [GoogleCalendar-Setup.md](docs/GoogleCalendar-Setup.md) §7(문제 해결) |
| 발음평가에 "Speech SDK 미설치" | `conda activate myfamilyportal` → `pip install azure-cognitiveservices-speech` → 서버 재시작 (§12) |
| 포트 충돌 | `PORTAL_PORT` 환경변수로 다른 포트 지정 |

---

## 9. 상태 확인(헬스체크)
- `http://127.0.0.1:8788/api/health` → `{"ok": true, "version": "..."}`
- 구글 연결 상태: `http://127.0.0.1:8788/api/v1/calendar/status`


---

## 10. 사진 원근 크롭(그림 일기) — 선택

아이 일기의 **그림 사진 자동 원근 보정** 기능입니다. 크롭 소스는 **프로젝트에 포함되어 있어(git) 별도 clone이 필요 없습니다.**

### 10.1 필요한 것 — AI 모서리 검출(DocAligner) + OpenCV
크롭은 두 단계로 동작합니다: **모서리 4개 검출 = DocAligner(AI·ONNX)** → **원근 보정·자르기 = OpenCV**.
둘 다 `../requirements.txt`에 포함되어 있어 `pip install -r ../requirements.txt` 로 함께 설치됩니다.
- `opencv-python`(`>=4.12,<5` 고정 — 아래 주석 참고), `numpy` — 원근 보정(반드시 필요)
- `docaligner-docsaid`, `onnxruntime` — AI 모서리 검출(정확도 높음)

개별 설치도 가능합니다:
```bash
conda activate myfamilyportal
pip install "opencv-python>=4.12,<5" numpy docaligner-docsaid onnxruntime
```

> **opencv를 4.x로 고정하는 이유**: DocAligner의 의존성(capybara)이 `opencv>=4.12`를 요구하는데 **5.x는 이 앱에서 미검증**이라 requirements에서 `<5`로 고정합니다. (numpy<2.3은 opencv 4.12 제약으로 자동 적용됩니다.)

**[Windows] DocAligner AI 검출에 turbojpeg DLL 필요**

DocAligner의 의존성 사슬(capybara → PyTurboJPEG)은 Windows에서 import 시 **turbojpeg DLL**을 필요로 합니다.
1. 공식 **libjpeg-turbo** 릴리스(github.com/libjpeg-turbo/libjpeg-turbo)에서 **Windows 64비트 바이너리**를 내려받습니다.
2. 안의 `turbojpeg.dll`을 `C:\libjpeg-turbo64\bin\turbojpeg.dll` 로 복사합니다 (PyTurboJPEG의 Windows 기본 탐색 경로).
3. 설치 후 **서버를 재시작**합니다.

- **DLL이 없으면**: DocAligner import가 실패해 **자동으로 OpenCV 검출로 폴백**합니다(포털은 정상 동작, 정확도만 낮음).

- **DocAligner는 첫 사용 시 AI 모델을 자동 다운로드합니다**(인터넷 필요 · 1회만, 이후 캐시되어 빠름). 따라서 첫 사진 업로드만 조금 느릴 수 있습니다.
- `docaligner-docsaid`/`onnxruntime` 이 없으면 **내장 OpenCV 검출로 자동 폴백**합니다(동작하지만 정확도는 낮음). 둘 다 없으면 크롭 없이 원본만 저장됩니다 — 어느 경우든 포털은 정상 동작합니다.

### 10.2 동작 확인
```bash
python -c "import cv2, numpy; print('cv2', cv2.__version__, '| numpy', numpy.__version__)"
python -c "import docaligner, onnxruntime; print('DocAligner AI 준비됨')"   # 실패하면 OpenCV 검출로 폴백 — Windows면 turbojpeg DLL 부재인 경우 많음(§10.1)
```
아이 일기에서 사진을 올리면 **업로드 시 서버가 자동으로 원근 보정**해 `cropped` 이미지를 저장합니다.
보정 여부는 업로드 응답의 `crop_status`가 `ok`(보정됨) / `original_only`(원본만)로 확인할 수 있습니다.

### 10.3 (참고) 외부 PerspectiveCrop을 쓰고 싶다면
기본은 **프로젝트 내부 소스(`app/perspective_crop.py`)** 를 사용합니다. 다른 버전을 쓰려면:
- 환경변수로 경로 지정: `set PORTAL_PERSPECTIVE_CROP=D:\path\PerspectiveCrop`
- 또는 저장소 **형제 폴더** `PerspectiveCrop/`에 두면 자동으로 인식됩니다.
탐색 순서: **내장(app/) → 환경변수 → 형제 폴더**.


## 12. API 키 설정 (영어: LLM·발음평가)

영어의 **사전·번역·그림설명(LLM)** 과 **말하기 평가(Azure Speech)** 키는
**설정(⚙️) → 영어** 화면에서 넣거나, 파일로 관리할 수 있습니다.

### 파일로 넣기 (권장)
1. `docs/_cred_key.example.json` 을 **`data/secrets/_cred_key.json`** 로 복사
2. 값 채우기:
   - `llm.engine`: `groq`(권장·무료) / `gemini` / `openai` / `ollama`
   - `llm.api_key`: 해당 서비스 키 (dictionaryapi.dev 는 키 불필요)
   - `azure_speech.key` + `azure_speech.region`: Microsoft **Azure Speech**(발음평가, 월 5시간 무료)
3. 저장 후 서버 재시작

> 우선순위: **설정 화면 입력 > `_cred_key.json`**. `data/` 는 git 제외입니다.

### Azure 발음평가 — SDK 설치 (실채점에 필요)
`azure_speech` 키만으로는 부족합니다 — **서버 환경에 Speech SDK 패키지가 설치**되어 있어야 합니다:
```bash
conda activate myfamilyportal
pip install azure-cognitiveservices-speech
python -c "import azure.cognitiveservices.speech; print('OK')"    # 설치 확인
```
- **미설치면**: 영어 학습 녹음·채점이 **Groq Whisper STT "참조 점수"** + LLM 피드백으로 자동 폴백됩니다(결과 카드에 "참고: Speech SDK 미설치" 표시) — 포털 자체는 정상 동작합니다.
- **설치 후**: 서버를 재시작하고 **설정(⚙️) → 영어**에서 발음평가 엔진을 **azure**로. 다시 녹음 → 결과 카드가 Azure(종합 PronScore + Accuracy/Fluency/Completeness/Prosody 4차원 + 단어별 ErrorType·음소)로 바뀝니다.
- 설치 후 "인식 취소(Authentication error 401)"이 뜨면 키·리전 문제입니다(SDK 설치는 정상).
- 전체 아키텍처·폴백 체인·제약: [docs/Module6_녹음채점.md](docs/Module6_녹음채점.md) §9(프로덕션 설정).


---

## 12. 영어 자료 — OCR(따라읽기) / 비전(그림) / 번역 / TTS

자료관리(**🗂 자료관리 → 📖 따라 읽기**)에서 책 사진을 올리면 **OCR → 번역 → TTS** 를 자동 실행합니다.
**그림 보고 말하기**는 그림을 **비전 모델에 직접 보내** 1~5단계 설명을 만듭니다(OCR 사용 안 함).

### 12.1 OCR (사진 → 영어 텍스트) — PaddleOCR
- **PaddleOCR 전용**. GPU/CPU 중 **하나만** 설치합니다(런타임 전환 불가, 동시 설치 불가).
- **CPU만 쓸 경우**
  ```powershell
  pip install -r ../requirements-ocr-cpu.txt          # paddlepaddle==3.3.1 + paddleocr==3.7.0
  ```
  - 정확도는 GPU와 동일. 페이지당 2~8초.
  - **AMD(라이젠 등)·Intel 내장 그래픽은 CUDA가 아니어서 Paddle GPU 빌드를 쓸 수 없습니다** → CPU로. (예: Ryzen 7640HS + Radeon 760M → CPU)
  - AMD용 ROCm 빌드가 있으나 **Linux 전용**이고 Windows·내장 그래픽은 사실상 미지원.
- **GPU(NVIDIA) 설치**
  1. **내 GPU 세대 확인**(Compute Capability):
     ```powershell
     nvidia-smi                      # GPU 이름·드라이버 확인
     python -c "import torch; print(torch.cuda.get_device_capability())"   # (설치돼 있으면) sm_XX
     ```
     또는 [GPU 세대표]로 이름으로 판단(아래).
  2. **아래 표에서 내 GPU 줄의 명령**을 그대로 실행(⚠️ **내 CUDA 세대에 맞는 인덱스**여야 합니다):

     | GPU | Compute Capability | 설치 명령 |
     |---|---|---|
     | **RTX 50 시리즈**(5090/5080/**5070Ti** … Blackwell) | **sm_120** | `pip install paddlepaddle-gpu==3.2.1 -i https://www.paddlepaddle.org.cn/packages/stable/cu129/` |
     | **RTX 30/40 시리즈**(3070Ti/3080/**4090** … Ampere·Ada) | sm_86/89 | `pip install paddlepaddle-gpu==3.2.1 -i https://www.paddlepaddle.org.cn/packages/stable/cu126/` |
     | **Pascal/Volta 등 구형**(CUDA 11.x) | sm_60~70 | `pip install paddlepaddle-gpu==3.2.1 -i https://www.paddlepaddle.org.cn/packages/stable/cu118/` |

  3. **PaddleOCR 설치**:
     ```powershell
     pip install paddleocr==3.7.0
     ```
     (또는 위 두 단계를 `pip install -r ../requirements-ocr-gpu.txt` 한 번으로 — 단, 파일 안 `--extra-index-url` 의 **cu번호를 내 GPU 세대에 맞게** 수정)
  4. **GPU 인식 확인 — `works well on 1 GPU` 가 나와야 정상**:
     ```powershell
     python -c "import paddle; paddle.utils.run_check()"
     ```
     ```
     PaddlePaddle works well on 1 GPU.        ← 정상(GPU)
     (또는) PaddlePaddle is installed successfully on CPU.   ← CPU 로 잡힘
     ```

  - **Paddle 3.x 휠은 CUDA 런타임·cuDNN을 자체 포함** → 시스템 CUDA Toolkit/cuDNN 설치는 **불필요**(직접 컴파일할 때만 필요).
  - ⚠️ **RTX 50(sm_120)에 cu126/cu118을 쓰면 커널이 로드되지 않습니다**: `Mismatched GPU Architecture ... compiled for 75 80 86 89, but your current GPU is 120` / `compute capability 120 not supported` → **cu129** 로 재설치.
  - `www.paddlepaddle.org.cn` 접속이 막히면 임시로 **CPU 빌드**(`pip install paddlepaddle==3.3.1`)로 동작(정확도 동일, 속도만 차이).
  - 앱은 **기본 CPU** 로 실행합니다. GPU를 쓰려면 `PORTAL_OCR_DEVICE=gpu` 로 띄우세요(맞지 않으면 자동 CPU 폴백).
- 설치 후 **첫 OCR 호출 시 모델을 내려받습니다**(인터넷 필요).
- **모델은 프로세스당 1회만 로드됩니다**(startup 시 캐시) — 매 요청마다 재로딩하지 않습니다.
  - 그래서 첫 OCR만 몇 초 느리고, 이후에는 빠릅니다. 로그에 `Model files already exist. Using cached files.` 가 **OCR 건마다 보이면 비정상** — 서버를 재시작(코드 업데이트 후)하세요.
  - 모델이 `%USERPROFILE%\.paddlex\official_models\` 에 캐시됩니다. 재다운로드를 원할 때만 그 폴더를 지웁니다.
- **미설치면 OCR 없이 동작**(그림만 저장) → 이후 설치 후 [재처리].
- **모델 동봉/오프라인**: `python download_models.py` 로 모델을 `models/`(또는 `--cache`면 `~/.paddlex`)에 받아 둡니다. 서버는 시작 시 `models/`를 PaddleX 캐시로 복사하므로, **인터넷이 없어도** OCR이 됩니다(모델은 git 제외).
- 설정(⚙️→영어)에는 엔진 선택이 없습니다(설치 여부만 참고).

### 12.2 번역
- OCR로 뽑은 영어를 **설정한 LLM**으로 한국어 번역(영→한). LLM 키/엔드포인트는 §11 참고.
- LLM 없으면 텍스트(OCR)만 저장되고 번역은 비어 있습니다.
- **용도별 폴백**: 설정의 **공통/따라읽기/그림보고말하기** 각각 1·2·3순위(1 실패 시 2→3).

### 12.2.1 그림 보고 말하기 — 비전(vision)
- 그림 모드는 **이미지를 비전 모델로 전송**해 단계별 설명을 만듭니다(OCR 텍스트 폴백 **없음**).
- 설정(⚙️→영어→LLM→`🖼 그림보고 말하기`)에 **비전 모델**을 지정하세요:
  - **Groq**(비전): `meta-llama/llama-4-maverick-17b-128e-instruct` 또는 `meta-llama/llama-4-scout-17b-16e-instruct` (**풀네임**, 짧게 쓰면 404)
  - **자체 서버 VL**(OpenAI 호환): 엔진 `OpenAI 호환` + base_url + 비전 모델명
- **텍스트 모델**(예: `openai/gpt-oss-120b`)은 비전 미지원 → 그림 모드에서 실패합니다.

### 12.3 실행 방법
1. 서버 재시작
2. **영어 → 🗂 자료관리 → 📖 따라 읽기** → 시리즈·책 추가 → `☑ OCR → 번역 → TTS 자동` 두고 그림 업로드
3. 목록에 **OCR 영어 + 번역** 표시. 빠진 건 **트리에서 페이지 선택 → [⚙ 선택 페이지 재처리]**
4. **🎧 학습 → 📖 따라 읽기**에서 원문·번역·🔊 확인

> Tesseract 미설치·Paddle 미설치면 OCR이 실패합니다(그림만 저장). 이 경우 위 설치 후 재처리하세요.
