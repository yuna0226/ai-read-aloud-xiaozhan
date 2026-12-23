#!/usr/bin/env python3
"""检查改写稿有没有丢数字、丢限定词。用法：check_faithful.py 原文.md 改写稿.md
只做机械检查（数字、关键限定词是否还在，长度比），结果供人工复核，不能代替读一遍。"""
import sys, re, pathlib
from read import spoken, numbers, is_english
NUMTOK = r"[零一二三四五六七八九十百千万两]+(?:点[零一二三四五六七八九]+)?"
HEDGES = ["不能", "可能", "不一定", "大约", "约", "只", "仅", "未必", "并非", "没有", "不会"]
HEDGES_EN = ["not", "may", "might", "only", "about", "approximately", "some", "likely"]
def toks(t): return re.findall(NUMTOK, t)

def check(original, rewritten):
    """→ {miss: 丢的数字, extra: 多出来的数字, hedges: 丢的限定词, ratio: 长度比, n: 原文数字个数}"""
    en = is_english(original); src = spoken(original); body = "\n".join(l.lstrip("#- ").strip() for l in rewritten.splitlines())
    if en:
        num = lambda t: re.findall(r"\d+(?:\.\d+)?", t.replace(",", "")); ns, nn = num(src), num(body); small = lambda x: len(x) == 1
        hedges = [h for h in HEDGES_EN if re.search(rf"\b{h}\b", src, re.I) and not re.search(rf"\b{h}\b|n['’]t" if h == "not" else rf"\b{h}\b", body, re.I)]; new = body
    else:
        new = numbers(body); ns, nn = toks(src), toks(new); small = lambda x: len(x) == 1
        hedges = [h for h in HEDGES if h in src and h not in new and not (h == "约" and "大约" in new)]
    size = lambda t: len(re.sub(r"\s", "", t))
    return {"miss": [x for x in dict.fromkeys(ns) if x not in nn and not small(x)], "extra": [x for x in dict.fromkeys(nn) if x not in ns and not small(x)],
            "hedges": hedges, "ratio": round(size(new) / max(1, size(src)), 2), "n": len(ns), "n_new": len(nn)}

if __name__ == "__main__":
    r = check(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"), pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"))
    print(f"数字：原文 {r['n']} 个，改写 {r['n_new']} 个；改写里丢了：{r['miss'] or '无'}；多出来：{r['extra'] or '无'}")
    print(f"限定词丢失：{r['hedges'] or '无'}")
    print(f"长度比（改写/原文）：{r['ratio']:.2f}（0.6–1.3 之间比较正常）")
