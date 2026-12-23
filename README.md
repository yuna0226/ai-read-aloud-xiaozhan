<p align="center"><img src="images/demo.gif" alt="演示：接着上次的地方听，一屏一句大字，展开整章，点一句跳过去" width="92%"></p>

<h1 align="center">朗读小站</h1>

<p align="center">
  把 Word、PDF、Markdown 变成可以听的书：先改写成适合耳朵听的稿子，再念给你听，念到哪句亮哪句。<br>
  <sub>Turn your documents into audiobooks: rewritten for the ear, read aloud with sentence-by-sentence highlighting. Runs locally; UI in Chinese.</sub>
</p>

<p align="center"><sub>动图没有声音，稍有加速。页面里的书全部是虚构示例。</sub></p>

---

## 为什么做

我自己整理的知识文档很长，用阅读软件自带的听书功能听，机器感很重。

做的过程中我自己盲听了四轮，初步感觉是**稿子比声音更重要**：同一个声音，用规则改成口语的稿子胜过原样念，大模型改写的稿子又胜过规则改的；加停顿、换成一个本地的声音，都没有更好。所以这个产品的重点放在「先改稿，再念」。

## 它做什么

- **拖进来就能用**：支持 Word、PDF、Markdown、TXT，自动分章。每本书按内容配一个小物件当封面。
- **先改写，再念**：GPT 把一章改成口语稿，再合成声音，听到的和看到的是同一份稿子。想听没改过的，可以切到「原文」。
- **改完自动核对**：检查两位以上的数字、「不能、可能」这类限定词还在不在，有没有删得太短。漏了就重改一次，还漏就在页面上列出来。它查不出意思改偏，重要内容仍要对照原文。
- **两种听法**：平时一屏一句大字；点一下展开整章，点任意一句从那里接着听。
- **13 个声音，边听边换**：从正在听的那一句接着念，不用等整章重做。
- **提前准备**：在目录里连点几章，后台排队做好，之后点开就能听。
- **记得听到哪**：下次打开，从上次停的地方继续。

<p align="center"><img src="images/home.jpg" alt="首页：接着上次听，下面是书架" width="80%"></p>
<p align="center"><sub>首页：上次听到的那句，和书架</sub></p>

<p align="center">
  <img src="images/chapter.jpg" alt="展开整章，正在念的那句标亮" width="49%">
  <img src="images/voices.jpg" alt="声音和稿子面板：核对结果、换声音、改稿" width="49%">
</p>
<p align="center"><sub>左：展开整章，正在念的那句标亮　右：核对结果、换声音、改稿</sub></p>

<p align="center"><img src="images/phone.jpg" alt="手机宽度下的首页和听的页面" width="46%"></p>
<p align="center"><sub>窄窗口的样子（目前只能在运行它的电脑上打开）</sub></p>

## 工作流程

<p align="center"><img src="images/flow.svg" alt="拖进文档，自动分章，改写成口语稿，自动核对，合成声音，边听边看" width="96%"></p>

## 在自己电脑上试

