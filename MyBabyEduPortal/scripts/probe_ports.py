import httpx
for base in ("http://127.0.0.1:8000", "http://127.0.0.1:8788"):
    print("==", base)
    for path in ["/api/v1/health", "/", "/static/"]:
        try:
            r = httpx.get(base + path, timeout=3)
            print(" ", path, r.status_code, len(r.content))
        except Exception as e:
            print(" ", path, "ERR", e)
