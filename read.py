#!/usr/bin/env python3
"""朗读小站 v2：Markdown 文档 → 口语稿 → 微软神经网络声音 → 带停顿的 mp3 + 逐句时间轴 + 可点击的播放页。

用法：
  read.py 文档.md                      # 整篇合成一个 mp3（+ 时间轴 + 同名 .html 播放页）
  read.py 文档.md --split              # 按 ## / ### 小节各出一套
  read.py 文档.md --raw                # 不做口语化，原样念（对照用）
  read.py 文档.md --text-only          # 只看口语稿，不合成
  read.py 文档.md --voice zh-CN-YunxiNeural --rate +10%
"""
import re, sys, json, asyncio, argparse, pathlib, subprocess, tempfile, html

HERE = pathlib.Path(__file__).resolve().parent
NUM = "零一二三四五六七八九"
UNIT_LIANG = "个条位天次种名只份篇块本件张"   # 2 在这些量词前读「两」

# ---------- 数字 ----------
def digits(s: str) -> str:
    return "".join(NUM[int(c)] for c in s)

def cn_int(n: int, liang=False) -> str:
    if n < 10:
        return "两" if (n == 2 and liang) else NUM[n]
    if n < 100:
        t, o = divmod(n, 10)
        return ("" if t == 1 else NUM[t]) + "十" + (NUM[o] if o else "")
    if n < 10000:
        out, zero = "", False
        for d, u in zip(f"{n:04d}", ["千", "百", "十", ""]):
            d = int(d)
            if d == 0:
                zero = out != ""
            else:
                if zero: out += "零"; zero = False
                out += NUM[d] + u
        if liang and out[:2] in ("二百", "二千"): out = "两" + out[1:]
        return out
    if n >= 10**8: return digits(str(n))
    w, r = divmod(n, 10000)
    s = cn_int(w) + "万"
    if r: s += ("零" if r < 1000 else "") + cn_int(r)
    return s

def numbers(t: str) -> str:
    t = re.sub(r"(?<=\d) +(?=[\u4e00-\u9fff%])|(?<=[\u4e00-\u9fff]) +(?=\d)", "", t)   # 数字和汉字之间的空格
    t = re.sub(r"(?<=\d)\s*[–—-]\s*(?=\d)", "到", t)                        # 20–30 → 20到30
    t = re.sub(r"(\d{4})\s*年", lambda m: digits(m.group(1)) + "年", t)       # 2026 年 → 二零二六年
    t = re.sub(r"(\d+)\.(\d+)%", lambda m: "百分之" + cn_int(int(m.group(1))) + "点" + digits(m.group(2)), t)
    t = re.sub(r"(\d+)%", lambda m: "百分之" + cn_int(int(m.group(1))), t)
    t = re.sub(r"(\d+)\.(\d+)", lambda m: cn_int(int(m.group(1))) + "点" + digits(m.group(2)), t)
    def generic(m):
        s, nxt = m.group(0), m.string[m.end():m.end() + 1]
        if len(s) == 4 and 1900 <= int(s) <= 2100 and nxt not in "个条人份元块位": return digits(s)
        if len(s) > 1 and s[0] == "0": return digits(s)                        # 编号 007
        if len(s) > 8: return digits(s)
        return cn_int(int(s), liang=nxt != "" and nxt in UNIT_LIANG)
    return re.sub(r"\d+", generic, t)

# ---------- 口语化 ----------
def load_pronounce():
    """读音表.txt：每行「原词=替换词」，纠正多音字 / 专名；# 开头是注释。"""
    p = HERE / "读音表.txt"
    pairs = []
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                a, b = line.split("=", 1); pairs.append((a.strip(), b.strip()))
    return pairs

def is_english(t: str) -> bool:
    """字母够多、汉字很少，就当英文文档：不做中文数字规则，用英文声音。"""
    en, cn = len(re.findall(r"[A-Za-z]", t)), len(re.findall(r"[\u4e00-\u9fff]", t))
    return en >= 20 and cn * 5 < en

