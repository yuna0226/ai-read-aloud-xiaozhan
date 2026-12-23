#!/usr/bin/env python3
"""朗读小站 · 文库：在本机运行的小网站。拖入 Word / PDF / MD / TXT，按章节生成朗读，边听边看高亮。
用法：python3 server.py [--library 文件夹] [--port 8780]   然后用浏览器打开 http://127.0.0.1:8780
默认文库在 ~/Documents/朗读小站文库（不在仓库里，导入的真实文档不会被公开）。--demo 用仓库里的虚构示例文库。
只监听本机 127.0.0.1，别人访问不到。"""
import base64, json, re, time, uuid, threading, asyncio, pathlib, queue, shutil, argparse, mimetypes, sys, hashlib
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, unquote

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import read as R
import importer as I
import rewrite as W

VERSION, MAX_CHARS, MAX_UPLOAD = 6, 20000, 80 * 1024 * 1024
VOICES = {"zh-CN-XiaoxiaoNeural": "晓晓（女，温暖）", "zh-CN-XiaoyiNeural": "晓伊（女，活泼）", "zh-CN-YunxiNeural": "云希（男，阳光）",
          "zh-CN-YunjianNeural": "云健（男，有激情）", "zh-CN-YunxiaNeural": "云夏（男孩，可爱）", "zh-CN-YunyangNeural": "云扬（男，新闻播音）",
          "en-US-AvaMultilingualNeural": "Ava（女，亲切）", "en-US-EmmaMultilingualNeural": "Emma（女，开朗）",
          "en-US-AndrewMultilingualNeural": "Andrew（男，温和自信）", "en-US-BrianMultilingualNeural": "Brian（男，随意）",
          "zh-TW-HsiaoChenNeural": "晓臻（女，台湾口音）", "zh-TW-HsiaoYuNeural": "晓雨（女，台湾口音）",
          "zh-CN-liaoning-XiaobeiNeural": "晓北（女，东北口音）"}      # 每个声音都有一段试听：web/voices/<编号>.mp3
JOBS, BOOKS = {}, {}            # 单章任务、整本任务
LOCK = threading.Lock()
TO_REWRITE, TO_VOICE, FAILS = queue.Queue(), queue.Queue(), []      # 目录里点「提前准备」的章节：先排队改写，改好的再排队合成声音
SKIP = re.compile(r"^[\d.、\s]*(参考文献|视频索引|索引|目录|references|bibliography|acknowledg)", re.I)      # 整本生成时跳过：念出来没意义
SAFE = re.compile(r"^[\w.\-]+$")
LIB = HERE / "library"

def chapters(src: str):
    parts = [p for p in re.split(r"(?m)^(?=## )", src) if p.strip()]
    if len(parts) > 1 and len(parts[0].strip().splitlines()) == 1 and parts[0].lstrip().startswith("# "): parts = parts[1:]   # 只有一行大标题的开头不算一章
    if not parts: parts = [src]
    out = []
    for p in parts:
        first = p.strip().splitlines()[0]
        out.append({"title": re.sub(r"^#+\s*", "", first)[:40] or "（无标题）", "text": p})
    return out

def doc_dir(did):
    if not SAFE.match(did) or not (LIB / did).is_dir(): raise KeyError(did)
    return LIB / did

def audio_info(d: pathlib.Path, ci: int):
    res = []
    for f in sorted((d / "audio").glob(f"ch{ci}-*.mp3")):
        parts = f.stem.split("-")                    # ch0-rules-Xiaoxiao
        tl = f.with_suffix(".timeline.json")
        secs = 0
        if tl.exists():
            try: secs = json.loads(tl.read_text(encoding="utf-8"))[-1]["t1"]
            except Exception: pass
        res.append({"file": f.name, "mode": parts[1], "voice": parts[2], "seconds": round(secs)})
    return res

