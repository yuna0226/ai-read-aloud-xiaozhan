"""导入模块自测：python3 test_import.py。全部用现场造的虚构内容，不需要外部文件。"""
import io, re, zipfile
import importer as I, read as R
ok = bad = 0
def check(name, got, want):
    global ok, bad
    if got == want: ok += 1
    else: bad += 1; print("✗", name, "\n   得到", repr(got)[:200], "\n   应为", repr(want)[:200])
def fails(name, fn, word):
    try: fn(); check(name, "没报错", word)
    except I.ImportFail as e: check(name, word in str(e), True)
def docx(paras, styles=""):
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'; b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>" + "".join(paras) + "</w:body></w:document>")
        z.writestr("word/styles.xml", f"<w:styles {W}>{styles}</w:styles>")
    return b.getvalue()
P = lambda t, s="", b=False: "<w:p>" + (f'<w:pPr><w:pStyle w:val="{s}"/></w:pPr>' if s else "") + f"<w:r>{'<w:rPr><w:b/></w:rPr>' if b else ''}<w:t>{t}</w:t></w:r></w:p>"
H1 = '<w:style w:styleId="a1"><w:name w:val="heading 1"/></w:style><w:style w:styleId="a2"><w:name w:val="heading 2"/></w:style>'
heads = lambda t: re.findall(r"(?m)^#+ .*", t); long = "这是一段虚构的正文，用来把章节撑到正常长度。" * 8

check("部首换回汉字", I.fix_chars("⻄瓜⼤⼩ ﬁne"), "西瓜大小 fine")
check("中文接行", I.join("今天天气", "很好"), "今天天气很好"); check("英文接行", I.join("good", "day"), "good day"); check("断词接行", I.join("develop-", "ment"), "development")
r = I.load("报告.docx", docx([P("书名", "a1"), P("甲", "a2"), P(long), P("乙", "a2"), P(long)], H1))
check("Word 标题样式", (r["title"], r["kind"], heads(r["text"])), ("报告", "Word", ["## 甲", "## 乙"]))
r = I.load("x.docx", docx([P("第一节", b=True), P(long), P("第二节", b=True), P(long)])); check("Word 没样式时认加粗短行", heads(r["text"]), ["## 第一节", "## 第二节"])
r = I.load("x.docx", docx(["<w:tbl><w:tr><w:tc>" + P("姓名") + "</w:tc><w:tc>" + P("分数") + "</w:tc></w:tr></w:tbl>"])); check("Word 表格按行读", r["text"], "姓名，分数")
check("Markdown 用 # 分章", heads(I.load("a.md", "# 甲\n\n文\n\n# 乙\n\n文".encode())["text"]), ["## 甲", "## 乙"])
r = I.load("长.txt", (long * 60).encode()); parts = [p for p in re.split(r"(?m)^(?=## )", r["text"]) if p.strip()]
check("长文自动切段", (len(parts) > 1, max(map(len, parts)) < 8500, re.sub(r"## 第 \d+ 部分|\s", "", r["text"]) == long * 60), (True, True, True))
check("GBK 编码", I.load("a.txt", "中文内容".encode("gb18030"))["text"], "中文内容")
fails("损坏的 Word", lambda: I.load("a.docx", b"zz"), "打不开"); fails("不支持的格式", lambda: I.load("a.pages", b"zz"), "Pages"); fails("空文件", lambda: I.load("a.txt", b""), "空的")
check("英文不套中文数字规则", R.blocks_of("In 2004, 3 children (Example, 2019) played for 20-30 minutes.")[0][1], "In 2004, 3 children played for 20-30 minutes.")
check("中文照旧", R.blocks_of("2004年有3个例子。")[0][1], "二零零四年有三个例子。"); check("整行符号不念", R.blocks_of("---\n\n好。"), [("para", "好。")])
print(f"{ok}/{ok + bad} 通过"); raise SystemExit(bool(bad))