def spoken_en(md: str, keep_cite=False) -> str:
    t = re.sub(r"https?://[^\s)]+", "", md)
    t = re.sub(r"^#{1,6}\s*(.+?)\s*$", lambda m: m.group(1) + ("" if m.group(1)[-1] in ".?!:" else "."), t, flags=re.M)
    t = re.sub(r"\*\*(.+?)\*\*|`([^`]*)`", lambda m: m.group(1) or m.group(2) or "", t)
    t = re.sub(r"^\s*[-*]\s+", "", t, flags=re.M)
    if not keep_cite: t = re.sub(r"\s*\([^()]*\b(?:1[89]|20)\d{2}[a-z]?\b[^()]*\)", "", t)      # (示例作者, 2017; Example, 2019)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", t)).strip()

def spoken(md: str, keep_cite=False, en=None) -> str:
    if is_english(md) if en is None else en: return spoken_en(md, keep_cite)
    t = md
    t = re.sub(r"https?://[^\s）)]+", "", t)
    t = re.sub(r"\(\s*见\s*\)|（\s*见\s*）", "", t)
    t = re.sub(r"^#{1,6}\s*\d+\.?\s*", "", t, flags=re.M)
    t = re.sub(r"^#{1,6}\s*(.+)$", r"\1。", t, flags=re.M)
    t = re.sub(r"\*\*(.+?)\*\*[：:]?\s*", r"\1，", t)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"^\s*[-*]\s*", "", t, flags=re.M)
    t = re.sub(r"^\s*\d+\.\s*", "", t, flags=re.M)
    if not keep_cite:                                          # 括号里的出处，如（示例作者, 2017）
        t = re.sub(r"（[^）]*\d{4}[^）]*）", "", t)
        t = re.sub(r"\([^)]*\d{4}[^)]*\)", "", t)
    t = re.sub(r"（第(\d+)节）", lambda m: "，第" + cn_int(int(m.group(1))) + "节，", t)
    t = re.sub(r"约(?=\d)", "大约", t)
    t = numbers(t)
    t = t.replace("。，", "。").replace("：，", "，")
    t = re.sub(r"[「」]", "", t).replace("；", "。")
    for a, b in load_pronounce(): t = t.replace(a, b)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n+", "\n", t)
    out = []
    for para in t.split("\n"):
        para = para.strip()
        if not para: continue
        for s in re.split(r"(?<=[。！？])", para):
            while len(s) > 90 and "，" in s[40:]:                # 只拆特别长的句子
                i = s.index("，", 40); out.append(s[:i] + "，"); s = s[i + 1:].strip()
            if s.strip(): out.append(s.strip())
        out.append("")
    return re.sub(r"。。+", "。", "\n".join(out)).strip()

def blocks_from_rewritten(text: str):
    """改写稿格式：一行一段；以 # 开头的行是标题；以 - 开头的是列表项。已经是口语，不再做规则处理。"""
    res, en = [], is_english(text)
    for line in text.splitlines():
        s = line.strip()
        if not s: continue
        kind = "heading" if s.startswith("#") else ("item" if s.startswith("- ") else "para")
        s = s.lstrip("#- ").strip(); res.append((kind, s if en else numbers(s)))
    return res

def blocks_of(md: str, raw=False, keep_cite=False):
    """按行拆成 (类型, 文字)：heading / item / para，用来决定停顿长短和语速。"""
    res, en = [], is_english(md)
    for line in md.splitlines():
        if not line.strip(): continue
        kind = "heading" if line.lstrip().startswith("#") else ("item" if re.match(r"\s*([-*]|\d+\.)\s", line) else "para")
        txt = line if raw else spoken(line, keep_cite, en or None).replace("\n", "")
        if re.search(r"\w", txt): res.append((kind, txt.strip()))      # 整行只剩符号的不念
    return res

PAUSE = {"heading": 1.1, "para": 0.8, "item": 0.55}                # 每块读完后停顿（秒）
STYLE = {"heading": dict(rate=-8, pitch="-4Hz"), "para": {}, "item": {}}   # 标题慢一点、低一点

