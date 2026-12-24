# -*- coding: utf-8 -*-
"""모듈 12 — 여행 일정 엑셀 템플릿 생성 (단계6).

앞으로 업로드하기 편한 템플릿 xlsx를 바이트로 만든다(임포터 app/trip_xlsx_import.py 형식 준수).
- 시트 1개 = 여행 1건. 시트명 = 'YYYY. M.D ~ M.D 목적지 여행' (임포터가 연도·날짜범위·도시를 추출).
- 그리드 = 날짜 헤더행(『M월 D일』) × 시간열(HH:MM) × 활동 셀(첫 줄=장소명, 이하=메모/링크/요금 자유 텍스트).
- 『사용법』시트는 임포터가 건너뛴다(연도·날짜 없음 → skip).
- 일정표 시트 하단의 '준비물' 구역(A열 항목) — 업로드 시 그 여행의 준비물 체크리스트로 자동 등록된다.
순수 openpyxl — 실행 시 파일 저장이 아니라 bytes 반환(다운로드 엔드포인트에서 사용).
"""
from __future__ import annotations

import io

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

# 시간열 기본 값 — 08:00~22:00 한 시간 단위(필요 없으면 행 삭제)
_TIMES = [f"{h:02d}:00" for h in range(8, 23)]

_HDR_FILL = PatternFill("solid", fgColor="FFE0CC")   # 파스텔 복숭아 — 앱 테마색
_TIME_FILL = PatternFill("solid", fgColor="FFF3D6")


def _usage_sheet(wb) -> None:
    ws = wb.create_sheet("사용법")
    ws.column_dimensions["A"].width = 100
    lines = [
        "여행 일정 엑셀 템플릿 사용법",
        "",
        "1) 여행 시트 추가 — 시트명 규칙: 'YYYY. M.D ~ M.D 목적지 여행' (예: 2027. 3. 1 ~ 3. 3 제주 여행)",
        "   · 시트명의 연도로 해가 결정되고, 'M.D ~ M.D' 범위와 도시명이 자동으로 추출돼요(도시 레지스트리에 있는 이름).",
        "   · 시트 1개 = 여행 1건. 여러 여행은 시트를 계속 추가하세요.",
        "",
        "2) 그리드 작성 — 첫 번째 행에 날짜 헤더, 그 왼쪽 열에 시간:",
        "   · 날짜 헤더: '3월 1일' 또는 '2027.3.1' 또는 '3.1' 형식(요일 접미 '월'은 선택).",
        "   · 시간 열: 08:00, 09:00 … 형식. 같은 시간대 셀에 여러 활동을 넣으면 줄바꿈으로 구분해요.",
        "",
        "3) 활동 셀(날짜×시간 교차 칸) — 자유 텍스트:",
        "   · 첫 줄 = 장소/활동 제목 (예: 성산일출봉)",
        "   · 둘째 줄 이후 = 메모, 네이버/카카오 지도 링크(https://...), 요금(예: 5,000원) 등",
        "   · 카테고리는 내용에서 자동 추정해요(숙소>이동>식사>관람) — 나중에 여행 탭에서 수정 가능.",
        "",
        "4) 준비물 — 일정표 시트의 맨 아래 '준비물' 구역에 A열에 항목을 한 줄씩 적으면, 업로드 시 그 여행의 체크리스트로 자동 등록돼요.",
        "",
        "5) 업로드 — 포털 여행 탭… 임포터 실행: python -m app.trip_xlsx_import <파일경로>",
        "   · 같은 시트를 다시 넣어도 중복 등록되지 않아요(멱등).",
        "",
        "※ 이 '사용법' 시트는 임포트할 때 자동으로 건너뜁니다.",
        "※ 예시 시트('2027. 3. 1 ~ 3. 3 제주 여행')의 내용은 지우고 자유롭게 채우세요.",
    ]
    for i, s in enumerate(lines, 1):
        c = ws.cell(row=i, column=1, value=s)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        if i == 1:
            c.font = Font(bold=True, size=13)


def build_template_bytes() -> bytes:
    """템플릿 xlsx 바이트 — 예시 여행 시트 1개(빈 그리드+시간열) + 사용법 시트."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "2027. 3. 1 ~ 3. 3 제주 여행"   # 예시 시트명 — 임포터 메타 파싱 형식
    dates = ["3월 1일", "3월 2일", "3월 3일"]
    # 1행: A열 '시간' 라벨 + 날짜 헤더
    hc = ws.cell(row=1, column=1, value="시간")
    hc.font = Font(bold=True); hc.fill = _HDR_FILL
    for j, d in enumerate(dates, start=2):
        c = ws.cell(row=1, column=j, value=d)
        c.font = Font(bold=True); c.fill = _HDR_FILL
        c.alignment = Alignment(horizontal="center")
        ws.column_dimensions[get_column_letter(j)].width = 28
    ws.column_dimensions["A"].width = 9
    # 시간 열 (2행부터)
    for i, t in enumerate(_TIMES, start=2):
        c = ws.cell(row=i, column=1, value=t)
        c.fill = _TIME_FILL
        c.alignment = Alignment(horizontal="center")
    # 예시 활동 2개(형식 시연 — 업로드 전 지우라고 사용법에 안내)
    ws.cell(row=3, column=2, value="김포공항 출발\nKTX/비행기 예약 확인")     # 09:00 × 3월 1일
    ws.cell(row=4, column=3, value="성산일출봉\nhttps://naver.me/example\n성인 5,000원")  # 10:00 × 3월 2일
    # 준비물 구역 — 일정표(시간 행) 아래에 빈 행 1개 두고 '준비물' 헤더 + A열 항목.
    # 여행마다 준비물이 달라서 시트별(여행별)로 넣는 방식. 업로드 시 이 여행의 체크리스트로 등록된다.
    base_row = 2 + len(_TIMES) + 1
    hc = ws.cell(row=base_row, column=1, value="준비물")
    hc.font = Font(bold=True); hc.fill = _HDR_FILL
    for i, item in enumerate(["여권·신분증", "충전기", "여행자 보험 확인", "간식·물"], start=base_row + 1):
        ws.cell(row=i, column=1, value=item)
    _usage_sheet(wb)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "여행-일정-템플릿.xlsx"
    data = build_template_bytes()
    with open(out, "wb") as f:
        f.write(data)
    print(f"saved {out} ({len(data)} bytes)")