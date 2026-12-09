#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 ocr/*.jsonl（分页转录结果）合并、清洗、校验成 skill 的 data/ 词库。

用法：
    python build_data.py <ocr目录> <skill_data目录>

做的事：
  1. 逐行解析（坏行不静默丢弃，全部报出来）
  2. 字段规范化（去空白、小写词条、x/pos/cn/ph 兜底）
  3. 按 (w, pg) 去重，保留首次出现
  4. 页面内按出现顺序编号 i（从 1 开始）
  5. kind=phrase/sentence 的分流到 appendix.jsonl
  6. 输出 gaokao.jsonl / appendix.jsonl，并打印缺页、空页、重复、异常字段统计
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict


def clean_str(v, limit=None):
    if v is None:
        return ""
    s = str(v).strip()
    s = re.sub(r"\s+", " ", s)
    s = s.replace("，", ";").replace("；", ";").replace("、", ";")
    s = re.sub(r";\s*;+", ";", s)
    return s.strip("; ") if limit is None else s.strip("; ")[:limit]


def parse_ph(v):
    if not v:
        return []
    if isinstance(v, str):
        v = [v]
    out = []
    for item in v:
        s = clean_str(item)
        if s:
            out.append(s)
    return out[:5]


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 1
    ocr_dir, data_dir = argv[1], argv[2]
    os.makedirs(data_dir, exist_ok=True)

    files = sorted(glob.glob(os.path.join(ocr_dir, "*.jsonl")))
    if not files:
        print(f"没有找到 jsonl：{ocr_dir}")
        return 1

    rows, bad, dup, skipped = [], [], 0, 0
    seen = set()
    pages_seen = Counter()

    for path in files:
        with open(path, "r", encoding="utf-8-sig") as f:
            for lineno, line in enumerate(f, 1):
                line = line.strip()
                if not line or line.startswith("```"):
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError as e:
                    bad.append((os.path.basename(path), lineno, str(e), line[:90]))
                    continue
                if not isinstance(obj, dict):
                    bad.append((os.path.basename(path), lineno, "not-object", line[:90]))
                    continue
                if obj.get("skip"):
                    skipped += 1
                    continue
                w = clean_str(obj.get("w", ""))
                if not w:
                    bad.append((os.path.basename(path), lineno, "empty-w", line[:90]))
                    continue
                w = w.lower()
                pg = obj.get("pg")
                try:
                    pg = int(pg)
                except (TypeError, ValueError):
                    pg = None
                kind = obj.get("kind")
                cn_key = clean_str(obj.get("cn", ""), 90)
                # 同形异义（如 March 三月 / march 行进）释义不同，必须都保留，故把 cn 纳入去重键
                key = (w, pg, kind, cn_key)
                if key in seen:
                    dup += 1
                    continue
                seen.add(key)
                rec = {
                    "w": w,
                    "pg": pg,
                    "pos": clean_str(obj.get("pos", ""), 24),
                    "cn": clean_str(obj.get("cn", ""), 90),
                    "x": 1 if obj.get("x") in (1, "1", True, "true") else 0,
                    "ph": parse_ph(obj.get("ph")),
                }
                d = clean_str(obj.get("d", ""), 60)
                if d:
                    rec["d"] = d
                if kind:
                    rec["kind"] = kind
                rows.append(rec)
                if isinstance(pg, int):
                    pages_seen[pg] += 1

    # 页内排序 + 编号
    rows.sort(key=lambda r: (r["pg"] is None, r["pg"] or 0))
    idx_page = defaultdict(int)
    for r in rows:
        if isinstance(r["pg"], int):
            idx_page[r["pg"]] += 1
            r["i"] = idx_page[r["pg"]]

    # 全书连续编号（正文词条从 1 开始），用于"这是全表第几个词"
    seq = 0
    for r in rows:
        if r.get("kind"):
            continue
        seq += 1
        r["n"] = seq

    main_rows = [r for r in rows if not r.get("kind")]
    app_rows = [r for r in rows if r.get("kind")]

    def dump(name, items):
        path = os.path.join(data_dir, name)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            for r in items:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        return path

    p1 = dump("gaokao.jsonl", main_rows)
    p2 = dump("appendix.jsonl", app_rows)

    print(f"读入文件 {len(files)} 个")
    print(f"正文词条 {len(main_rows)} 条 -> {p1}")
    print(f"附录条目 {len(app_rows)} 条 -> {p2}")
    print(f"坏行 {len(bad)}，重复 {dup}，skip 页 {skipped}")
    for b in bad[:30]:
        print("  BAD", b)

    # 缺页检查（正文应为 1..313）
    if pages_seen:
        lo, hi = min(pages_seen), max(pages_seen)
        missing = [p for p in range(lo, hi + 1) if p not in pages_seen]
        print(f"页覆盖 {lo}-{hi}，共 {len(pages_seen)} 页有数据")
        if missing:
            show = ", ".join(map(str, missing[:40]))
            print(f"  缺 {len(missing)} 页：{show}{' ...' if len(missing) > 40 else ''}")

    # 质量抽查
    no_cn = [r for r in main_rows if not r["cn"]]
    no_pos = [r for r in main_rows if not r["pos"]]
    weird_w = [r for r in main_rows if not re.fullmatch(r"[a-z][a-z' -]*[a-z]", r["w"])]
    print(f"空释义 {len(no_cn)}，空词性 {len(no_pos)}，词条含异常字符 {len(weird_w)}")
    for r in weird_w[:15]:
        print("  WEIRD", r["w"])
    star = sum(1 for r in main_rows if r["x"])
    with_ph = sum(1 for r in main_rows if r["ph"])
    print(f"超纲标记 {star} 条，带词组 {with_ph} 条，词组总数 {sum(len(r['ph']) for r in main_rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
