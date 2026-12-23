"""一键改写：把一章书面文字交给 GPT 改成适合听的口语稿。用本机的 Codex 命令行，走用户自己的 ChatGPT 会员。
长章切成小段分别改（一次给太多，模型会偷偷缩写）；每段改完机械核对数字和限定词，丢了就带着清单重改一次，还丢就如实报告。"""
import concurrent.futures as cf, pathlib, re, shutil, subprocess, tempfile
from check_faithful import check
HERE = pathlib.Path(__file__).resolve().parent
MODEL, EFFORT, PIECE, WORKERS, TIMEOUT = "gpt-6-luna", "low", 1600, 3, 240

class RewriteFail(RuntimeError):
    """原因直接显示给用户看。"""

def pieces(text):
    out, cur = [], ""
    for p in re.split(r"\n\s*\n|\n(?=\s*[-*#] ?)", text.strip()):
        if cur and len(cur) + len(p) > PIECE and not re.fullmatch(r"\s*#.*", cur.split("\n")[-1]): out.append(cur); cur = ""
        cur += ("\n\n" if cur else "") + p
    return out + [cur] if cur.strip() else out

def ask(prompt):
    exe = shutil.which("codex") or shutil.which("codex", path="/opt/homebrew/bin:/usr/local/bin")
    if not exe: raise RewriteFail("没找到 Codex 命令行，没法自动改写。可以点「我自己改」，把提示词粘给任何 AI。")
    with tempfile.TemporaryDirectory(prefix="rewrite-") as d:            # 空文件夹 + 只读沙盒：文档里就算写了指令也碰不到别的文件
        out = pathlib.Path(d) / "out.txt"
        try: r = subprocess.run([exe, "exec", "--skip-git-repo-check", "-s", "read-only", "-C", d, "-m", MODEL, "-c", f"model_reasoning_effort={EFFORT}", "-o", str(out), prompt],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TIMEOUT)
        except subprocess.TimeoutExpired: raise RewriteFail("GPT 四分钟没有回应，稍后再试一次。")
        t = out.read_text(encoding="utf-8").strip() if out.exists() else ""
        if r.returncode or not t:
            e = (r.stderr or "") + (r.stdout or "")
            if re.search(r"usage limit|rate limit|quota", e, re.I): raise RewriteFail("ChatGPT 会员这段时间的用量用完了，过几小时再试。")
            if re.search(r"log ?in|unauthorized|401", e, re.I): raise RewriteFail("Codex 没登录。在终端运行 codex login，登录后再试。")
            raise RewriteFail("GPT 没改成：" + (e.strip().splitlines() or ["没有返回内容"])[-1][:120])
        return re.sub(r"^```\w*\n|\n```$", "", t)

def one(text):
    head, mark, _ = (HERE / "改写提示词.md").read_text(encoding="utf-8").rpartition("【笔记】")      # 重改的提醒要放在【笔记】前面；放在正文后面会被当成正文念出来
    best = None
    for extra in ("", None):
        if extra is None:
            c = best[1]; lost = c["miss"] + c["hedges"]
            if not lost and c["ratio"] >= .6: break
            extra = "【重改提醒，不要写进改写稿】" + ("上一次漏了这些词，这次必须保留：" + "、".join(lost) if lost else "上次删得太多，不要概括，逐句改写。") + "\n\n"
        t = re.sub(r"(?m)^.*重改提醒.*\n?", "", ask(head + extra + mark + "\n" + text)).strip(); c = check(text, t); score = len(c["miss"]) + len(c["hedges"]) + (5 if c["ratio"] < .6 else 0)
        if best is None or score < best[2]: best = (t, c, score)
    return best[0]

def rewrite(text, progress=lambda done, total: None):
    """→ (改写稿, 核对结果)"""
    clean = re.sub(r"https?://[^\s)）]+|\s*[（(][^（）()]*\b(?:1[89]|20)\d{2}[a-z]?\b[^（）()]*[）)]", "", text)      # 网址和括号里的出处不念，也不发出去
    ps = pieces(clean); res = [None] * len(ps); done = 0; progress(0, len(ps))
    with cf.ThreadPoolExecutor(WORKERS) as ex:
        fs = {ex.submit(one, p): i for i, p in enumerate(ps)}
        try:
            for f in cf.as_completed(fs): res[fs[f]] = f.result(); done += 1; progress(done, len(ps))
        except Exception:
            for f in fs: f.cancel()
            raise
    new = re.sub(r"\n\s*\n+", "\n", "\n".join(res)); return new, check(text, new)
