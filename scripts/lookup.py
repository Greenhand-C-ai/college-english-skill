#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查词：把学生问的词精确落到上海高考考纲词表的某个词条上，并给出扩展考试用法。

用法：
    python lookup.py resilience                # 查一个或多个词
    python lookup.py "take on" "account for"   # 查短语（会落到所属词条并给页码）
    python lookup.py --page 179                # 列出词表第 179 页的全部词条
    python lookup.py --scan "一段英文原文"      # 原文标注 + 分三档标出重点词
    python lookup.py --scan --all "原文"        # 连"认识即过"的词也列出来
    python lookup.py --scan --top 8 "原文"      # 只看最重要的 8 个
    python lookup.py --stats                   # 看词库规模
    python lookup.py --json resilience         # 机器可读输出

--scan 的打分依据：超纲词、文中复现、多义、书中搭配多、词组、熟词生义各加权；
极基础词（make/take/good/time…）降权，避免"满屏都是重点"。

数据：../data/gaokao.jsonl（正文词条）、../data/appendix.jsonl（附录短语/句式）、
      ../data/expansion.jsonl + ../data/notebook-phrases.jsonl（四级/六级/考研扩展）、
      ../data/hot-senses.json（熟词生义表）。
"""
from __future__ import annotations

import difflib
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(BASE), "data")

POS_ORDER = ["n.", "v.", "vt.", "vi.", "a.", "ad.", "prep.", "conj.", "pron.", "num.", "int."]


# ---------------------------------------------------------------- 载入

def _load(name):
    path = os.path.join(DATA, name)
    rows = []
    if not os.path.exists(path):
        return rows
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and obj.get("w"):
                rows.append(obj)
    return rows


class Bank:
    def __init__(self):
        self.gaokao = [r for r in _load("gaokao.jsonl") if not r.get("kind")]
        self.appendix = _load("appendix.jsonl") or [
            r for r in _load("gaokao.jsonl") if r.get("kind")
        ]
        self.expansion = _load("expansion.jsonl") + _load("notebook-phrases.jsonl")

        self.by_word = {}
        for r in self.gaokao:
            self.by_word.setdefault(norm(r["w"]), []).append(r)
        self.by_phrase = {}
        for r in self.appendix:
            self.by_phrase.setdefault(norm_expand(r["w"]), []).append(r)
        self.exp_by_word = {}
        for r in self.expansion:
            self.exp_by_word.setdefault(norm(r["w"]), []).append(r)
        # 词组索引：词表里绝大多数搭配不是独立词条，而是挂在某个词条下面。
        # 学生问 "take on" 时必须能落到 take 那一条上，否则会误判成"未收录"。
        self.ph_index = {}
        for r in self.gaokao:
            for p in r.get("ph") or []:
                key = en_part(p)
                if key:
                    self.ph_index.setdefault(key, []).append((r, p))
        # 扩展词库（四级/六级/考研 + 考研词组）：考纲词表里没有的词，也要能被 scan 标出来
        self.exp_index = {}
        for r in self.expansion:
            self.exp_index.setdefault(norm_expand(r["w"]), r)
        self.pages = {}
        for r in self.gaokao:
            pg = r.get("pg")
            if isinstance(pg, int):
                self.pages.setdefault(pg, []).append(r)
        for pg in self.pages:
            self.pages[pg].sort(key=lambda r: r.get("i", 0))
        # 附录页单独存，--page 时一并展示
        self.app_pages = {}
        for r in self.appendix:
            pg = r.get("pg")
            if isinstance(pg, int):
                self.app_pages.setdefault(pg, []).append(r)
        for pg in self.app_pages:
            self.app_pages[pg].sort(key=lambda r: r.get("i", 0))


def norm(s):
    s = s.strip().lower()
    s = s.replace("’", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"\s+", " ", s)
    return s.strip(" .,;:!?")


def norm_expand(s):
    return re.sub(r"[^a-z' -]", " ", norm(s)).strip()


def en_part(phrase):
    """取词组里的英文部分（第一个汉字之前），归一化成查询键。"""
    s = str(phrase)
    s = re.split(r"[\u4e00-\u9fff]", s)[0]
    s = s.replace("…", " ").replace("...", " ")
    s = re.sub(r"[^A-Za-z' -]", " ", s)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


def norm_lv(s):
    return (s or "").replace("·", "/").replace("，", "/")


# ---------------------------------------------------------------- 词形归原

IRREGULAR = {
    "is": "be", "are": "be", "was": "be", "were": "be", "been": "be", "being": "be",
    "has": "have", "had": "have", "having": "have", "does": "do", "did": "do", "done": "do",
    "went": "go", "gone": "go", "saw": "see", "seen": "see", "took": "take", "taken": "take",
    "made": "make", "said": "say", "found": "find", "thought": "think", "told": "tell",
    "became": "become", "began": "begin", "begun": "begin", "brought": "bring", "bought": "buy",
    "caught": "catch", "chose": "choose", "chosen": "choose", "came": "come", "cut": "cut",
    "drove": "drive", "driven": "drive", "ate": "eat", "eaten": "eat", "fell": "fall",
    "fallen": "fall", "felt": "feel", "fought": "fight", "flew": "fly", "flown": "fly",
    "forgot": "forget", "forgotten": "forget", "got": "get", "gotten": "get", "gave": "give",
    "given": "give", "grew": "grow", "grown": "grow", "heard": "hear", "held": "hold",
    "kept": "keep", "knew": "know", "known": "know", "led": "lead", "left": "leave",
    "lent": "lend", "lost": "lose", "meant": "mean", "met": "meet", "paid": "pay",
    "put": "put", "read": "read", "rode": "ride", "risen": "rise", "rose": "rise",
    "ran": "run", "said": "say", "sold": "sell", "sent": "send", "set": "set",
    "shook": "shake", "shaken": "shake", "shone": "shine", "shot": "shoot", "showed": "show",
    "shown": "show", "shrank": "shrink", "shrunk": "shrink", "sang": "sing", "sung": "sing",
    "sat": "sit", "slept": "sleep", "spoke": "speak", "spoken": "speak", "spent": "spend",
    "stood": "stand", "stole": "steal", "stolen": "steal", "swam": "swim", "swum": "swim",
    "taught": "teach", "threw": "throw", "thrown": "throw", "understood": "understand",
    "won": "win", "wore": "wear", "worn": "wear", "wrote": "write", "written": "write",
    "sought": "seek", "bred": "breed", "sown": "sow", "sowed": "sow", "outshone": "outshine",
    "indices": "index", "curricula": "curriculum", "phenomena": "phenomenon",
    "criteria": "criterion", "bacteria": "bacterium", "stimuli": "stimulus",
    "crises": "crisis", "fungi": "fungus", "matrices": "matrix", "vertices": "vertex",
    "analyses": "analysis", "emphases": "emphasis", "theses": "thesis",
    "children": "child", "men": "man", "women": "woman", "feet": "foot", "teeth": "tooth",
    "mice": "mouse", "people": "person", "lives": "life", "wives": "wife", "knives": "knife",
}


def candidates(word: str):
    """给一个词生成"可能的原形"候选，按可信度排序。"""
    w = norm(word)
    out = [w]
    if w in IRREGULAR:
        out.append(IRREGULAR[w])
    rules = [
        (r"(.+)ies$", r"\1y"), (r"(.+)ves$", r"\1f"), (r"(.+)ves$", r"\1fe"),
        (r"(.+)es$", r"\1"), (r"(.+)s$", r"\1"),
        (r"(.+)ied$", r"\1y"), (r"(.+)ed$", r"\1"), (r"(.+)ed$", r"\1e"),
        (r"(.+)ying$", r"\1y"), (r"(.+)ing$", r"\1"), (r"(.+)ing$", r"\1e"),
        (r"(.+)ier$", r"\1y"), (r"(.+)iest$", r"\1y"), (r"(.+)er$", r"\1"),
        (r"(.+)est$", r"\1"), (r"(.+)ily$", r"\1y"), (r"(.+)ly$", r"\1"),
        (r"(.+)ally$", r"\1al"), (r"(.+)ness$", r"\1"), (r"(.+)ment$", r"\1"),
        (r"(.+)tion$", r"\1te"), (r"(.+)sion$", r"\1"), (r"(.+)ity$", r"\1e"),
        (r"(.+)ance$", r"\1"), (r"(.+)ence$", r"\1"), (r"(.+)ist$", r"\1"),
        (r"(.+)ism$", r"\1"), (r"(.+)ize$", r"\1"), (r"(.+)ise$", r"\1"),
    ]
    for pat, rep in rules:
        m = re.match(pat, w)
        if m:
            out.append(re.sub(pat, rep, w))
    # 双写辅音还原：stopped -> stop
    m = re.match(r"(.+?)([bdgklmnprt])\2(ed|ing|er|est)$", w)
    if m:
        out.append(m.group(1) + m.group(2))
    # 否定前缀剥离
    for pre in ("un", "in", "im", "il", "ir", "dis", "non", "mis", "over", "under", "re"):
        if w.startswith(pre) and len(w) > len(pre) + 2:
            out.append(w[len(pre):])
    seen, uniq = set(), []
    for c in out:
        if c and c not in seen:
            seen.add(c)
            uniq.append(c)
    return uniq


# ---------------------------------------------------------------- 查询

def find(word):
    """返回 (词表条目列表, 命中方式, 实际查到的词)。"""
    raw = word.strip()
    w = norm(raw)
    hits = []
    # 1) 原词直接命中
    if w in BANK.by_word:
        hits = [("exact", w, BANK.by_word[w])]
    # 2) 短语命中（附录 / 词条 w 里带空格的）
    if not hits and w in BANK.by_phrase:
        hits = [("phrase", w, BANK.by_phrase[w])]
    # 3) 词形还原（只有在这个词本身不是已知词条时才做，否则 undermine 会被错误还原成 mine、
    #    inequality 会被还原成 equality）
    if not hits and w not in BANK.exp_index:
        for cand in candidates(w)[1:]:
            if cand in BANK.by_word:
                hits = [("lemma", cand, BANK.by_word[cand])]
                break
    # 4) 短语包含（学生写的是短语里的一部分）
    if not hits and " " in w:
        for key, rows in BANK.by_phrase.items():
            if w in key:
                hits = [("phrase-part", key, rows)]
                break
    # 5) 词条 w 里包含该词的多词条目
    if not hits:
        for key, rows in BANK.by_word.items():
            if " " in key and w in key.split():
                hits = [("in-phrase", key, rows)]
                break
    # 6) 该搭配挂在某词条的 ph 下（如 take on 收在 take 里）
    if not hits and w in BANK.ph_index:
        rows, phs = [], []
        for r, p in BANK.ph_index[w]:
            if r not in rows:
                rows.append(r)
            phs.append(p)
        hits = [("ph-hit", w, rows)]
    # 7) 部分匹配：look forward to ⊂ look forward to doing sth
    if not hits and " " in w:
        candidates_ = [k for k in BANK.ph_index if k.startswith(w + " ") or (" " + w + " ") in (" " + k + " ")]
        if candidates_:
            best = min(candidates_, key=len)
            hits = [("ph-hit", best, [r for r, _ in BANK.ph_index[best]])]
    return hits


def exp_for(word):
    w = norm(word)
    for cand in [w] + candidates(w):
        if cand in BANK.exp_by_word:
            return cand, BANK.exp_by_word[cand]
    return None, []


def fmt_entry(r, show_deriv=True):
    bits = []
    w = r.get("w", "")
    pos = r.get("pos") or ""
    cn = r.get("cn") or ""
    star = "（超纲常用词）" if r.get("x") else ""
    head = f"{w}" + (f" {pos}" if pos else "")
    bits.append(f"{head}{star}")
    if cn:
        bits.append(f"  释义：{cn}")
    ph = r.get("ph") or []
    if ph:
        bits.append("  书中词组：" + " ／ ".join(str(p) for p in ph))
    if show_deriv:
        d = r.get("d")
        if d:
            bits.append(f"  派生/同族：{d}")
    return "\n".join(bits)


def cmd_word(words):
    for raw in words:
        print(f"=== {raw} ===")
        hits = find(raw)
        if hits:
            mode, key, rows = hits[0]
            if mode == "lemma":
                print(f"（按词形还原到原形：{key}）")
            elif mode == "ph-hit":
                print(f"（「{key}」不是独立词条，而是收在下面这个词条下的词组）")
            elif mode in ("phrase", "phrase-part", "in-phrase"):
                print("（匹配到词组/多词条目）")
            for r in rows:
                pg = r.get("pg")
                idx = r.get("i")
                num = r.get("n")
                loc = f"第 {pg} 页" if isinstance(pg, int) else "页码缺失"
                if idx:
                    loc += f" · 该页第 {idx} 条"
                if num:
                    loc += f" · 全书第 {num} 条"
                print(f"【词表定位】{loc}")
                print(fmt_entry(r))
            if mode == "ph-hit":
                shown = [p for _, p in BANK.ph_index.get(key, []) if en_part(p) == key]
                if shown:
                    print("  命中词组：" + " ／ ".join(shown[:6]))
        else:
            print("【词表定位】未收录于上海高考考纲词表")
            close = difflib.get_close_matches(norm(raw), list(BANK.by_word), n=3, cutoff=0.8)
            if close:
                print("  拼写相近的词条：" + ", ".join(close))

        # 相关同族词
        related = []
        stem = hits[0][1] if hits else norm(raw)
        for key, rows in BANK.by_word.items():
            if key == stem or len(key) < 4:
                continue
            if stem and (key.startswith(stem[: max(4, len(stem) - 2)]) or stem.startswith(key[: max(4, len(key) - 2)])):
                related.append(key)
        related = sorted(set(related))[:8]
        if related:
            print("【同族/近邻词条】" + ", ".join(related))

        base, exps = exp_for(raw)
        if exps:
            e = exps[0]
            lv = norm_lv(e.get("lv", ""))
            print(f"【扩展考试】{lv or '扩展'} · {e.get('pos','')} {e.get('cn','')}".rstrip())
            if e.get("ph"):
                print("  高频搭配：" + " ／ ".join(e["ph"]))
            if e.get("syn"):
                print(f"  近义：{e['syn']}")
            if e.get("conf"):
                print(f"  易混：{e['conf']}")
            if e.get("note"):
                print(f"  用法/备注：{e['note']}")
        print()


def cmd_page(n):
    rows = BANK.pages.get(n, [])
    app = BANK.app_pages.get(n, [])
    if not rows and not app:
        print(f"词表第 {n} 页没有数据（检查页码，或先把 OCR 结果合并进 data/gaokao.jsonl）")
        return
    if rows:
        print(f"=== 词表第 {n} 页（{len(rows)} 个词条）===")
        for r in rows:
            star = "*" if r.get("x") else ""
            pos = r.get("pos") or ""
            cn = r.get("cn") or ""
            print(f"{r.get('i', 0):>2}. {star}{r['w']}  {pos}  {cn}")
            if r.get("ph"):
                print("    " + " ／ ".join(r["ph"]))
    if app:
        print(f"=== 附录第 {n} 页（{len(app)} 条）===")
        for r in app:
            kind = {"phrase": "短语", "sentence": "句式", "point": "知识点"}.get(r.get("kind"), "")
            print(f"{r.get('i', 0):>2}. 〔{kind}〕{r['w']}  {r.get('cn') or ''}")


STOPWORDS = set("""a an the be is am are was were been being do does did done have has had having
will would shall should can could may might must ought to of in on at by for with from into onto
about above after against along among around as before behind below beneath beside between beyond
during except inside like near off out outside over past since through throughout till toward towards
under until up upon within without and or but nor so yet if then than that this these those there
here when where while why how what which who whom whose it its they them their he him his she her
we us our you your i me my mine not no nor all any both each every few many much more most other
some such own same only just very too also again further once twice ever never always often sometimes
still even else rather quite almost enough less least well back down away forth apart aside
because although though unless whether whilst whereas despite besides therefore however moreover
meanwhile nevertheless nonetheless furthermore accordingly consequently thus hence indeed perhaps
s t d ll re ve m n""".split())

# 极基础词：几乎不会有人不认识，scan 时压到最低，避免"满屏都是重点"
BASE_WORDS = set("""make take get give go come see know think say tell ask want need use find work
call try keep let begin seem help talk turn start show hear play run move live believe hold bring
happen write sit stand lose pay meet include continue set learn change understand watch follow stop
create speak read allow add spend grow open walk win offer remember love consider appear buy wait
serve die send expect build stay fall cut reach kill remain put mean become leave feel look
good bad big small new old long high low right left first last next early late young large great
time year day way thing man woman people life world house school family friend money book word
hand eye face place name number part end side kind sort sort type lot bit
now today tomorrow yesterday tonight home soon today ago already""".split())

_TIER = [("★★★", "必看"), ("★★", "该会"), ("★", "认识即过")]


def _is_noise(word: str) -> bool:
    w = norm(word)
    return len(w) < 3 or w in STOPWORDS


def _load_hot():
    path = os.path.join(DATA, "hot-senses.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            obj = json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}
    return {k: v for k, v in obj.items() if not k.startswith("_") and isinstance(v, dict)}


HOT = None


def _n_senses(cn: str) -> int:
    return len([s for s in re.split(r"[;；]", cn or "") if s.strip()])


def _lemma_of(tok: str):
    """token → (kind, 词条键)；命中不到返回 (None, None)。
    顺序：原词是否是已知词条（考纲 → 扩展库），再看还原后的形式（考纲 → 扩展库）。"""
    if _is_noise(tok):
        return None, None
    w = norm(tok)
    if w in BANK.by_word:
        return "word", w
    if w in BANK.exp_index:
        return "exp", w
    derived = candidates(w)[1:]
    for cand in derived:
        if cand in BANK.by_word:
            return "word", cand
    for cand in derived:
        if cand in BANK.exp_index:
            return "exp", cand
    if w in BANK.by_phrase and " " not in w:
        return "phrase", w
    return None, None


def _entry_of(key: str, kind: str):
    if kind == "phrase":
        rows = BANK.by_phrase.get(key) or BANK.by_word.get(key)
        if rows:
            return rows[0]
        # 词组多半挂在某个词条下面（如 according to 收在 according 里）
        hits = BANK.ph_index.get(key)
        if hits:
            return hits[0][0]
        return BANK.exp_index.get(key)
    if kind == "exp":
        return BANK.exp_index.get(key)
    rows = BANK.by_word.get(key)
    return rows[0] if rows else None


def _scan_spans(text: str):
    """找出原文里所有命中的位置；词组优先于其内部的单词，返回不重叠的 span 列表。"""
    low = text.lower()
    spans = []
    multi = set()
    for k in BANK.by_phrase:
        if len(k.split()) >= 2:
            multi.add(k)
    for k in BANK.by_word:
        if " " in k:
            multi.add(k)
    for k in BANK.ph_index:
        if len(k.split()) >= 2:
            multi.add(k)
    for k in BANK.exp_index:
        if len(k.split()) >= 2:
            multi.add(k)
    seen_phrase = set()
    for k in sorted(multi, key=len, reverse=True):
        if k in seen_phrase:
            continue
        pat = r"(?<![A-Za-z])" + re.escape(k) + r"(?![A-Za-z])"
        kind = "phrase" if (k in BANK.by_phrase or " " in k) else "exp"
        for m in re.finditer(pat, low):
            spans.append((m.start(), m.end(), kind, k))
        seen_phrase.add(k)
    for m in re.finditer(r"[A-Za-z][A-Za-z'-]*", text):
        kind, key = _lemma_of(m.group(0))
        if key:
            spans.append((m.start(), m.end(), kind, key))
    spans.sort(key=lambda s: (s[0], -(s[1] - s[0])))
    picked, last_end = [], -1
    for s in spans:
        if s[0] >= last_end:
            picked.append(s)
            last_end = s[1]
    return picked


def _ph_cn(entry, key):
    """词组本身的中文（书上是 'to a certain extent 在一定程度上' 这种格式）。"""
    for p in (entry or {}).get("ph") or []:
        if en_part(p) == key:
            m = re.search(r"[\u4e00-\u9fff]", str(p))
            if m:
                return str(p)[m.start():].strip()
    return ""


def _score(key, kind, occurs, surfaces, entry):
    """给"值不值得花时间"打分，并返回理由列表。"""
    score, why = 0, []
    if kind == "phrase":
        score += 4
        why.append("词组")
        if entry and entry.get("x"):
            score += 4
            why.append("超纲")
        if occurs >= 2:
            score += min(3 * (occurs - 1), 6)
            why.append(f"复现{occurs}次")
        if HOT and key in HOT:
            score += 3
            why.append("熟词生义")
        if key in BASE_WORDS:
            score -= 6
        return score, why
    if kind == "exp":
        score += 5
        why.append("考纲未收")
        if occurs >= 2:
            score += min(3 * (occurs - 1), 6)
            why.append(f"复现{occurs}次")
        if HOT and key in HOT:
            score += 3
            why.append("熟词生义")
        if key in BASE_WORDS:
            score -= 4
        return score, why
    if entry and entry.get("x"):
        score += 4
        why.append("超纲")
    if occurs >= 2:
        score += min(3 * (occurs - 1), 6)
        why.append(f"复现{occurs}次")
    cn = (entry or {}).get("cn", "")
    if _n_senses(cn) >= 4:
        score += 2
        why.append("多义")
    if len((entry or {}).get("ph") or []) >= 3:
        score += 2
        why.append("搭配多")
    if entry and surfaces and norm(entry.get("w", key)) not in {norm(s) for s in surfaces}:
        score += 1
        why.append("词形变化")
    if HOT and key in HOT:
        score += 3
        why.append("熟词生义")
    if key in BASE_WORDS:
        score -= 6
    return score, why


def cmd_scan(text, show_all=False, top=None):
    global HOT
    if HOT is None:
        HOT = _load_hot()
    spans = _scan_spans(text)
    if not spans:
        print("这段文字里没有命中词表的词（或数据尚未合并）")
        return

    # 汇总：每个 key 出现几次、出现过哪些形态
    occurs, surfaces, kindof = {}, {}, {}
    for st, en, kind, key in spans:
        occurs[key] = occurs.get(key, 0) + 1
        surfaces.setdefault(key, set()).add(text[st:en])
        kindof.setdefault(key, kind)

    scored = []
    for key, occ in occurs.items():
        kind = kindof[key]
        entry = _entry_of(key, kind)
        sc, why = _score(key, kind, occ, surfaces.get(key, set()), entry)
        scored.append({"key": key, "kind": kind, "n": occ, "score": sc, "why": why,
                       "entry": entry, "surf": sorted(surfaces.get(key, set()))})
    scored.sort(key=lambda x: (-x["score"], (x["entry"] or {}).get("pg") or 9999, x["key"]))

    # 分档：超出高考考纲的词（含扩展库）、熟词生义、以及综合分很高的词，才值得花时间
    tier = []
    for x in scored:
        e = x["entry"] or {}
        hot = bool(HOT and x["key"] in HOT)
        if x["kind"] == "exp" or e.get("x") or hot or x["score"] >= 7:
            x["tier"] = 0
        elif x["score"] >= 3:
            x["tier"] = 1
        else:
            x["tier"] = 2
        tier.append(x)

    pool = [x for x in tier if x["key"] not in BASE_WORDS]
    marked = [x for x in pool if x["tier"] < 2 or show_all]
    if top:
        marked = marked[:top]
    keep = {x["key"] for x in marked}
    # 编号按原文出现顺序，读者顺着文章往下读时序号是递增的
    num = {}
    for st, en, kind, key in spans:
        if key in keep and key not in num:
            num[key] = len(num) + 1

    # 原文标注版
    print("=== 原文标注 ===")
    print(f"（〔n〕= 重点词，★ 越多越该花时间：★★★必看 / ★★该会；共标出 {len(num)} 个词）")
    print()
    out, pos = [], 0
    for st, en, kind, key in spans:
        if key not in num:
            continue
        if st < pos:
            continue
        out.append(text[pos:st])
        out.append(f"{text[st:en]}〔{num[key]}〕")
        pos = en
    out.append(text[pos:])
    print("".join(out).strip())
    print()

    # 按档列出
    tiers = (0, 1, 2) if show_all else (0, 1)
    for t in tiers:
        group = [x for x in marked if x["tier"] == t]
        if not group:
            continue
        label = _TIER[t][1]
        print(f"=== {_TIER[t][0]} {label}（{len(group)} 条）===")
        for x in group:
            e = x["entry"] or {}
            pg = e.get("pg")
            if isinstance(pg, int):
                loc = f"第 {pg} 页"
            elif e.get("lv"):
                loc = f"{norm_lv(e.get('lv'))} 词库（考纲词表未收）"
            else:
                loc = "页码缺失"
            flag = " · ".join(x["why"]) if x["why"] else "考纲词"
            if x["kind"] == "exp":
                flag = " · ".join(w for w in x["why"] if w != "考纲未收") or "考纲未收"
            surf = "／".join(x["surf"][:3])
            head = x["key"] if not surf or norm(surf.split("／")[0]) == norm(x["key"]) else f"{x['key']}（文中作 {surf}）"
            cn = e.get("cn", "")
            if x["kind"] == "phrase":
                own = _ph_cn(e, x["key"])
                if own:
                    cn = own
                    if e.get("w") and " " not in e.get("w", ""):
                        loc += f"（收在 {e['w']} 词条下）"
            if t == 2:
                # 认识即过：一行一条，不占版面
                print(f"{num[x['key']]:>2}. {head}  {loc}  {cn}")
                continue
            print(f"{num[x['key']]:>2}. {head}")
            print(f"    {loc} · {flag}")
            print(f"    释义：{cn}")
            if t == 0:
                hs = HOT.get(x["key"]) if HOT else None
                if hs:
                    print(f"    生义：{hs.get('s','')}" + (f"（{hs['n']}）" if hs.get("n") else ""))
                ph = e.get("ph") or []
                if ph:
                    label = "高频搭配" if x["kind"] == "exp" else "书中搭配"
                    print(f"    {label}：{' ／ '.join(ph[:3])}")
                if e.get("note"):
                    print(f"    用法：{e['note']}")
        print()

    rest = [x for x in pool if x["tier"] == 2 and x["key"] not in num]
    if rest and not show_all:
        names = "、".join(x["key"] for x in rest[:14])
        more = "……" if len(rest) > 14 else ""
        print(f"另有 {len(rest)} 个命中词属「认识即过」：{names}{more}")
        print("（加 --all 可看全部；这些词不认识也可以先跳过）")
    print()
    star = sum(1 for x in marked if x["tier"] == 0)
    exp_n = sum(1 for x in marked if x["kind"] == "exp")
    if star:
        tail = f"（其中 {exp_n} 个是考纲外的六级/考研词）" if exp_n else ""
        print(f"建议：先把上面 {star} 个★★★{tail}连同书中搭配过一遍，再读原文；其余认识即过，别在精读时耗时间。")
    else:
        print("建议：这段没有超纲、复现或熟词生义的词，先读通再看标出的词组搭配即可。")



def cmd_stats():
    print(f"正文词条：{len(BANK.gaokao)}")
    print(f"附录条目：{len(BANK.appendix)}")
    print(f"扩展词条：{len(BANK.expansion)}")
    pages = sorted(BANK.pages)
    if pages:
        print(f"页码范围：{pages[0]} – {pages[-1]}")
    letters = {}
    for r in BANK.gaokao:
        k = r["w"][:1].lower()
        if k.isalpha():
            letters[k] = letters.get(k, 0) + 1
    if letters:
        print("分布：" + " ".join(f"{k}:{letters[k]}" for k in sorted(letters)))


def main(argv):
    BANK_ = None
    global BANK
    BANK = Bank()

    args = argv[1:]
    if not args:
        print(__doc__)
        return 1
    if args[0] in ("--stats", "-s"):
        cmd_stats()
        return 0
    if args[0] in ("--page", "-p"):
        if len(args) < 2:
            print("用法：--page 179")
            return 1
        for a in args[1:]:
            if a.isdigit():
                cmd_page(int(a))
            else:
                print(f"跳过非数字参数：{a}")
        return 0
    if args[0] == "--scan":
        rest = args[1:]
        show_all = "--all" in rest
        top = None
        if "--top" in rest:
            i = rest.index("--top")
            try:
                top = int(rest[i + 1])
                rest = rest[:i] + rest[i + 2:]
            except (IndexError, ValueError):
                rest = rest[:i] + rest[i + 1:]
        rest = [a for a in rest if a != "--all"]
        text = " ".join(rest)
        if not text.strip():
            text = sys.stdin.read()
        cmd_scan(text, show_all=show_all, top=top)
        return 0
    if args[0] == "--json":
        out = []
        for w in args[1:]:
            hits = find(w)
            _, exps = exp_for(w)
            out.append({
                "query": w,
                "hits": [
                    {"mode": m, "key": k, "entries": rows} for m, k, rows in hits
                ],
                "expansion": exps,
            })
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    if args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd_word(args)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
