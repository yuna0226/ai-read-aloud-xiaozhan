from read import spoken, cn_int
cases = [
 ("下降约40%", "大约百分之四十"), ("午睡20–30分钟", "二十到三十分钟"), ("超过90分钟", "九十分钟"),
 ("见 https://example.com/x 这里", "见 这里"), ("（示例作者, 2017）显示", "显示"),
 ("**结论**：睡眠", "结论，睡眠"), ("- 第一点；", "第一点"), ("1. 步骤一", "步骤一"),
 ("「回放」", "回放"),
 ("2026 年 12 月 12 日", "二零二六年十二月十二日"), ("收录 643 条", "六百四十三条"),
 ("共 65 万字", "六十五万字"), ("提高 3.5 倍", "三点五倍"), ("下降12.5%", "百分之十二点五"),
 ("有 2 个人", "两个人"), ("1002 人", "一千零二人"), ("第 3 节", "第三节"),
]
bad = 0
for src, want in cases:
    got = spoken(src)
    ok = want in got and "http" not in got and "*" not in got and not any(c.isdigit() for c in got)
    print("通过" if ok else "失败", repr(src), "→", repr(got)); bad += not ok
for n, w in [(10,"十"),(105,"一百零五"),(20000,"二万"),(10001,"一万零一")]:
    ok = cn_int(n) == w; print("通过" if ok else "失败", n, cn_int(n)); bad += not ok
print(f"{len(cases)+4-bad}/{len(cases)+4} 通过"); raise SystemExit(bad)
