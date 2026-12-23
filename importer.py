"""把 Word / PDF / Markdown / 纯文本变成统一的 Markdown：「## 」是章，「### 」是小节，其余是段落。
.docx 直接读里面的 XML；.doc / .rtf 先用 macOS 自带的 textutil 转成 .docx；.pdf 用 poppler 的 pdftohtml（按字号认标题）。"""
import collections, html, io, pathlib, re, shutil, subprocess, tempfile, unicodedata, zipfile
import xml.etree.ElementTree as ET

KINDS = {".md": "MD", ".markdown": "MD", ".txt": "TXT", ".docx": "Word", ".doc": "Word", ".rtf": "Word", ".pdf": "PDF"}
MAX_CHAPTER, PART = 20000, 6000        # 一章最多多少字；没有标题的长文按多少字切一段

class ImportFail(ValueError):
    """读不了的原因，直接显示给用户看。"""

# PDF 里常把汉字存成「部首」字符（⻄ ⼤），看着一样，但语音合成认不出。康熙部首交给 NFKC，下面补它不管的那一批。
RADICALS = str.maketrans("⺟⺠⺫⻁⻄⻅⻆⻉⻋⻑⻓⻔⻘⻙⻚⻛⻜⻝⻢⻣⻤⻥⻦⻨⻩⻬⻮⻰⻳", "母民目虎西见角贝车長长门青韦页风飞食马骨鬼鱼鸟麦黄齐齿龙龟")
def fix_chars(t):
    t = t.translate(RADICALS)
    t = re.sub(r"[\u2f00-\u2fd5\ufb00-\ufb06]", lambda m: unicodedata.normalize("NFKC", m.group(0)), t)
    return re.sub(r"[\u200b-\u200d\ufeff\u00ad]", "", t.replace("\u00a0", " "))

CJK = r"\u3000-\u303f\u4e00-\u9fff\uff00-\uffef"
def join(a, b):
    """接上一行：中文直接接，英文补空格，行尾连字符去掉。"""
    if not a: return b
    if re.search(r"[A-Za-z]-$", a) and re.match(r"[a-z]", b): return a[:-1] + b
    return a + b if re.search(f"[{CJK}]$", a) or re.match(f"[{CJK}]", b) else a + " " + b

# ---------- Word ----------
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
def _styles(z):
    if "word/styles.xml" not in z.namelist(): return {}
    raw = {}
    for s in ET.fromstring(z.read("word/styles.xml")).iter(W + "style"):
        name, base, lvl = s.find(W + "name"), s.find(W + "basedOn"), s.find(f"{W}pPr/{W}outlineLvl")
        raw[s.get(W + "styleId")] = ((name.get(W + "val") if name is not None else "").lower(),
                                     base.get(W + "val") if base is not None else None,
                                     int(lvl.get(W + "val")) + 1 if lvl is not None else None)
    out = {}
    for sid in raw:
        cur, seen = sid, set()
        while cur in raw and cur not in seen:
            seen.add(cur); name, base, lvl = raw[cur]
            m = re.match(r"(?:heading|标题)\s*(\d)", name)
            if m or lvl: out[sid] = int(m.group(1)) if m else lvl; break
            if name in ("title", "标题"): out[sid] = 0; break
            cur = base
    return out

def _ptext(p):
    """段落文字和「是不是整段加粗」。跳过 Word 为旧版本留的重复内容（mc:Fallback）。"""
    out, bold = [], []
    def walk(e, b=False):
        for c in e:
            tag = c.tag.split("}")[-1]
            if tag in ("Fallback", "pPr", "del"): continue
            if tag == "r":
                f = c.find(f"{W}rPr/{W}b"); walk(c, f is not None and f.get(W + "val") not in ("0", "false"))
            elif tag == "t": out.append(c.text or ""); bold.append((b, len((c.text or "").strip())))
            elif tag in ("tab", "br", "cr"): out.append(" ")
            else: walk(c, b)
    walk(p)
    return re.sub(r"\s+", " ", "".join(out)).strip(), bool(sum(n for _, n in bold)) and all(b for b, n in bold if n)