def doc_summary(d: pathlib.Path, full=False):
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    src = (d / "source.md").read_text(encoding="utf-8")
    chs = chapters(src)
    items = []
    for i, c in enumerate(chs):
        items.append({"i": i, "title": re.sub(r"\*\*|`", "", c["title"]), "chars": len(c["text"]),
                      "has_rewrite": (d / f"rewritten_{i}.md").exists(), "audios": audio_info(d, i)})
        items[-1]["en"] = R.is_english(c["text"])
        if JOBS.get((d.name, i), {}).get("state") in ("queued", "running"): items[-1]["job"] = True      # 刷新页面后还能接着显示进度
        items[-1]["todo"] = len(c["text"]) <= MAX_CHARS and not SKIP.match(c["title"]) and not any(a["mode"] == "rewritten" for a in items[-1]["audios"])
    pf = d / "progress.json"
    try: progress = json.loads(pf.read_text(encoding="utf-8")) if pf.exists() else {}
    except ValueError: progress = {}
    return {"id": d.name, "title": meta["title"], "created": meta["created"], "kind": meta.get("kind", "MD"), "chars": len(src),
            "lang": "en" if R.is_english(src) else "zh", "progress": progress, "chapters": items}

def add_doc(title, text, kind):
    """放进文库。内容一模一样的不重复放，直接返回原来那本。"""
    text = text.strip() + "\n"; h = hashlib.sha256(text.encode()).digest()
    for d in LIB.iterdir():
        if (d / "meta.json").exists() and hashlib.sha256((d / "source.md").read_bytes()).digest() == h: return {**doc_summary(d), "duplicate": True}
    d = LIB / (time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]); (d / "audio").mkdir(parents=True)
    (d / "source.md").write_text(text, encoding="utf-8")
    (d / "meta.json").write_text(json.dumps({"title": title[:120], "created": time.strftime("%Y-%m-%d %H:%M"), "kind": kind}, ensure_ascii=False), encoding="utf-8")
    return doc_summary(d)

def claim(d, ci):
    """占住这一章，避免同时做两次。"""
    with LOCK:
        if JOBS.get((d.name, ci), {}).get("state") == "running": return False
        JOBS[(d.name, ci)] = {"state": "running", "stage": "voice", "t": time.time()}; return True

