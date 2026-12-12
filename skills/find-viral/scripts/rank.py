#!/usr/bin/env python3
"""找爆款：把记录下来的影片和广告算倍数、排名，写成一张表。

用法：
    python3 rank.py 记录.tsv                      # 印在屏幕上
    python3 rank.py 记录.tsv --out 爆款表.md       # 写成文件
    python3 rank.py 记录.tsv --min 2              # 只列 2 倍以上（默认 1.5）

记录.tsv 是 tab 分隔，第一行是栏名：
    platform account followers median value days variants hook length url note
不知道的格子留空。只用 Python 标准库。

怎么算（照顺序，用得上哪个就用哪个）：
  1. 有 median            → 倍数 = value ÷ median                     （标「中位数」）
  2. 同账号记了 4 条以上   → 倍数 = value ÷ 这几条的中位数              （标「同账号」）
  3. 有 followers          → 比值 = value ÷ followers，1 以上值得看     （标「÷粉丝」）
  4. 广告（有 days）       → 分数 = days + 2 × variants                 （标「广告」）
  都没有 → 列在「算不出」，不硬排。
"""
import sys as _sys
for _f in (_sys.stdout, _sys.stderr):   # Windows 的终端预设不是 UTF-8，印中文会出错
    try: _f.reconfigure(encoding="utf-8")
    except Exception: pass
import argparse
import csv
import statistics
import sys
from collections import defaultdict

MIN_PER_ACCOUNT = 4


def num(s):
    """'172000'、'17.2万'、'1.2w'、'3.4k'、'1,200' 都认；空的回 None。"""
    if s is None:
        return None
    s = str(s).strip().replace(",", "").replace("，", "")
    if not s:
        return None
    mult = 1
    low = s.lower()
    if low.endswith("万") or low.endswith("w"):
        mult, s = 10_000, s[:-1]
    elif low.endswith("亿"):
        mult, s = 100_000_000, s[:-1]
    elif low.endswith("k"):
        mult, s = 1_000, s[:-1]
    elif low.endswith("m"):
        mult, s = 1_000_000, s[:-1]
    try:
        return float(s) * mult
    except ValueError:
        return None


def fmt(n):
    if n is None:
        return ""
    n = float(n)
    if n >= 10_000:
        return f"{n / 10_000:.1f}万".replace(".0万", "万")
    return f"{n:,.0f}"


