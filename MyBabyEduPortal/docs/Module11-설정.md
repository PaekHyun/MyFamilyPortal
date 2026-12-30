# 모듈 11 — 설정 (⚙️) · Edu

> 상태: 구현 완료. 프론트: `app/static/js/settings.js` · 백엔드: `app/modules/settings.py`, `settings_llm.py`, `settings_nas.py`
> 탭: 일반 · 저장소 · LLM · 영어 · 성장

## 1. 일반

- JSON 내보내기/불러오기. 파일명 `mybabyeduportal-settings-<날짜>.json`. 설정 키 체계는 Family 포탈과 공유한다(동일 키를 사용해 호환).

## 2. 저장소

- 로컬(`data/files/`) 또는 NAS. NAS 선택 시 `nas_path` 아래 `<NAS 루트>/MyBabyEduPortal/files`에 저장한다(`APP_SLUG=MyBabyEduPortal`).
- 자격증명은 `data/secrets/nas.json`(`user`/`password`)에 둔다. 설정 저장 시 `net use` 연결을 테스트한다.
- 구 폴더 이전: NAS `<루트>/files`에 파일이 있고 슬러그 폴더가 비어 있을 때만 한 번 복사해 이전한다.
- NAS 이전(백그라운드)은 기존 로컬 `data/files` → `<nas_path>/MyBabyEduPortal/files` 복사다.

## 3. LLM

- 용도 탭: 공통 · 따라읽기(`read`) · 그림보고 말하기(`picture`, 비전) · 말하기 대회(`contest`) × 순위 1~3. 용도 엔진이 "없음"이면 공통으로 폴백한다.
- 성장 평가(`eval`) 순위별 테스트는 성장 탭 하단에서 수행한다.
- 테스트 엔드포인트: `POST /settings/test-llm` — `scope ∈ {common, read, picture, eval, contest}`, `rank ∈ {1,2,3}`. `picture`는 이미지를 보내 비전을 검증하고, 미지원이면 텍스트 ping으로 재검증한다.
- 설정 파일 섹션: `llm`/`llm2`/`llm3`(공통), `llm_read*`, `llm_picture*`, `llm_contest*`, `llm_eval*`. 1순위는 접미사 없음. 우선순위: DB 설정 > 파일.

## 4. 영어 · 성장

- 영어: 따라읽기/그림보고 말하기 프롬프트·단계 지침, 채점 설정 등.
- 성장: 과목(baseline), 평가 LLM(`llm_eval*`), 평가 스케줄.
- 이 탭들은 Family 포탈에는 없다.
