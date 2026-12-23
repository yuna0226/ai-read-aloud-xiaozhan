"""改写自测：用假的 GPT 回答，不联网。运行：.venv/bin/python test_rewrite.py"""
import rewrite as W
ok = bad = 0
def check(name, got, want):
    global ok, bad
    if got == want: ok += 1
    else: bad += 1; print("✗", name, "\n   得到", repr(got)[:200], "\n   应为", repr(want)[:200])
def run(text, *answers):
    asked, left = [], list(answers)
    W.ask = lambda prompt: (asked.append(prompt), left.pop(0))[1]
    return W.rewrite(text)[0], asked

SRC = "他没有急着起身，把那三十页又看了一遍。"
new, asked = run(SRC, "他没有急着起身，把那三十页又看了一遍。"); check("没漏就只改一次", len(asked), 1)
new, asked = run(SRC, "他坐着没动，把那几页又看了一遍。", "他没有急着起身，三十页又看了一遍。")
check("漏了就重改一次", (len(asked), new), (2, "他没有急着起身，三十页又看了一遍。"))
check("提醒里列出漏掉的词", all(x in asked[1].split("【笔记】")[-2] for x in ("三十", "没有")), True)
check("提醒在正文前面，正文后面什么都没有", asked[1].endswith("【笔记】\n" + SRC), True)
new, _ = run(SRC, "他坐着没动。", "【重改提醒，不要写进改写稿】没有\n他没有急着起身，三十页又看了一遍。"); check("提醒混进稿子会被去掉", new, "他没有急着起身，三十页又看了一遍。")
new, asked = run("看了三十页（示例作者, 2017），见 https://example.com/a 。", "看了三十页。"); check("网址和出处不发出去", any(x in asked[0].split("【笔记】")[-1] for x in ("http", "2017")), False)
print(f"{ok}/{ok + bad} 通过"); raise SystemExit(bool(bad))
