import httpx

B = "http://127.0.0.1:8788"
c = httpx.Client(base_url=B, timeout=20)

print("status:", c.get("/api/v1/calendar/status").status_code, c.get("/api/v1/calendar/status").json())
r = c.get("/api/v1/calendar/oauth/start", follow_redirects=False)
print("oauth/start (미설정):", r.status_code, r.text[:80])
r = c.get("/api/v1/calendar/calendars")
print("calendars (미인증):", r.status_code, r.text[:100])
r = c.post("/api/v1/calendar/sync?calendar=main")
print("sync (미인증):", r.status_code, r.text[:100])
print("GCAL SMOKE DONE")