def from_docx(data):
    try:
        z = zipfile.ZipFile(io.BytesIO(data)); body = ET.fromstring(z.read("word/document.xml")).find(W + "body")
    except Exception: raise ImportFail("这个 Word 文件打不开，可能损坏了或设了密码。用 Word 打开另存一份再拖进来。")
    styles, items = _styles(z), []
    def para(p):
        t, bold = _ptext(p)
        if not t: return
        ppr = p.find(W + "pPr"); sid = lvl = None; num = False
        if ppr is not None:
            s, o = ppr.find(W + "pStyle"), ppr.find(W + "outlineLvl")
            sid = s.get(W + "val") if s is not None else None; num = ppr.find(W + "numPr") is not None
            if o is not None and int(o.get(W + "val")) < 9: lvl = int(o.get(W + "val")) + 1
        if lvl is None: lvl = styles.get(sid)
        items.append((lvl, t, bold, num))
    def walk(e):
        for c in e:
            tag = c.tag.split("}")[-1]
            if tag == "p": para(c)
            elif tag == "tbl":
                for row in c.iter(W + "tr"):
                    cells = [" ".join(filter(None, (_ptext(p)[0] for p in cell.iter(W + "p")))) for cell in row.findall(W + "tc")]
                    if any(cells): items.append((None, "，".join(x for x in cells if x), False, False))
            elif tag in ("sdt", "sdtContent"): walk(c)
    walk(body)
    if not any(l for l, *_ in items):      # 没用标题样式：把整段加粗、又短、不像句子的当标题
        items = [(1 if b and len(t) <= 40 and not re.search(r"[。！？；，.!?;,]$", t) else l, t, b, n) for l, t, b, n in items]
    return [(l, t if l is not None or not n else "- " + t) for l, t, b, n in items]

def to_docx(data, ext):
    if not shutil.which("textutil"): raise ImportFail(f"{ext} 只能在 Mac 上读。先另存成 .docx 再拖进来。")
    with tempfile.TemporaryDirectory() as d:
        src, dst = pathlib.Path(d) / ("a" + ext), pathlib.Path(d) / "a.docx"; src.write_bytes(data)
        r = subprocess.run(["textutil", "-convert", "docx", "-output", str(dst), str(src)], capture_output=True, timeout=60)
        if r.returncode or not dst.exists(): raise ImportFail("这个 Word 文件打不开。用 Word 打开另存成 .docx 再拖进来。")
        return dst.read_bytes()

