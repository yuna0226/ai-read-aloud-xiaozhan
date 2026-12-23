"""提前准备（目录里的下载图标）的排队自测：用假的改写和假的声音，不联网。运行：.venv/bin/python test_queue.py"""
import json, pathlib, tempfile, threading, time, urllib.request
from http.server import ThreadingHTTPServer
import server as S
LOG, FAIL, ok, n = [], set(), 0, 0
def fake_rewrite(text, progress):
    name = text.split("\n")[0]; LOG.append(("改写", name, time.time())); progress(0, 1); time.sleep(.4)
    if any(f in name for f in FAIL): raise RuntimeError("额度用完")
    return text, {"miss": [], "hedges": [], "ratio": 1}
async def fake_render(text, voice, rate, out, **k):
    LOG.append(("声音", text.split("\n")[0], time.time())); time.sleep(.4)
    out.write_bytes(b"x"); out.with_suffix(".timeline.json").write_text(json.dumps([{"b": 0, "text": "x", "kind": "para", "t0": 0, "t1": 5}]))
S.W.rewrite, S.R.render = fake_rewrite, fake_render
S.LIB = pathlib.Path(tempfile.mkdtemp())
for w in (S.rewrite_worker, S.voice_worker): threading.Thread(target=w, daemon=True).start()
srv = ThreadingHTTPServer(("127.0.0.1", 0), S.H); threading.Thread(target=srv.serve_forever, daemon=True).start()
def api(m, u, b=None):
    r = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}{u}", method=m, data=json.dumps(b).encode() if b is not None else None)
    try: return json.loads(urllib.request.urlopen(r).read())
    except urllib.error.HTTPError as e: return {"code": e.code, **json.loads(e.read())}
def check(name, cond):
    global ok, n; n += 1; ok += bool(cond); print("✓" if cond else "✗", name)
V = {"voice": "zh-CN-XiaoxiaoNeural"}
def book(t, k=5): return api("POST", "/api/docs", {"title": t, "text": f"# {t}\n\n" + "\n\n".join(f"## {t}第{i}章\n\n内容{i}。" for i in range(k))})["id"]
st = lambda d, i: api("GET", f"/api/docs/{d}/ch/{i}/synth")["state"]
prep = lambda d, i: api("POST", f"/api/docs/{d}/ch/{i}/prep", V)
def wait(d, ids, t=15):
    e = time.time() + t
    while time.time() < e and any(st(d, i) in ("queued", "running") for i in ids): time.sleep(.05)

d = book("甲"); t0 = time.time()
for i in (2, 0, 1): prep(d, i)
prep(d, 0)      # 连点两次
time.sleep(.1); check("第一章在做，后面的在排队", [st(d, i) for i in (2, 0, 1)] == ["running", "queued", "queued"])
check("书单里标出正在准备的章节", [bool(c.get("job")) for c in api("GET", f"/api/docs/{d}")["chapters"]] == [True, True, True, False, False])
wait(d, (0, 1, 2)); took = time.time() - t0
check("按点的先后顺序改写", [x[1][-2] for x in LOG if x[0] == "改写"] == ["2", "0", "1"])
check("连点两次只做一次", len(LOG) == 6)
check(f"改写和合成声音同时进行（{took:.1f} 秒，一个一个做要 2.4 秒）", took < 2.1)
check("做好后有改写稿朗读", all(c["audios"] and not c["todo"] for c in api("GET", f"/api/docs/{d}")["chapters"][:3]))

d = book("乙"); LOG.clear()
for i in range(3): prep(d, i)
time.sleep(.1); check("排队中的能取消", api("DELETE", f"/api/docs/{d}/ch/1/prep")["ok"] and st(d, 1) == "idle")
check("正在做的不能取消", not api("DELETE", f"/api/docs/{d}/ch/0/prep")["ok"])
check("排队中的能在章节里直接开始", api("POST", f"/api/docs/{d}/ch/2/synth", {**V, "mode": "rewritten"}).get("ok") and st(d, 2) == "running")
wait(d, (0, 1, 2)); time.sleep(.6); check("插队的只做一次，取消的没做", sorted(x[1][-2] for x in LOG if x[0] == "改写") == ["0", "2"])

d = book("丙"); LOG.clear(); FAIL |= {"丙第0", "丙第1"}
for i in range(5): prep(d, i)
wait(d, range(5)); j = api("GET", f"/api/docs/{d}/ch/1/synth")
check("连着两章失败，后面的先停", [st(d, i) for i in range(5)] == ["error", "error", "idle", "idle", "idle"] and "后面排队的 3 章" in j["msg"])
FAIL.clear(); prep(d, 0); wait(d, (0,)); check("失败的能再点一次", st(d, 0) == "done")

d, e = book("丁"), book("戊"); LOG.clear()
for i in range(3): prep(d, i)
prep(e, 0); time.sleep(.1); api("DELETE", f"/api/docs/{d}"); wait(e, (0,)); check("删掉正在排队的书，不影响别的书", st(e, 0) == "done")

(S.LIB / e / "source.md").write_text("## 长\n" + "字" * 20001 + "\n\n## 短\n短", encoding="utf-8")
check("超过 2 万字不收", api("POST", f"/api/docs/{e}/ch/0/prep", V).get("code") == 400)
check("没有的声音不收", api("POST", f"/api/docs/{e}/ch/1/prep", {"voice": "x"}).get("code") == 400)
print(f"{ok}/{n}")
