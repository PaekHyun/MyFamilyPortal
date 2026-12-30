# 모듈 13 — 작품 (아이의 작품 게시판)

> 상태: 구현 완료(2026-12-30). 서브탭 추가: `scripts/add_artwork_category.py`.
> 탭 이름: **작품** (아이콘 🎨) · Family 포탈 전용(포트 8990) · 백엔드: `app/modules/artworks.py` · 프론트: `app/static/js/artworks.js`
> 작성: 2026-12-30

## 1. 목적

아이의 그림·공작품·녹음·영상을 제목과 함께 기록·전시하는 게시판.
게시판 형식을 기본으로 하며, 보기 형식과 페이지당 개수는 설정에서 바꿀 수 있다.

## 2. 데이터 모델

`app/db.py`에 추가:

```sql
CREATE TABLE IF NOT EXISTS artworks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT NOT NULL DEFAULT '',
    body       TEXT NOT NULL DEFAULT '',
    author     TEXT,                    -- 만든 아이 이름/닉네임 (선택)
    created_at TEXT,
    updated_at TEXT,
    deleted_at TEXT                     -- soft 삭제
);
CREATE TABLE IF NOT EXISTS artwork_media (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    artwork_id INTEGER,
    kind       TEXT,                    -- photo / video / audio
    rel_path   TEXT,
    mime       TEXT,
    bytes      INTEGER,
    created_at TEXT
);
```

- 첨부 저장: `utils.save_upload_stream("artworks", filename, uf, str(artwork_id))` → `<저장소>/artworks/<id>/<uid>_<이름>`.
  `save_upload_stream`을 쓰는 이유: 영상은 대용량이라 통째로 메모리에 올리면 안 된다.
- 허용 MIME: 이미지(`image/*`), 영상(`video/*`), 음성(`audio/*`)만. 그 외는 415.
- 삭제: 작품 soft 삭제(`deleted_at`) → 미디어 행·파일 동시 삭제(일기장 그룹 삭제와 동일 정책). 파일 삭제는 `utils.delete_file`.

## 3. API

| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| GET | `/api/v1/artworks?page=&size=&view=` | 목록(최신순). 각 작품에 미디어 메타 포함 |
| GET | `/api/v1/artworks/{id}` | 상세(미디어 포함) |
| POST | `/api/v1/artworks` | 생성 — 제목·본문·작성자 + 첨부(멀티파트, `media` 파일 여러 개) |
| PATCH | `/api/v1/artworks/{id}` | 제목·본문·작성자 수정 |
| DELETE | `/api/v1/artworks/{id}` | soft 삭제 + 미디어 파일·행 삭제 |
| GET | `/api/v1/artworks/media/{mid}` | 미디어 서빙(사진: `file_response`, 영상·음성: `FileResponse` + Range) |

- 페이지네이션: `page`(1부터)·`size`는 서버에서 `1~100`으로 클램프. 응답은 `{items, total, page, size}`.
- `view`는 화면 전용이라 서버는 무시해도 된다(클라이언트 렌더링용). 목록 응답에 미디어가 모두 포함되면 제목형 펼침도 추가 요청이 필요 없다.

## 4. 보기 형식 (설정)

설정 키(기본값):

| 키 | 기본값 | 값 |
| --- | --- | --- |
| `artworks_view_mode` | `grid2` | `grid1` · `grid2` · `grid4` · `list` |
| `artworks_page_size` | `12` | `6` · `12` · `24` · `48` |

- **그리드(미리보기)**: 첫 미디어(사진 우선, 없으면 영상 썸네일/아이콘)를 카드로 표시. 2열/4열은 데스크톱 전용.
- **제목 나열형(`list`)**: 행 = 작은 썸네일 + 제목 + 작성자/날짜. 클릭하면 **새 창으로 이동하지 않고** 그 행 아래에 본문+미디어 전체가 펼쳐진다(아코디언, 한 번에 하나만 열림). 다시 클릭하면 접힌다.
- **모바일(≤600px)**: `grid2`·`grid4` 선택지를 숨기고, 저장된 값이 그쪽이면 `grid1`로 강제 표시한다. `grid1`·`list`만 가능하다.
- 화면 상단에는 항상 보기 형식 전환 버튼을 둬 즉시 바꿀 수 있고, 설정 탭에서도 기본값을 저장할 수 있다. (둘 다 같은 키를 쓴다 — 화면 버튼은 즉시 적용 + 설정 저장, 설정 탭은 기본값 저장.)

## 5. 페이지 이동

- 페이지네이션 컨트롤은 **맨 위**(목록 헤더 바로 아래)에 둔다. 하단에는 두지 않는다(요청 반영).
- `‹ 이전` · `1 2 3 …` · `다음 ›` + `총 N개 · 페이지당 K개` 표시.
- 페이지 변경 시 맨 위로 스크롤하지 않는다(컨트롤이 이미 위에 있으므로).

## 6. 폼

- 새 작품: 제목(필수)·본문(선택)·작성자(선택)·첨부(0개 이상, 사진/영상/음성 혼합).
- 수정: 제목·본문·작성자만. 첨부 추가/삭제는 별도 버튼으로(기존 미디어 목록에서 ✕, 새 파일 선택).
- 제목만 있는 작품도 허용(첨부 0개) — 제목형에서 본문만 펼쳐지는 형태.

## 7. 검토·제안 사항 (구현 전 확정)

1. **페이지당 개수와 열 수가 독립 설정이면 조합이 어색해진다.** 예: `grid4` + 6개 = 1.5행. 기본값은 `grid2` + 12개(6행)로 두고, 사용자는 자유롭게 조합할 수 있게 한다. 조합 제한은 두지 않는다.
2. **페이지 이동을 맨 위에만 두면** 목록이 길 때 하단에서 다음 페이지를 누르려면 다시 위로 올라가야 한다. 요청대로 맨 위에 두되, 하단에 **작은 다음 페이지 버튼 하나**만 추가하는 것을 추천한다(위 컨트롤과 동일 동작).
3. **영상 서빙**: `utils.file_response`는 파일을 통째로 메모리에 읽으므로 영상에는 쓰지 않는다. 영상·음성은 Starlette `FileResponse`(+Range 지원)로 서빙해 모바일 재생·시크를 보장한다.
4. **작성자 필드**는 게시판(`board_posts.author`)과 동일하게 두는 것을 추천한다. 없으면 "아이" 기본값.
5. **검색·필터는 1차에서 넣지 않는다.** 제목+작성자 검색은 통합 검색(모듈 9)에 `artworks` 대상을 추가하는 것으로 충분하다(별도 작업).
6. **삭제 확인**: 미디어가 있으면 confirm 문구로 "첨부 파일도 함께 삭제됩니다"를 명시한다.
7. **서브탭 추가**: `artwork_categories` 테이블 + `scripts/add_artwork_category.py <이름> [--sort N]`. 기본 시드는 유치원·미술학원(migrate 시 빈 테이블일 때만).