# ---------- PDF ----------
def from_pdf(data):
    if not shutil.which("pdftohtml"): raise ImportFail("读 PDF 要先装 poppler：在终端运行 brew install poppler，再重试。")
    with tempfile.TemporaryDirectory() as d:
        f = pathlib.Path(d) / "a.pdf"; f.write_bytes(data)
        r = subprocess.run(["pdftohtml", "-xml", "-i", "-stdout", str(f)], capture_output=True, timeout=180)
    x = fix_chars(r.stdout.decode("utf-8", "replace"))
    if "<page" not in x:
        raise ImportFail("这份 PDF 设了密码，先去掉密码再拖进来。" if b"assword" in r.stderr else "这份 PDF 打不开，可能损坏了。")
    size, lines, npages = {}, [], 0        # 一行：[页, 上, 左, 右, 高, 字号, 文字]
    for pi, pg in enumerate(re.findall(r"<page (.*?)</page>", x, re.S)):
        npages += 1; ph = int(re.search(r'height="(\d+)"', pg).group(1))
        size.update({a: int(b) for a, b in re.findall(r'<fontspec id="(\d+)" size="(-?\d+)"', pg)})
        for top, left, w, h, fo, s in re.findall(r'<text top="(-?\d+)" left="(-?\d+)" width="(-?\d+)" height="(-?\d+)" font="(\d+)">(.*?)</text>', pg, re.S):
            s = html.unescape(re.sub(r"<[^>]+>", "", s)); top, left, w, h = int(top), int(left), int(w), int(h)
            if not s.strip(): continue
            L = lines[-1] if lines else None
            if L and L[0] == pi and abs(L[1] + L[4] - top - h) <= max(3, h * .4) and left >= L[3] - 4:   # 同一行的下一截
                gap = left - L[3]; L[6] += ("" if gap < h * .15 or L[6].endswith(" ") else " ") + s
                L[3] = left + w
                if len(s) > len(L[6]) / 2: L[5] = size.get(fo, 0)
            else: lines.append([pi, top, left, left + w, h, size.get(fo, 0), s, top / ph])
    if sum(len(l[6].strip()) for l in lines) < 20 * max(1, npages) and npages: 
        raise ImportFail("这份 PDF 里几乎没有文字，应该是扫描的图片，读不出来。先用别的工具做文字识别（OCR）。")
    edge = lambda l: l[7] < .09 or l[7] > .9
    key = lambda s: re.sub(r"[\d\s]+", "", s)
    rep = collections.Counter(k for _, k in {(l[0], key(l[6])) for l in lines if edge(l)})     # 页眉页脚：多页重复
    lines = [l for l in lines if not (edge(l) and (not key(l[6]) or rep[key(l[6])] >= max(3, npages * .2)))]
    sizes = collections.Counter()
    for l in lines: sizes[l[5]] += len(l[6])
    body = sizes.most_common(1)[0][0]
    right = collections.Counter()
    for l in lines:
        if l[5] == body: right[l[0]] = max(right[l[0]], l[3])
    items, prev = [], None                  # items：[字号级别或 None, 文字]
    for l in lines:
        t = re.sub(r"\s+", " ", l[6]).strip(); big = l[5] > body * 1.12 and len(t) <= 80
        gap = l[1] - prev[1] if prev and prev[0] == l[0] else None
        bullet = re.match(r"[•●▪◦‣·\-–]\s*(?=\S)", t)
        if big:
            if items and items[-1][0] == l[5] and gap is not None and 0 < gap < l[4] * 1.9: items[-1][1] = join(items[-1][1], t)
            else: items.append([l[5], t])
        elif bullet: items.append([None, "- " + t[bullet.end():]])
        else:
            cont = items and items[-1][0] is None and prev is not None and prev[5] <= body * 1.12
            if cont:
                ended = re.search(r"[。！？.!?：:”」]$", items[-1][1]); short = prev[3] < right[prev[0]] - l[4] * 4
                if gap is not None and 0 < gap: cont = gap <= l[4] * 1.75 and not (ended and (short or l[2] > prev[2] + l[4] * .8))
                else: cont = not ended       # 换页、换栏：上一句没完才接
            if cont: items[-1][1] = join(items[-1][1], t)
            else: items.append([None, t])
        prev = l
    order = {s: i + 1 for i, s in enumerate(sorted({s for s, _ in items if s}, reverse=True))}
    return [(order[s] if s else None, t) for s, t in items]

# ---------- 分章 ----------
def to_markdown(items):
    """[(标题级别或 None, 文字)] → (标题, Markdown)。出现两次以上的最高一级当「章」，它上面只出现一次的当书名。"""
    n = collections.Counter(l for l, _ in items if l is not None)
    chap = next((l for l in sorted(n) if l and n[l] >= 2), None)
    title, out = "", []
    for l, t in items:
        if l is None: out.append(t)
        elif chap is None or l < chap:
            if not title and not any(x for x in out): title = t
            else: out.append(("## " if chap is not None else "### ") + t)
        else: out.append(("## " if l == chap else "### ") + t)
    return title, "\n\n".join(out)

