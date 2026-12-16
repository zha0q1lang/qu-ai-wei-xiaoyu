# 去AI味

**把空话挑出来。真有料，咱们再动手。**

一个原创的简体中文成稿体检与改写技能（小鱼人味 2.0）。它不靠禁用词表乱删，也不把文章改成另一种腔调：先判断你写的是论文、小说还是议论汇报，再做表面粗筛和语义复核。**有具体内容才动手，只有空壳就先列《补料单》。**

## 为什么不只是“禁用词表”

- **分文体，一把尺子不量所有稿**：`academic` 学术论文 / `narrative` 小说叙事 / `opinion` 议论、汇报、随笔 / `general` 通用。论文的 hedge、被动语态和结构化标题可能是承重结构；小说里的对白、语气词和破折号可能是声口，不能按同一张表乱删。
- **先过语言闸门**：只体检中文正文。英语、日文假名、韩文或几乎无中文的稿子会被明确判为“尺子不匹配”，不出红黄灰签、不评估、不改稿；中文里夹 `GPT-4o`、`BERT-base` 等术语不受影响。
- **红签 / 黄签 / 灰签**：红签只修机械杂讯；黄签是待复核线索，必须判断承重、误伤还是空转；灰签只记录，不设标准、不自动改。
- **也查简介和短文案**：About、README 首段、宣传语按议论类体检，新增 `slogan_cadence` 抓“先…再…；有…才…，没…就…”式口号对仗。这个检测就是被本项目自己的旧简介坑出来的；发布公开文案前先自扫一遍。
- **正面五问**：可替换吗？有锚点吗？有推进吗？分寸对吗？声口在不在？壳去掉仍是空话就停手，绝不替作者编经历、数字、案例或口头禅。
- **改动损益表**：改写前后核对数字、引语/对白、网址、引文、英文术语、hedge、强断言词和口吻语气词。红黄签变少但关键锚点丢了，会直接提示“可能是洗平了，不是改好了”。
- **原稿只读，另起全新文档**：不覆盖、不改名、不移动原稿；改前改后校验原稿 SHA-256。Word 稿从空白文档重建，默认不把反面标签、批注、说明性附录带进新版。
- **成品绝不露源码标记**：`.md` 只是工作稿；交付给读者的只能是真正排版的 `.docx` 或清洗后的 `.txt`，交付前过 `delivery_guard.py`，禁止露出 `**`、`#`、反引号等未渲染符号。
- **纯 Python 标准库**：扫描、对比、交付闸门都无需安装第三方包（只有你自己要生成 `.docx` 时才需要 `python-docx`）。

## 快速开始

把整个文件夹放进支持 Agent Skills 的技能的目录，例如本机 DSH 的 `D:\dsh-home\skills\`。然后在对话里说：

- 「去AI味，帮我把这篇稿子改得自然些」→ 直接一条龙：体检 → 功能复核 → 正面五问 → 有料才改 → 另起新版 → 复测。
- 「用去AI味给这篇论文做个体检」→ 只出体检单与五问摘要，一字不改。
- 「只改红签」「不要动我的对白/术语」「可以动结构」→ 按指定范围执行。

手动跑脚本（Python 3.9+）：

```bash
# 1. 自动路由 + 体检单 / 改前指纹 JSON
python scripts/scan.py 稿件.md --out 体检单.md
python scripts/scan.py 稿件.md --format json --out before.json
# 文类不确定可手动指定：--profile narrative|academic|opinion|general

# 2. 改稿另写到新文件后，复测 + 改动损益表
python scripts/scan.py 改后稿.md --profile academic --format json --out after.json
python scripts/compare.py before.json after.json --out 复查单.md

# 3. 纯文本成品清洗与交付前检查（Word 请用真实样式重建）
python scripts/delivery_guard.py 体检单.md --fix-out 复查报告.txt
python scripts/delivery_guard.py 复查报告.txt

# 跑自测
python -m unittest discover -s tests -v
```

> Windows 下把 `python` 换成你本机的解释器即可。目录扫描支持 `.md` / `.markdown` / `.txt`，`compare.py --index` 指定多篇里的第几篇（从 0 起）。

## 包里有什么

```
qu-ai-wei-xiaoyu/
├── SKILL.md                         技能入口：四条铁律、流程、交付口径
├── README.md                        本文件
├── CHANGELOG.md                     更新记录
├── LICENSE                          MIT
├── references/
│   ├── pattern-catalog.md           文类路由、红黄灰口径、分区、误伤清单
│   ├── semantic-lens.md             正面五问、功能判定、《补料单》触发线
│   ├── rewrite-playbook.md          分文体边界、轻手术刀、停手条件
│   ├── report-template.md           体检单、功能复核、复查交付模板
│   ├── docx-delivery.md             原稿只读、另起全新 Word 文档规程
│   └── open-access-reading-notes.md 开放获取论文通读笔记与学术文类校准证据
├── scripts/
│   ├── scan.py                      语言闸门 + 分文体表面体检 + 全指纹
│   ├── compare.py                   改动损益表 + 表面信号对比
│   └── delivery_guard.py            交付前零 Markdown 残留检查 / 纯文本清洗
├── examples/
│   ├── demo-before.md               模板腔示例稿
│   └── demo-after.md                示例改后稿
└── tests/
    ├── test_xiaoyu_renwei.py        语言闸门、文类防误伤、损益表等
    └── test_delivery_guard.py       成品格式闸门自测
```

## 2.0 的由来

2.0 是「小鱼人味」系列升级后的首个公开发布版：收束并定名 **去AI味**，以内部 v0.4 为基础公开。一路改过的主要节点：

- **v0.1 → v0.2**：从通用检查升级为分文体路由 + 正面五问 + 《补料单》 + 《改动损益表》。
- **v0.3**：通读开放获取论文后校准学术文类保护项；新增语言闸门；跳过论文后置声明类元数据。
- **v0.4**：新增交付格式闸门，绝不让 `**星号**`、`#` 标题等 Markdown 源码漏进成品。
- **2.0.0**：公开命名与标签收束，仓库改名 `去AI味`（标识 `qu-ai-wei-xiaoyu`），打包发布。

## 诚实边界

- 不是 AI 检测器，不输出“AI 概率”，不判断作者是谁；“人味”也无法被任何脚本保证。
- 文类路由是关键词加权初判，会错；作者声明的文体和实读判断优先，可手动 `--profile`。
- 阈值是编辑经验粗筛线，存在误伤和漏报；黄签必须结合上下文复核，拿不准就保留。
- 损益表只能核对清单，不能证明原意、逻辑、潜台词完全没变；最终仍需作者通读。
- 只处理中文正文；翻译、繁体正文、英文润色不在范围内。

## 许可

MIT License，Copyright (c) 2026 七郎。可自由使用、修改、再分发，保留版权与许可声明即可。
