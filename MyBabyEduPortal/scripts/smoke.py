import httpx

B = "http://127.0.0.1:8788"
c = httpx.Client(base_url=B, timeout=20)


def show(name, r):
    ok = r.status_code < 400
    body = r.text[:120].replace("\n", " ")
    print(("OK " if ok else "ERR"), name, r.status_code, body)


show("GET /", c.get("/"))
show("GET health", c.get("/api/health"))
show("home widgets", c.get("/api/v1/home/widgets"))
show("home ambient", c.get("/api/v1/home/ambient"))
show("home settings", c.get("/api/v1/home/settings"))

# calendar
show("cal events", c.get("/api/v1/calendar/events"))
show("cal add", c.post("/api/v1/calendar/events", json={"summary": "테스트 일정", "start_at": "2026-12-10T10:00"}))
show("cal keydate", c.post("/api/v1/calendar/key-dates", json={"label": "결혼기념일", "date": "2026-12-20"}))

# kid diary
r = c.post("/api/v1/diary-kid/entries", json={"diary_date": "2026-12-05", "title": "그림일기", "note": "파란 새"})
show("kid create", r)
kid = r.json()["id"]
show("kid get", c.get(f"/api/v1/diary-kid/entries/{kid}"))

# parent diary
r = c.post("/api/v1/diary-parents/entries", json={"author": "엄마", "diary_date": "2026-12-05", "title": "소풍", "body": "오늘 소풍", "mood": "😊"})
show("parent create", r)
pa = r.json()["id"]
show("parent react", c.post(f"/api/v1/diary-parents/entries/{pa}/react", json={"author": "아빠"}))
show("parent comment", c.post(f"/api/v1/diary-parents/entries/{pa}/comments", json={"author": "아빠", "body": "좋다"}))
show("parent mood", c.get("/api/v1/diary-parents/mood/monthly?month=2026-12"))

# progress
show("progress status", c.get("/api/v1/progress/status"))
show("progress add", c.post("/api/v1/progress/logs", json={"log_date": "2026-12-05", "note": "영어 10분", "minutes": 10}))

# english
show("en series", c.post("/api/v1/english/series", json={"name": "Oxford"}))
show("en book", c.post("/api/v1/english/books", json={"series_id": 1, "name": "Book1"}))
show("en page", c.post("/api/v1/english/pages", json={"book_id": 1, "page_no": 1, "ocr_text": "Hello world", "profile_id": 1}))
show("en vocab", c.post("/api/v1/english/vocabulary", json={"word": "apple", "meaning": "사과"}))
show("en gam", c.get("/api/v1/english/gamification"))
show("en llm get", c.get("/api/v1/english/settings/llm"))
show("en llm put", c.put("/api/v1/english/settings/llm", json={"engine": "groq", "order": ["groq", "local"]}))

# board
r = c.post("/api/v1/board/posts", json={"author": "엄마", "kind": "memo", "body": "오늘의 간식", "pinned": True})
show("board create", r)
show("board list", c.get("/api/v1/board/posts"))
show("board widget", c.get("/api/v1/board/widget"))

# notes
r = c.post("/api/v1/notes/docs", json={"title": "관찰 일지", "body_md": "오늘 유치원에서"})
show("notes create", r)
show("notes search", c.get("/api/v1/notes/search?q=유치원"))

# search
show("search", c.get("/api/v1/search?q=소풍"))
show("search chosung", c.get("/api/v1/search?q=ㅅㅍ"))
show("search recommend", c.get("/api/v1/search/recommend"))

# album
show("album export", c.post("/api/v1/album/export", json={"date_from": "2026-01-01", "date_to": "2026-12-31"}))
show("album list", c.get("/api/v1/album/exports"))
print("SMOKE DONE")