def tidy(md):
    """Word / PDF 认标题难免有碎块：很短的章并进上一章当小节；第一章前面的零散几行并进第一章。"""
    parts = [p.strip() for p in re.split(r"(?m)^(?=## )", md) if p.strip()]; out = []
    if len(parts) < 3: return md
    for p in parts:
        if out and len(out[-1]) < 120 and p.startswith("## ") and len(out) == 1:      # 开头的碎块：放到下一章标题后面
            h, _, rest = p.partition("\n"); out[-1] = h + "\n\n" + re.sub(r"^## ", "### ", out[-1]) + "\n\n" + rest.strip()
        elif out and len(p) < 120: out[-1] += "\n\n#" + p
        else: out.append(p)
    return "\n\n".join(out)

def split_long(md):
    """太长的章切成几段；整篇没有章的长文按字数切。只在段落之间切。"""
    parts = [p for p in re.split(r"(?m)^(?=## )", md) if p.strip()]; has = any(p.startswith("## ") for p in parts); out = []
    for p in parts:
        if len(p) <= (MAX_CHAPTER if has else PART * 1.4): out.append(p); continue
        head, text = p.split("\n", 1) if p.startswith("## ") else ("", p)
        size = PART * 1.6 if has else PART; chunks, cur = [], ""
        for para in re.split(r"\n\s*\n|\n(?=\s*[-*] |#)", text):
            while len(para) > size:                       # 一整段没有换行：在句号后面切
                cut = max(para.rfind(c, 0, int(size)) for c in "。！？.!?") + 1 or int(size)
                chunks.append((cur + "\n\n" + para[:cut]).strip()); cur, para = "", para[cut:]
            if cur and len(cur) + len(para) > size: chunks.append(cur.strip()); cur = ""
            cur += "\n\n" + para
        if cur.strip(): chunks.append(cur.strip())
        out += [f"{head}（{i}）\n\n{c}" if head else f"## 第 {i} 部分\n\n{c}" for i, c in enumerate(chunks, 1)]
    return "\n\n".join(x.strip() for x in out)

def decode(data):
    for enc in (("utf-16",) if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ()) + ("utf-8-sig", "gb18030"):
        try: return data.decode(enc)
        except UnicodeDecodeError: pass
    raise ImportFail("认不出这个文件的文字编码。用「文本编辑」打开，另存成 UTF-8 再试。")

def from_markdown(t):
    t = t.replace("\r\n", "\n").replace("\r", "\n"); m = re.search(r"(?m)^#\s+(.+)$", t)
    if not re.search(r"(?m)^## ", t) and len(re.findall(r"(?m)^# ", t)) >= 2: t = re.sub(r"(?m)^(#{1,5}) ", r"#\1 ", t); m = None   # 用「# 」分章的
    return (m.group(1).strip() if m else ""), t

def load(name, data):
    """文件名和内容 → {title, kind, text}。读不了时抛 ImportFail，消息可以直接给用户看。"""
    p = pathlib.Path(unicodedata.normalize("NFC", name)); ext = p.suffix.lower()
    if ext == ".pages": raise ImportFail("Pages 文件读不了。在 Pages 里选「文件 > 导出为 > Word」，再把导出的文件拖进来。")
    if ext not in KINDS: raise ImportFail("只支持 Word、PDF、MD 和 TXT 文件。")
    if not data: raise ImportFail("这个文件是空的。")
    if KINDS[ext] in ("MD", "TXT"): title, text = from_markdown(decode(data))
    else:
        title, text = to_markdown(from_pdf(data) if ext == ".pdf" else from_docx(data if ext == ".docx" else to_docx(data, ext)))
        text = tidy(text); title = ""       # Word / PDF 里的大标题常不准，用文件名
    text = split_long(fix_chars(text)).strip()
    if not re.search(r"\w", text): raise ImportFail("这个文件里没有文字。")
    return {"title": title or p.stem.strip(), "kind": KINDS[ext], "text": text}