# ---------- 合成 ----------
async def say(text, voice, rate, style, waits):
    """念一段。微软偶尔会挂住一个请求：等 waits 秒没回来就再发一次，谁先回来用谁。→ (mp3 字节, [(开始, 结束, 句子)])"""
    import edge_tts
    r = f"{int(rate.rstrip('%')) + style.get('rate', 0):+d}%"
    async def once():
        mp3, sents = b"", []
        async for ch in edge_tts.Communicate(text, voice, rate=r, pitch=style.get("pitch", "+0Hz")).stream():
            if ch["type"] == "audio": mp3 += ch["data"]
            elif ch["type"] == "SentenceBoundary": sents.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]))
        return mp3, sents
    tasks, err = set(), None
    try:
        for w in waits:
            tasks.add(asyncio.ensure_future(once()))
            done, tasks = await asyncio.wait(tasks, timeout=w, return_when=asyncio.FIRST_COMPLETED)
            for d in done:
                err = d.exception()
                if not err: return d.result()
        raise RuntimeError(str(err)[:120] if err else "微软的声音服务没有回应，过一会儿再试")
    finally:
        for x in tasks: x.cancel()

async def synth_block(text, voice, rate, style, path, sem):
    async with sem:
        for attempt in range(3):
            try:
                mp3, sents = await say(text, voice, rate, style, (5 + len(text) / 50, 8, 10, 25))
                pathlib.Path(path).write_bytes(mp3); return sents
            except Exception:
                if attempt == 2: raise
                await asyncio.sleep(1.5 * (attempt + 1))

async def clip(text, voice, rate, kind):
    """换声音时先念一小段，尽快出声。"""
    return await say(text, voice, rate, STYLE[kind], (1.5 + len(text) / 100, 3, 4, 12))

def dur(path):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]).strip())

def silence(sec, path):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", str(sec),
                    "-c:a", "libmp3lame", "-b:a", "48k", path], check=True)