在 Mac 上做的，也只在 Mac 的 Chrome 里测过。先装好 [Homebrew](https://brew.sh) 和 Python 3.9 以上。

```bash
brew install ffmpeg poppler        # 合成音频、读 PDF 要用
git clone https://github.com/yuna0226/ai-read-aloud-xiaozhan.git
cd ai-read-aloud-xiaozhan
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python server.py --demo  # 打开 http://127.0.0.1:8780 ，里面有 6 本虚构示例，都能直接听
```

- 用自己的文档：去掉 `--demo`，文档存在 `~/Documents/朗读小站文库`，不在这个文件夹里。
- 一键改写要装 [Codex 命令行](https://github.com/openai/codex)，登录自己的 ChatGPT 账号。没装也能用：听「原文」，或者把提示词粘给别的 AI，再把改好的稿子贴回来。

## 几个取舍

| 遇到的问题 | 怎么决定的 |
|---|---|
| 一直一个声音，听久了枯燥 | 先想过每章自动换声音，后来改成自己选，点一下马上换 |
| 改写一章要等一两分钟 | 目录里可以提前排队；不自动准备下一章，因为文字要我点了才发出去 |
| 一次给 GPT 太长，它会悄悄缩写 | 在段落处切开，每块大约 1600 字，分别改、分别核对 |
| 改写稿动了引用的原话，还多了「可能」 | 提示词加 5 条忠实规则，重跑同一章，发现的几处都改对了 |
| 想再让 GPT 对照原文挑错 | 拿已知有错的稿子考它，漏掉一半以上，没采用 |
| 重改时给 GPT 的提醒，被它写进稿子念了出来 | 提醒挪到正文前面，混进来的那行自动去掉，补了自测 |
| 加停顿、标题放慢 | 盲听听不出差别，留作默认设置，不当卖点 |

页面风格参考了 CapWords（2025 年苹果设计奖）的留白和粗圆字；小物件都是用代码画的 SVG。

## 怎么验证的

- **盲听四轮**：选口语稿，没选原样念；选大模型改写稿，没选规则改的稿（那份是 Claude 写的，现在一键改写用的 GPT 稿还没单独盲听过）；停顿听不出差别；试过的一个本地小模型没胜过微软的声音。**听的人只有我自己，每轮只听一段**，只能算初步判断。
- **读得准不准**：用 Whisper 把声音听写回文字再比对。虚构示例 13 句，字错误率 0.9%；一篇没公开的真实长文节选 20 句，1.4% 和 2.1%（两个声音）。
- **自测 58 条，全部通过**：数字读法 21 条、导入 16 条、排队 15 条、改写 6 条。它们只查本地逻辑，改写和声音用的是假数据，不代表 GPT 和微软的服务一直可用。

过程和局限写在 [评估记录.md](评估记录.md)。

```bash
for t in spoken import queue rewrite; do .venv/bin/python test_$t.py; done
```

## 风险和限制

- **文字会发给第三方**：改写时那一章发给 OpenAI，合成声音时发给微软。私密内容不要用。网页只在本机打开，别人访问不到。
- **改写可能改偏意思**：自动核对只查数字和限定词，重要内容要对照原文。
- 声音用的是 `edge-tts`，它不是微软的官方接口，可能随时失效，商用授权也不明确。
- PDF 靠字号猜标题，有时会猜错；扫描版没有文字，读不了；表格和公式念出来不好懂。
- 粗圆字用的是 Mac 自带字体，Windows 上会换成别的字体，样子会不一样。

## 谁做了什么

需求、取舍、试听和验收是我；代码由 Claude Code 写；运行时的改写用 GPT，声音用微软。

<details>
<summary>文件和命令行用法</summary>

- `server.py`、`web/index.html`：本机网页
- `importer.py`：读 Word、PDF、Markdown、TXT，自动分章
- `rewrite.py`、`改写提示词.md`、`check_faithful.py`：改写和核对
- `read.py`：口语化规则、合成声音、逐句时间轴
- `check_asr.py`：用 Whisper 听写回来比对（要另装 `mlx_whisper`）
- `demo_library/`、`samples/`、`demo/`：虚构示例。`demo/` 里是同一段文字的三种念法（原样、规则口语、改写），下载后用浏览器打开 `.html` 就能对比着听
- `读音表.txt`：读错的词写成「原词=同音字」来纠正

```bash
.venv/bin/python read.py samples/示例.md               # 生成 mp3 和可以点句子的播放页
.venv/bin/python read.py samples/示例.md --split       # 按小节拆开
.venv/bin/python read.py samples/示例.md --raw         # 原样念，对照用
.venv/bin/python read.py samples/示例.md --text-only   # 只看口语稿
```

</details>

---

<sub>示例文档全部是虚构内容，里面的「研究」和数字不能当真。 · MIT License</sub>