def load(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    if not rows:
        sys.exit("记录是空的：第一行要是栏名，下面每条一行，用 tab 分隔。")
    need = {"account", "value"}
    have = {k.strip() for k in rows[0].keys() if k}
    if not need <= have and "days" not in have:
        sys.exit(f"栏名不对。至少要有 account 和 value（广告要有 days）。现在有：{sorted(have)}")
    return [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in rows]


def score(rows):
    by_acct = defaultdict(list)
    for r in rows:
        v = num(r.get("value"))
        if v is not None and num(r.get("days")) is None:
            by_acct[(r.get("platform", ""), r.get("account", ""))].append(v)

    videos, ads, unknown = [], [], []
    for r in rows:
        v, med, fol = num(r.get("value")), num(r.get("median")), num(r.get("followers"))
        days, var = num(r.get("days")), num(r.get("variants")) or 0
        if days is not None:
            r["_score"], r["_how"] = days + 2 * var, "广告"
            r["_testing"] = days < 7 and var >= 3
            ads.append(r)
            continue
        if v is None:
            unknown.append(r)
            continue
        own = by_acct[(r.get("platform", ""), r.get("account", ""))]
        if med:
            r["_score"], r["_how"], r["_base"] = v / med, "中位数", med
        elif len(own) >= MIN_PER_ACCOUNT:
            m = statistics.median(own)
            if m > 0:
                r["_score"], r["_how"], r["_base"] = v / m, "同账号", m
            else:
                unknown.append(r)
                continue
        elif fol:
            r["_score"], r["_how"], r["_base"] = v / fol, "÷粉丝", fol
        else:
            unknown.append(r)
            continue
        videos.append(r)
    return videos, ads, unknown


def cell(s, n=40):
    s = (s or "").replace("|", "/").replace("\n", " ").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def link(r):
    u = r.get("url", "")
    return f"[看]({u})" if u.startswith("http") else ""


def render(videos, ads, unknown, min_mult):
    out = []
    accts = {(r.get("platform", ""), r.get("account", "")) for r in videos + ads + unknown}
    out.append(f"# 爆款表\n\n共 {len(videos) + len(ads) + len(unknown)} 条 · {len(accts)} 个账号"
               f" · 影片 {len(videos)} · 广告 {len(ads)} · 算不出 {len(unknown)}\n")

    n_vid = len(videos)
    if n_vid and n_vid < 12:
        out.append(f"> 影片只有 {n_vid} 条：只能当印象，不能当结论。40 条、6 个账号以上才算证据。\n")
    elif n_vid and n_vid < 40:
        out.append(f"> 影片 {n_vid} 条：看得出方向，还不够下定论。\n")

    # 用中位数算的和用粉丝算的不是同一把尺，分开排
    strong = sorted([r for r in videos if r["_how"] != "÷粉丝"], key=lambda r: -r["_score"])
    weak = sorted([r for r in videos if r["_how"] == "÷粉丝" and r["_score"] >= 1], key=lambda r: -r["_score"])

    def table(rows, head):
        out.append("| " + head + " | 平台 | 账号 | 这条 | 基准 | 算法 | 钩子 | 秒 | 在演什么 | 链接 |")
        out.append("|---|---|---|---|---|---|---|---|---|---|")
        for r in rows:
            out.append(f"| **{r['_score']:.1f}** | {r.get('platform','')} | {cell(r.get('account'),18)} | "
                       f"{fmt(num(r.get('value')))} | {fmt(r.get('_base'))} | {r['_how']} | "
                       f"{cell(r.get('hook'))} | {r.get('length','')} | {cell(r.get('note'),30)} | {link(r)} |")
        out.append("")

    if strong:
        hit = [r for r in strong if r["_score"] >= min_mult]
        # 没写钩子、链接、说明的行只是拿来算基准的，不列进表
        top = [r for r in hit if r.get("hook") or r.get("url") or r.get("note")]
        bare = len(hit) - len(top)
        out.append(f"## 影片：倍数 {min_mult:g} 以上（这条 ÷ 这个账号平常的）\n")
        if top:
            table(top, "倍数")
        else:
            out.append("没有。记到的都是这些账号平常的一天，再多看几个账号。\n")
        if bare:
            who = sorted({r.get("account", "") for r in hit if r not in top})
            out.append(f"另有 {bare} 条也过了 {min_mult:g} 倍，但只记了数字、没记是哪一条"
                       f"（{'、'.join(who)}）。回这些账号的主页补看。\n")
        rest = len(strong) - len(hit)
        if rest:
            out.append(f"另有 {rest} 条低过 {min_mult:g} 倍，是那些账号平常的数据，没有列出。\n")
        big = [r for r in top if r["_score"] >= 3]
        out.append(f"表里 3 倍以上的有 {len(big)} 条，这几条最值得拆。\n")

    if weak:
        out.append("## 影片：只有粉丝数可以比（这条 ÷ 粉丝，1 以上值得看）\n")
        out.append("> 这一组没有账号平常的数据，比不上面那组准。有空补上中位数再跑一次。\n")
        table(weak, "比值")

    if ads:
        out.append("## 广告：天数 + 2 × 版本数\n")
        run = sorted([r for r in ads if not r["_testing"]], key=lambda r: -r["_score"])
        test = sorted([r for r in ads if r["_testing"]], key=lambda r: -r["_score"])
        out.append("| 分数 | 专页 | 跑了几天 | 版本 | 开头 | 在卖什么 | 链接 |")
        out.append("|---|---|---|---|---|---|---|")
        for r in run:
            d = num(r.get("days"))
            tag = "稳定" if d >= 30 else ("过第一关" if d >= 7 else "刚开始")
            out.append(f"| **{r['_score']:.0f}** | {cell(r.get('account'),22)} | {d:.0f}（{tag}） | "
                       f"{num(r.get('variants')) or 1:.0f} | {cell(r.get('hook'))} | {cell(r.get('note'),30)} | {link(r)} |")
        out.append("")
        if test:
            out.append("**测试中**（没跑满 7 天，但已经开了 3 个版本以上）：" +
                       "、".join(cell(r.get("account"), 22) for r in test) + "\n")
        out.append("> 广告资料库看不到花费和成交。跑得久、版本多只是「他肯一直花钱」的间接讯号。\n")

    if unknown:
        out.append("## 算不出（缺这条的数据，或缺账号的中位数和粉丝数）\n")
        for r in unknown:
            out.append(f"- {r.get('platform','')} {r.get('account','')}：{cell(r.get('hook') or r.get('note'), 50)}")
        out.append("")

    # 同一个账号以外，有没有重复出现的题材要人来看；这里只提醒
    out.append("## 接下来人要看的\n")
    out.append("- 前几名的开头是不是同一种形状？出现在几个不同账号？")
    out.append("- 有没有同一个题材，被几个小账号各自拍火？")
    out.append("- 前三分之一和后三分之一，开头的字数和片长差多少？")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description="找爆款：算倍数、排名")
    ap.add_argument("tsv")
    ap.add_argument("--out")
    ap.add_argument("--min", type=float, default=1.5, help="只列这个倍数以上的影片（默认 1.5）")
    a = ap.parse_args()
    videos, ads, unknown = score(load(a.tsv))
    text = render(videos, ads, unknown, a.min)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"写好了：{a.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