async def render(md, voice, rate, out_mp3: pathlib.Path, raw=False, keep_cite=False, title="", rewritten=False):
    bl = blocks_from_rewritten(md) if rewritten else blocks_of(md, raw, keep_cite)
    if not bl: raise SystemExit("没有可读的文字")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="read-"))
    sem = asyncio.Semaphore(4)
    paths = [tmp / f"b{i:04d}.mp3" for i in range(len(bl))]
    results = await asyncio.gather(*[synth_block(t, voice, rate, STYLE[k], str(p), sem) for (k, t), p in zip(bl, paths)])
    sil = {}
    for k, s in PAUSE.items():
        sil[k] = tmp / f"sil_{k}.mp3"; silence(s, str(sil[k]))
    lst, timeline, cur = [], [], 0.0
    for bi, ((kind, _), p, sents) in enumerate(zip(bl, paths, results)):
        for a, b, s in sents: timeline.append({"t0": round(cur + a, 2), "t1": round(cur + b, 2), "text": s, "kind": kind, "b": bi})
        lst += [p, sil[kind]]; cur += dur(str(p)) + PAUSE[kind]
    listfile = tmp / "list.txt"
    listfile.write_text("".join(f"file '{p}'\n" for p in lst))
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listfile),
                    "-c:a", "libmp3lame", "-b:a", "48k", str(out_mp3)], check=True)
    out_mp3.with_suffix(".timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=1), encoding="utf-8")
    write_player(out_mp3, timeline, title or out_mp3.stem)
    return cur, len(timeline)

PLAYER = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title><style>
body{margin:0;background:#f6efe2;color:#2b2420;font:17px/1.9 "Songti SC","Noto Serif SC",Georgia,serif}
.w{max-width:680px;margin:0 auto;padding:20px 18px 120px}h1{font-size:22px;letter-spacing:.1em}
.bar{position:fixed;left:0;right:0;bottom:0;background:#fffaf0;border-top:1px solid #d9ccb4;padding:10px 16px;display:flex;gap:12px;align-items:center}
.bar audio{flex:1;min-width:0}select{font:inherit;padding:2px 6px}
.s{cursor:pointer;border-radius:4px;padding:1px 2px}.s:hover{background:#efe3cb}.s.on{background:#f3c9b9;color:#7a1f0e}
.h{display:block;font-weight:700;margin-top:1.2em}.hint{color:#7a6d5e;font-size:13px}.br{display:block;height:.5em}</style></head>
<body><div class="w"><h1>__TITLE__</h1><div class="hint">点任意一句，从那里开始听；正在读的一句会高亮。</div><div id="t"></div></div>
<div class="bar"><audio id="a" controls src="__MP3__"></audio><select id="r" title="倍速"><option>0.8</option><option selected>1</option><option>1.25</option><option>1.5</option></select></div>
<script>
const T=__TL__, a=document.getElementById('a'), box=document.getElementById('t'), els=[];
T.forEach((s,i)=>{
  if(i && T[i-1].b!==s.b) box.append(Object.assign(document.createElement('span'),{className:'br'}));
  const e=document.createElement('span'); e.className='s'+(s.kind==='heading'?' h':''); e.textContent=s.text;
  e.onclick=()=>{a.currentTime=s.t0; a.play()}; box.append(e, ' '); els.push(e);
});
let cur=-1;
a.ontimeupdate=()=>{const t=a.currentTime; const k=T.findIndex(s=>t>=s.t0 && t<s.t1+0.3);
  if(k>=0 && k!==cur){ if(cur>=0) els[cur].classList.remove('on'); els[k].classList.add('on'); els[k].scrollIntoView({block:'center',behavior:'smooth'}); cur=k; }};
const m=location.hash.match(/s=(\d+)/); if(m&&T[+m[1]]){cur=+m[1]; els[cur].classList.add('on'); a.addEventListener('loadedmetadata',()=>{a.currentTime=T[cur].t0}); els[cur].scrollIntoView({block:'center'});}  // #s=N 直接定位到第 N 句
document.getElementById('r').onchange=e=>a.playbackRate=+e.target.value;
</script></body></html>"""

def write_player(mp3: pathlib.Path, timeline, title):
    h = (PLAYER.replace("__TITLE__", html.escape(title)).replace("__MP3__", mp3.name)
         .replace("__TL__", json.dumps(timeline, ensure_ascii=False)))
    mp3.with_suffix(".html").write_text(h, encoding="utf-8")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("doc"); ap.add_argument("--voice", default="zh-CN-XiaoxiaoNeural")
    ap.add_argument("--rate", default="+0%"); ap.add_argument("--raw", action="store_true")
    ap.add_argument("--keep-cite", action="store_true", help="保留括号里的出处（默认不念）")
    ap.add_argument("--text-only", action="store_true"); ap.add_argument("--split", action="store_true")
    ap.add_argument("--rewritten", action="store_true", help="文档本身已是口语改写稿（见 改写提示词.md），不再做规则处理")
    ap.add_argument("--out", default=""); ap.add_argument("--max-chars", type=int, default=20000)
    a = ap.parse_args()
    src = pathlib.Path(a.doc).read_text(encoding="utf-8")
    if a.text_only:
        print(src if a.raw else ("\n".join(t for _, t in blocks_from_rewritten(src)) if a.rewritten else spoken(src, a.keep_cite))); return
    if len(src) > a.max_chars: sys.exit(f"文档 {len(src)} 字，超过 --max-chars {a.max_chars}。先截取一个主题再转。")
    stem, tag = pathlib.Path(a.doc).stem, ("原样" if a.raw else ("改写" if a.rewritten else "口语"))
    vtag = a.voice.split("-")[-1].replace("Neural", "")
    if a.split:
        parts = [p for p in re.split(r"(?m)^(?=#{2,3} )", src) if p.strip()]
        for i, p in enumerate(parts, 1):
            head = p.splitlines()[0]
            title = re.sub(r"[^\w\u4e00-\u9fff]+", "_", re.sub(r"^#+\s*\d*\.?\s*", "", head))[:20]
            f = pathlib.Path("out") / stem / f"{i:02d}-{title}-{tag}-{vtag}.mp3"
            secs, n = asyncio.run(render(p, a.voice, a.rate, f, a.raw, a.keep_cite, head.lstrip("# ")))
            print(f"{f}  {secs:.0f}秒 {n}句")
    else:
        f = pathlib.Path(a.out) if a.out else pathlib.Path("out") / f"{stem}-{tag}-{vtag}.mp3"
        secs, n = asyncio.run(render(src, a.voice, a.rate, f, a.raw, a.keep_cite, stem, a.rewritten))
        print(f"{f}  {secs:.0f}秒 {n}句")

if __name__ == "__main__":
    main()
