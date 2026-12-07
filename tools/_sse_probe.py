# 读 5 秒 SSE，打印收到的每行事件（只统计，不刷屏）
import http.client, json, time
c = http.client.HTTPConnection("127.0.0.1", 8899, timeout=8)
c.request("GET", "/api/events", headers={"Accept": "text/event-stream", "User-Agent": "probe"})
r = c.getresponse()
print("status", r.status, r.getheader("Content-Type"))
t0 = time.time(); kinds = {}; samples = []
buf = b""
while time.time() - t0 < 5:
    ch = r.read(1)
    if not ch: break
    buf += ch
    if buf.endswith(b"\n\n"):
        s = buf.decode("utf-8", "replace"); buf = b""
        for line in s.splitlines():
            if line.startswith("data:"):
                try: m = json.loads(line[5:].strip())
                except Exception: continue
                k = m.get("k") or ("seg" if m.get("id") else "?")
                kinds[k] = kinds.get(k, 0) + 1
                if len(samples) < 8 and k in ("log", "level", "hello"): samples.append(m)
print("events", kinds)
for m in samples: print("  sample", json.dumps(m, ensure_ascii=False)[:160])
c.close()
