# college-english-skill

一个面向**大学生**的英语一对一教练 skill：批改作文并给分、从零搭可复用模板、精读长难句、归纳阅读与完形错因、查词并精确定位到上海高考考纲词表"第几页第几个词条"，再按四级/六级/考研扩展词汇与词组。

适用于支持 skill 机制的 AI 客户端（如 Claude Code / Claude.ai / DeepSeek Harness 等），把整个目录放进客户端的 skills 目录即可。

## 它解决什么问题

大学生英语辅导里的四个高频请求，恰好对应四种工作流：

| 学生发来 | 走哪个模式 | 输出什么 |
|---|---|---|
| 一篇作文 | 批改 | 分数 + 档位 + 3~5 处高价值修改 + 优化全文 |
| "不会写" | 带写 | 段落分工 → 可替换句式 → 范文（标注哪几句必须换） |
| 阅读原文 / 长难句 / 错题 | 精读与做题 | 逐句拆主干、地道译文、错因分类、可迁移判定规则 |
| 一个单词 / 短语 / 整段文章 | 查词 | 词表页码定位 + 释义 + 书中搭配 + 四六级考研扩展 |

## 目录结构

```
college-english-skill/
├── SKILL.md                       # 主文件：模式路由 + 四种工作流
├── references/
│   ├── reading-methods.md         # 阅读四类陷阱、完形五类突破口、Part B 七条判定、翻译拆句、熟词生义表
│   ├── writing-grading.md         # 0–10 / 0–20 六档、扣分三步、失分清单、翻译评分点
│   ├── writing-library.md         # 替换表、可用与写烂的套话、9 类书信骨架、图表/图画模板、专题语料
│   ├── vocab-system.md            # 多义词怎么排、搭配怎么讲、scan 结果怎么读
│   ├── cultural-background.md     # 美国两党、经济、法律、媒体背景
│   └── prompts.md                 # 6 个深度批改提示词（原文照录）
├── data/
│   ├── gaokao.jsonl               # 上海高考考纲词表 4374 条（含页码/释义/书中词组/派生词）
│   ├── appendix.jsonl             # 词表附录 455 条（易错介词短语 / 必背句式 / 知识点）
│   ├── expansion.jsonl            # 四级/六级/考研 302 条，按语义场分组
│   ├── notebook-phrases.jsonl     # 考研真题词组 109 条，带用法备注
│   └── hot-senses.json            # 熟词生义表 60 条
└── scripts/
    ├── lookup.py                  # 查词 / 查页 / 扫文
    └── build_data.py              # 从分页转录结果重建词库
```

## 安装

把整个目录复制到客户端的 skills 目录，例如：

```bash
# Claude Code / 兼容 skills 的客户端
cp -r college-english-skill ~/.claude/skills/

# DeepSeek Harness
cp -r college-english-skill ~/.dsh/skills/
```

之后对话里提到"帮我改作文""这道阅读为什么选 C""resilience 考纲里有吗"，skill 会自动触发。

## 用法（脚本可单独跑）

`lookup.py` 只依赖 Python 标准库，不需要安装任何第三方包。

```bash
python scripts/lookup.py resilience           # 查词：词表页码 + 词形还原 + 拼写建议
python scripts/lookup.py "take on"            # 查词组：落到所属词条并给页码
python scripts/lookup.py --page 179           # 列出该页全部词条
python scripts/lookup.py --scan "一段英文"     # 原文标注 + 三档重点词
python scripts/lookup.py --scan --top 8 "…"   # 只看最重要的 8 个
python scripts/lookup.py --stats              # 词库规模
```

`--scan` 是精读备课的主入口：把原文重排一遍、在重点词后插 `〔n〕`，再按 **★★★必看 / ★★该会 / ★认识即过** 分三档，每条带页码、释义、书中搭配。

## 数据说明与版权

- `data/gaokao.jsonl` 与 `data/appendix.jsonl` 是对**上海教育出版社《名校名师 高考英语考纲词汇全攻略》（郭宏伟 编，第 2 版，2021）**的逐页转录（原书为扫描件，无文字层，通过页面图像识别整理而成）。**这两份文件的著作权属于原书作者与出版方**，本仓库不主张任何权利。
- 如果你要**公开发布**本仓库，建议删除上面两个文件，只保留方法、脚本与自建数据；使用者可用自己合法持有的纸质书，通过 `scripts/build_data.py` 生成自己的词库。
- `data/expansion.jsonl`、`data/notebook-phrases.jsonl`、`data/hot-senses.json` 与 `references/` 下的教学文档为原创整理。
- `references/prompts.md` 中的六个提示词转自公开经验贴（virtual 小满，26 考研英语一 93 分），已注明出处，正文照录。

## 重建词库

`build_data.py` 读入 `ocr/*.jsonl`（每行一个词条，字段见脚本注释），输出 `data/gaokao.jsonl` 与 `data/appendix.jsonl`，并打印坏行、缺页、空释义等自检信息。

```bash
python scripts/build_data.py <ocr目录> <data目录>
```

## 已知局限

1. 词库来自扫描件识别，**可能有少量拼写或义项误差**，尤其形近词、上标标号；书中的"辨析框"未收录。
2. 每个词条最多收 4 条词组（原书有些条目有 8–10 条），超出的未进库。
3. 附录按原书行结构转录，故计 388 条短语，而非书封面所称 584 条。
4. `--scan` 的扩展库（302 词 + 109 词组）覆盖高频学术词，**不是穷尽的**；没被标出不等于不用背。
5. 少数页面页眉页码被二维码遮挡，按 `PDF 序号 − 7` 推定，与前后页连续。

## License

代码部分（`scripts/`）可自由使用；`data/gaokao.jsonl`、`data/appendix.jsonl` 不随本仓库授权，权利归原书作者与出版方。

> **注意：本仓库不含 data/gaokao.jsonl 与 data/appendix.jsonl。** 这两份是对《名校名师 高考英语考纲词汇全攻略》（上海教育出版社）的转录，著作权归原书作者与出版方，故未随仓库分发。请用自己合法持有的纸质书，按 `scripts/build_data.py` 的格式生成自己的词库；其余文件可独立使用。

