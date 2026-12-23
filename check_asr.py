#!/usr/bin/env python3
"""用本机 Whisper 把合成出的 mp3 逐句听写回文字，和口语稿比较，算字错误率（CER）。
做法：按时间轴把 mp3 切成一句一段（避免长音频被 Whisper 漏句、结尾乱编），每句单独听写，再和那句的稿子比。
CER 低 = 读得准（多音字、数字、专名读错会抬高它）。它衡量「读得对不对」，不衡量「像不像真人」。
Whisper 自己也会听错，所以这是一个粗的、偏悲观的指标；每次会列出错得最多的几句，供人工判断是谁错了。
用法：check_asr.py out/某个.mp3 [更多 mp3...]（同名 .timeline.json 要在旁边）"""
import sys, re, json, subprocess, pathlib, tempfile
from read import cn_int

def norm(s):
    s = re.sub(r"\d+", lambda m: cn_int(int(m.group(0))) if len(m.group(0)) < 9 else m.group(0), s)
    s = s.replace("百分之", "").replace("%", "")                 # Whisper 常把「百分之四十」写成「40%」
    return re.sub(r"[^\u4e00-\u9fffA-Za-z]", "", s)

def edit(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]

def transcribe(wav):
    d = tempfile.mkdtemp()
    subprocess.run([str(pathlib.Path.home() / ".local/bin/mlx_whisper"), str(wav), "--model", "mlx-community/whisper-large-v3-turbo",
                    "--language", "zh", "--initial-prompt", "以下是普通话的句子。", "--output-format", "json", "-o", d,
                    "--verbose", "False", "--condition-on-previous-text", "False"], check=True, capture_output=True)
    return json.loads(next(pathlib.Path(d).glob("*.json")).read_text(encoding="utf-8"))["text"]

def check(mp3, show=3):
    tl = json.loads(pathlib.Path(mp3).with_suffix(".timeline.json").read_text(encoding="utf-8"))
    tmp = pathlib.Path(tempfile.mkdtemp()); tot = err = 0; worst = []
    for i, s in enumerate(tl):
        wav = tmp / f"{i}.wav"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-ss", str(max(0, s["t0"] - 0.1)), "-to", str(s["t1"] + 0.25), "-ar", "16000", "-ac", "1", str(wav)], check=True)
        ref, hyp = norm(s["text"]), norm(transcribe(wav))
        if not ref: continue
        e = edit(ref, hyp); tot += len(ref); err += e; worst.append((e / len(ref), s["text"], hyp))
    print(f"{mp3}\t{len(tl)} 句\t参考 {tot} 字\t错 {err} 字\tCER {err/tot:.1%}")
    for r, t, h in sorted(worst, reverse=True)[:show]:
        if r > 0: print(f"   {r:.0%}  稿：{t}\n        听：{h}")

if __name__ == "__main__":
    for m in sys.argv[1:]: check(m)
