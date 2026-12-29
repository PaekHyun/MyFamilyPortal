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

# 시간열 기본 값 — 05:00~24:00 한 시간 단위(필요 없으면 행 삭제)
_TIMES = [f"{h:02d}:00" for h in range(5, 25)]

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
        "4) 준비물·맛집·숙소·경비·메모 — 일정표 맨 아래 2행 헤더 아래를 열별로 적어요(여행마다 다름):",
        "   · 1행(구간 제목): A열 준비물 / B~C열 맛집 / D~E열 숙소 / F~H열 경비 / I열 메모.",
        "   · 2행(열 제목): 준비물(항목) / 맛집(일정=날짜 | 맛집=이름) / 숙소(일정 | 숙소) / 경비(일정 | 내용 | 가격) / 메모(내용).",
        "   · A열 = 준비물: 항목을 한 줄씩 → 그 여행의 체크리스트로 등록.",
        "   · 맛집·숙소: 날짜(일정 열)는 선택이에요 — 비워도 등록돼요. 이름 첫 줄=이름, 둘째 줄=메모·지도 링크.",
        "   · 경비: 일정(날짜 선택) | 내용 | 가격(원). 일정 셀에 쓴 요금은 경비로 치지 않아요 — 경비는 여기만 적어요.",
        "   · 메모: I열에 자잘한 메모를 한 줄씩 쓰면 여행 메모장으로 저장돼요.",
        "   · 구분은 열 위치 기준이라 식당·숙소 이름이 '맛집'·'숙소'여도 괜찮아요. 시간은 쓰지 않아요.",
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
    # 하단 구역 — 일정표 아래 빈 행 1개 뒤에 2행 헤더로 구간을 구분한다.
    #   1행: A 준비물 / B~C 맛집(병합) / D~E 숙소(병합) / F~H 경비(병합) / I 메모
    #   2행: A 항목 / B 일정 / C 맛집 / D 일정 / E 숙소 / F 일정 / G 내용 / H 가격 / I 내용
    #   데이터는 3행째부터. 날짜(일정 열)는 맛집·숙소·경비 모두 선택이다.
    # 열 위치만으로 구분하므로 이름이 '맛집'·'숙소'여도 문제없다. 시간은 쓰지 않는다.
    base_row = 2 + len(_TIMES) + 1
    def _hdr(ci, label, merge_to=None):
        c = ws.cell(row=base_row, column=ci, value=label)
        c.font = Font(bold=True); c.fill = _HDR_FILL
        c.alignment = Alignment(horizontal="center")
        if merge_to and merge_to > ci:
            ws.merge_cells(start_row=base_row, start_column=ci, end_row=base_row, end_column=merge_to)
    _hdr(1, "준비물")
    _hdr(2, "맛집", 3)
    _hdr(4, "숙소", 5)
    _hdr(6, "경비", 8)
    _hdr(9, "메모")
    for ci, label in ((1, "항목"), (2, "일정"), (3, "맛집"), (4, "일정"), (5, "숙소"),
                      (6, "일정"), (7, "내용"), (8, "가격"), (9, "내용")):
        c = ws.cell(row=base_row + 1, column=ci, value=label)
        c.font = Font(bold=True); c.fill = _HDR_FILL
        c.alignment = Alignment(horizontal="center")
    ws.column_dimensions["B"].width = 12
    ws.column_dimensions["C"].width = 28
    ws.column_dimensions["D"].width = 12
    ws.column_dimensions["E"].width = 28
    ws.column_dimensions["F"].width = 12
    ws.column_dimensions["G"].width = 24
    ws.column_dimensions["H"].width = 12
    ws.column_dimensions["I"].width = 40
    data = base_row + 2
    for i, item in enumerate(["여권·신분증", "충전기", "여행자 보험 확인", "간식·물"], start=data):
        ws.cell(row=i, column=1, value=item)
    ws.cell(row=data, column=2, value="3월 1일")
    ws.cell(row=data, column=3, value="흑돼지 식당\nhttps://naver.me/example")
    ws.cell(row=data + 1, column=3, value="날짜 없는 맛집")   # 날짜 비워도 등록됨
    ws.cell(row=data + 2, column=2, value="3월 2일")
    ws.cell(row=data + 2, column=3, value="성산 카페")
    ws.cell(row=data, column=4, value="3월 1일")
    ws.cell(row=data, column=5, value="제주 호텔\nhttps://naver.me/hotel")
    ws.cell(row=data, column=6, value="3월 1일")
    ws.cell(row=data, column=7, value="렌터카 1일")
    ws.cell(row=data, column=8, value=45000)
    ws.cell(row=data, column=9, value="공항 픽업은 08:30 도착 예정")
    ws.cell(row=data + 1, column=9, value="숙소 체크인 15:00 이후")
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