def make_rewrite(d, ci, text):
    def progress(done, total): JOBS[(d.name, ci)].update(stage="rewrite", done=done, total=total)
    if len(text) > MAX_CHARS: raise ValueError(f"这一章 {len(text)} 字，超过一次 {MAX_CHARS} 字的上限")
    new, result = W.rewrite(text, progress)
    (d / f"rewritten_{ci}.md").write_text(new + "\n", encoding="utf-8")
    (d / f"rewritten_{ci}.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    JOBS[(d.name, ci)].update(stage="voice")

def run_book(d, voice, rate):
    """整本：一章一章改写并生成，已经有改写版朗读的跳过。"""
    B = BOOKS[d.name]
    try:
        for c in B["todo"]:
            if B["stop"]: break
            B["ch"] = c
            if claim(d, c):
                run_synth(d, c, "rewritten", voice, rate)
                if JOBS[(d.name, c)]["state"] == "error": B["failed"].append(c); B["msg"] = JOBS[(d.name, c)]["msg"]
                if len(B["failed"]) >= 2 and B["failed"][-2:] == B["todo"][B["done"] - 1:B["done"] + 1]: break      # 连着两章失败就停，多半是额度或网络
            B["done"] += 1
    finally: B["state"] = "done"

def prep_failed(key, msg):
    """连着两章没做成（多半是额度或网络），后面排队的就不再试，退回没做的状态。"""
    if not (LIB / key[0]).is_dir(): JOBS.pop(key, None); return      # 书已经删了，不算失败
    FAILS.append(key)
    if len(FAILS) >= 2:
        n = 0
        with LOCK:
            for k in [k for k, j in list(JOBS.items()) if j["state"] == "queued"]: del JOBS[k]; n += 1
        FAILS.clear()
        if n: msg += f"（后面排队的 {n} 章先停了，稍后再点）"
    JOBS[key] = {"state": "error", "msg": msg, "t": time.time()}

def rewrite_worker():
    """一次改写一章；改好就交给 voice_worker，自己接着改下一章，这样改写和合成声音可以同时进行。"""
    while True:
        d, ci, voice, job = TO_REWRITE.get(); key = (d.name, ci)
        with LOCK:
            if JOBS.get(key) is not job: continue      # 排队时被取消了，或者已经在那一章里直接点了生成
            job.update(state="running", stage="rewrite")
        try:
            if not (d / f"rewritten_{ci}.md").exists():
                make_rewrite(d, ci, chapters((d / "source.md").read_text(encoding="utf-8"))[ci]["text"])
            job["stage"] = "voice"; TO_VOICE.put((d, ci, voice, job))
        except (Exception, SystemExit) as e: prep_failed(key, str(e))

def voice_worker():
    while True:
        d, ci, voice, job = TO_VOICE.get(); key = (d.name, ci)
        run_synth(d, ci, "rewritten", voice, "+0%")
        if JOBS[key]["state"] == "error": prep_failed(key, JOBS[key]["msg"])
        else: FAILS.clear()

def run_synth(d: pathlib.Path, ci: int, mode: str, voice: str, rate: str, redo=False):
    key = (d.name, ci)
    try:
        src = (d / "source.md").read_text(encoding="utf-8")
        text = chapters(src)[ci]["text"]
        rewritten = False
        if mode == "rewritten":
            rp = d / f"rewritten_{ci}.md"
            if redo or not rp.exists(): make_rewrite(d, ci, text)
            text, rewritten = rp.read_text(encoding="utf-8"), True
        if len(text) > MAX_CHARS: raise ValueError(f"这一章 {len(text)} 字，超过 {MAX_CHARS} 字，请先在文档里加 ## 小标题拆开")
        vtag = voice.split("-")[-1].replace("Neural", "")
        out = d / "audio" / f"ch{ci}-{mode}-{vtag}.mp3"
        asyncio.run(R.render(text, voice, rate, out, raw=(mode == "raw"), title=chapters(src)[ci]["title"], rewritten=rewritten))
        JOBS[key] = {"state": "done", "t": time.time()}
    except (Exception, SystemExit) as e:
        JOBS[key] = {"state": "error", "msg": str(e), "t": time.time()}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")
    def serve_file(self, path: pathlib.Path):
        if not path.exists(): return self.send_json({"error": "not found"}, 404)
        data = path.read_bytes(); ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        rng = self.headers.get("Range"); start, end, code = 0, len(data) - 1, 200
        if rng and (m := re.match(r"bytes=(\d*)-(\d*)", rng)):
            if m.group(1): start = int(m.group(1))
            if m.group(2): end = min(int(m.group(2)), len(data) - 1)
            code = 206
        chunk = data[start:end + 1]
        self.send_response(code); self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text") else ""))
        self.send_header("Accept-Ranges", "bytes"); self.send_header("Content-Length", str(len(chunk)))
        if code == 206: self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.end_headers()
        try: self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError): pass      # 浏览器中途换了位置或关了页面

    def route(self, method):
        u = urlparse(self.path).path; p = [x for x in u.split("/") if x]
        host, origin = self.headers.get("Host", ""), self.headers.get("Origin")
        if host.split(":")[0] not in ("127.0.0.1", "localhost") or (origin and origin != "http://" + host):
            return self.send_json({"error": "只接受这台电脑上本页面的请求"}, 403)      # 防止别的网站偷偷操作文库
        try:
            if u == "/api/version": return self.send_json({"version": VERSION})
            if u == "/api/import" and method == "POST":            # 请求体就是文件本身，文件名在请求头里
                n = int(self.headers.get("Content-Length") or 0)
                if n > MAX_UPLOAD: self.close_connection = True; return self.send_json({"error": "文件超过 80 MB，太大了"}, 413)
                data = self.rfile.read(n)
                try: r = I.load(unquote(self.headers.get("X-Filename", "")), data)
                except I.ImportFail as e: return self.send_json({"error": str(e)}, 400)
                return self.send_json(add_doc(r["title"], r["text"], r["kind"]))
            if u == "/api/clip" and method == "POST":              # 边听边换声音：先念正在听的那一小段
                b = self.body(); text, voice, rate, kind = (b.get("text") or "").strip(), b.get("voice"), b.get("rate", "+0%"), b.get("kind", "para")
                if not text or len(text) > 5000 or voice not in VOICES or kind not in R.STYLE or not re.fullmatch(r"[+-]\d{1,2}%", rate): return self.send_json({"error": "参数不对"}, 400)
                mp3, sents = asyncio.run(R.clip(text, voice, rate, kind))
                return self.send_json({"audio": base64.b64encode(mp3).decode(), "sents": sents})
            if method == "GET" and (u == "/" or u == "/index.html"): return self.serve_file(HERE / "web" / "index.html")
            if method == "GET" and len(p) == 2 and p[0] == "voices" and p[1].endswith(".mp3") and SAFE.match(p[1]): return self.serve_file(HERE / "web" / "voices" / p[1])
            if p[:2] != ["api", "docs"] and p[:1] == ["api"] and p[1:2] == ["voices"]: return self.send_json(VOICES)
            if p[:2] == ["api", "docs"]:
                if len(p) == 2:
                    if method == "GET":
                        docs = [doc_summary(d) for d in sorted(LIB.iterdir()) if (d / "meta.json").exists()]
                        return self.send_json(sorted(docs, key=lambda x: x["created"], reverse=True))
                    if method == "POST":
                        b = self.body(); text = (b.get("text") or "").strip()
                        if not text: return self.send_json({"error": "文档是空的"}, 400)
                        title = (b.get("title") or "").strip()
                        if not title:
                            m = re.search(r"(?m)^#\s+(.+)$", text); title = m.group(1).strip() if m else text.splitlines()[0][:30]
                        return self.send_json(add_doc(title, I.split_long(I.from_markdown(text)[1]), "粘贴"))
                d = doc_dir(p[2])
                if len(p) == 3:
                    if method == "GET": return self.send_json(doc_summary(d))
                    if method == "DELETE":
                        with LOCK:
                            for k in [k for k, j in list(JOBS.items()) if k[0] == d.name and j["state"] == "queued"]: del JOBS[k]
                        shutil.rmtree(d); return self.send_json({"ok": True})
                    if method == "PUT":                             # 改书名
                        t = (self.body().get("title") or "").strip()
                        if not t: return self.send_json({"error": "书名不能是空的"}, 400)
                        meta = json.loads((d / "meta.json").read_text(encoding="utf-8")); meta["title"] = t[:120]
                        (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8"); return self.send_json({"ok": True})
                if len(p) == 4 and p[3] == "progress" and method == "PUT":   # 听到哪了
                    b = self.body(); heard = sorted({int(x) for x in b.get("heard", [])})
                    if not SAFE.match(str(b.get("file", ""))): raise KeyError("文件名")
                    (d / "progress.json").write_text(json.dumps({"ch": int(b["ch"]), "file": b["file"], "t": round(float(b["t"]), 1), "heard": heard, "at": int(time.time())}), encoding="utf-8")
                    return self.send_json({"ok": True})
                if len(p) == 4 and p[3] == "book":                            # 整本改写并生成
                    B = BOOKS.get(d.name)
                    if method == "GET": return self.send_json(B or {"state": "idle"})
                    if method == "DELETE":
                        if B: B["stop"] = True
                        return self.send_json({"ok": True})
                    if method == "POST":
                        b = self.body(); voice = b.get("voice", "zh-CN-XiaoxiaoNeural")
                        if voice not in VOICES: return self.send_json({"error": "参数不对"}, 400)
                        if B and B["state"] == "running": return self.send_json({"error": "这本已经在做了"}, 409)
                        todo = [c["i"] for c in doc_summary(d)["chapters"] if c["todo"]]
                        BOOKS[d.name] = {"state": "running", "todo": todo, "done": 0, "ch": None, "failed": [], "msg": "", "stop": False}
                        threading.Thread(target=run_book, args=(d, voice, b.get("rate", "+0%")), daemon=True).start()
                        return self.send_json(BOOKS[d.name])
                if len(p) >= 5 and p[3] == "ch":
                    ci = int(p[4]); src = (d / "source.md").read_text(encoding="utf-8"); chs = chapters(src)
                    if ci >= len(chs): raise KeyError("章节")
                    if len(p) == 5 and method == "GET":
                        rp, cp = d / f"rewritten_{ci}.md", d / f"rewritten_{ci}.json"
                        prompt = (HERE / "改写提示词.md").read_text(encoding="utf-8") + "\n" + chs[ci]["text"]
                        return self.send_json({"source": chs[ci]["text"], "spoken": R.blocks_of(chs[ci]["text"]),
                                               "rewritten": rp.read_text(encoding="utf-8") if rp.exists() else "", "en": R.is_english(chs[ci]["text"]),
                                               "check": json.loads(cp.read_text(encoding="utf-8")) if cp.exists() and rp.exists() else None, "prompt": prompt})
                    if len(p) == 6 and p[5] == "rewritten":
                        if method == "PUT":
                            t = (self.body().get("text") or "").strip()
                            rp = d / f"rewritten_{ci}.md"
                            if t: rp.write_text(t + "\n", encoding="utf-8")
                            elif rp.exists(): rp.unlink()
                            (d / f"rewritten_{ci}.json").unlink() if (d / f"rewritten_{ci}.json").exists() else None      # 手改过，旧的核对结果作废
                            return self.send_json({"ok": True})
                    if len(p) == 6 and p[5] == "synth":
                        if method == "POST":
                            b = self.body(); mode = b.get("mode", "rules"); voice = b.get("voice", "zh-CN-XiaoxiaoNeural")
                            if mode not in ("rules", "rewritten", "raw") or voice not in VOICES: return self.send_json({"error": "参数不对"}, 400)
                            if not claim(d, ci): return self.send_json({"error": "正在生成，请稍等"}, 409)
                            threading.Thread(target=run_synth, args=(d, ci, mode, voice, b.get("rate", "+0%"), bool(b.get("redo"))), daemon=True).start()
                            return self.send_json({"ok": True})
                        if method == "GET": return self.send_json(JOBS.get((d.name, ci), {"state": "idle"}))
                    if len(p) == 6 and p[5] == "prep":                    # 提前准备：排队，一章一章做
                        key = (d.name, ci)
                        if method == "POST":
                            voice = self.body().get("voice")
                            if voice not in VOICES: return self.send_json({"error": "参数不对"}, 400)
                            if len(chs[ci]["text"]) > MAX_CHARS: return self.send_json({"error": "这一章超过 2 万字，生成不了"}, 400)
                            with LOCK:
                                if JOBS.get(key, {}).get("state") in ("queued", "running"): return self.send_json({"ok": True})
                                job = JOBS[key] = {"state": "queued", "t": time.time()}
                            TO_REWRITE.put((d, ci, voice, job)); return self.send_json({"ok": True})
                        if method == "DELETE":                             # 只能取消还没轮到的
                            with LOCK:
                                ok = JOBS.get(key, {}).get("state") == "queued"
                                if ok: del JOBS[key]
                            return self.send_json({"ok": ok})
                if len(p) == 5 and p[3] == "audio":
                    f = d / "audio" / p[4]
                    if not SAFE.match(p[4]): raise KeyError("文件名")
                    if method == "GET": return self.serve_file(f)
                    if method == "DELETE":
                        for ext in (".mp3", ".timeline.json", ".html"):
                            g = f.with_name(f.name[:-4] + ext) if f.name.endswith(".mp3") else f
                            if g.exists(): g.unlink()
                        return self.send_json({"ok": True})
            self.send_json({"error": "没有这个页面"}, 404)
        except KeyError as e: self.send_json({"error": f"找不到：{e}"}, 404)
        except Exception as e: self.send_json({"error": str(e)}, 500)
    def do_GET(self): self.route("GET")
    def do_POST(self): self.route("POST")
    def do_PUT(self): self.route("PUT")
    def do_DELETE(self): self.route("DELETE")

def main():
    global LIB
    ap = argparse.ArgumentParser(); ap.add_argument("--library", default=""); ap.add_argument("--port", type=int, default=8780)
    ap.add_argument("--demo", action="store_true", help="用仓库里的虚构示例文库")
    a = ap.parse_args()
    LIB = HERE / "demo_library" if a.demo else pathlib.Path(a.library or "~/Documents/朗读小站文库").expanduser()
    LIB.mkdir(parents=True, exist_ok=True)
    for w in (rewrite_worker, voice_worker): threading.Thread(target=w, daemon=True).start()
    print(f"文库：{LIB}\n打开 http://127.0.0.1:{a.port}")
    ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()

if __name__ == "__main__":
    main()
