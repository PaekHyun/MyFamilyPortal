import io
import httpx
from PIL import Image

B = "http://127.0.0.1:8788"
c = httpx.Client(base_url=B, timeout=20)

# 일정 생성 → 첨부 업로드 → 조회 → 서빙 → 삭제
r = c.post("/api/v1/calendar/events", json={"summary": "첨부 테스트", "start_at": "2026-12-25T10:00"})
eid = r.json()["id"]
print("create:", r.status_code, eid)

buf = io.BytesIO()
Image.new("RGB", (300, 200), (200, 120, 60)).save(buf, format="PNG")
r = c.post(f"/api/v1/calendar/events/{eid}/attachments", files={"files": ("party.png", buf.getvalue(), "image/png")})
print("upload att:", r.status_code, r.text[:160])
aid = r.json()["attachments"][0]["id"]

d = c.get(f"/api/v1/calendar/events/{eid}").json()
print("event.attachments:", [(a["id"], a["file_name"]) for a in d["attachments"]])

r = c.get(f"/api/v1/calendar/attachments/{aid}")
print("serve att:", r.status_code, "cl:", r.headers.get("content-length"), "got:", len(r.content), "match:", r.headers.get("content-length") == str(len(r.content)))

# 목록에 attachments 포함 확인
lst = c.get("/api/v1/calendar/events").json()["events"]
print("list has attachments:", any(e["id"] == eid and e["attachments"] for e in lst))

r = c.delete(f"/api/v1/calendar/attachments/{aid}")
print("del att:", r.status_code)
print("CAL ATTACH DONE")
