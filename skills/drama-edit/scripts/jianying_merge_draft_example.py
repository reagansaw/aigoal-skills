#!/usr/bin/env python3
"""把 Reagan 的前半草稿、三二一到那一句、v10 后半三条时间线原样合成一份新的分轨草稿，
再叠上字卡层、外观镜头、中文和马来文字幕。不动任何旧草稿。"""
import sys as _sys
for _f in (_sys.stdout, _sys.stderr):   # Windows 的终端预设不是 UTF-8，印中文会出错
    try: _f.reconfigure(encoding="utf-8")
    except Exception: pass
import json, os, sys, copy, uuid, re, shutil
import pyJianYingDraft as d
from pyJianYingDraft import Timerange

NAME = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))
def _jianying_folder():
    """剪映草稿夹。先看环境变量 JIANYING_DRAFTS；没有就用预设位置。不对的话到剪映「设置 → 草稿位置」看。"""
    if os.environ.get("JIANYING_DRAFTS"): return os.environ["JIANYING_DRAFTS"]
    if sys.platform == "win32":
        return os.path.join(os.environ.get("LOCALAPPDATA", ""), "JianyingPro", "User Data", "Projects", "com.lveditor.draft")
    return os.path.expanduser("~/Movies/JianyingPro/User Data/Projects/com.lveditor.draft")
FOLDER = _jianying_folder()
assert not os.path.exists(os.path.join(FOLDER, NAME)), "草稿已经存在，不覆盖"
ROOT = "/换成你的项目文件夹/素材/剪映用-第1集/"
J = ROOT + "6-透明字层-v7（前半白延长2秒）/"
X = ROOT + "4-做好的小段/"
OUT = ROOT + "7-分轨草稿-v8/"
os.makedirs(OUT, exist_ok=True)

us = lambda f: int(round(f * 1_000_000 / 24))
fr = lambda u: int(round(u / 1_000_000 * 24))
nid = lambda: str(uuid.uuid4()).upper()
load = lambda n: json.load(open(os.path.join(HERE, n), encoding="utf-8"))["materials"]["drafts"][0]["draft"]
F, M, B = load("front.json"), load("mid3.json"), load("back.json")

INS, BLK = 48, 48            # 白底延长 2 秒；接点黑幕 2 秒
FLEN = 2007 + INS            # 前半长度
OFF = FLEN + BLK             # 后半（三二一）在整集里的起点
G_COUNT, G_TALK = 0.71, 0.60  # 三二一倒数那段、进门后对白那段的音量倍数

extra = {}                   # 新增的素材，照类别放


def midx(x):
    out = {}
    for k, v in x["materials"].items():
        if isinstance(v, list):
            for it in v:
                if isinstance(it, dict) and "id" in it:
                    out[it["id"]] = (k, it)
    return out


IF, IM, IB = midx(F), midx(M), midx(B)
st = lambda s: fr(s["target_timerange"]["start"])


def shift(s, frames):
    s["target_timerange"]["start"] += us(frames)


def setvol(s, g):
    s["volume"] = round(s["volume"] * g, 4)
    if s.get("last_nonzero_volume"):
        s["last_nonzero_volume"] = round(s["last_nonzero_volume"] * g, 4)


def clone(seg, idx):
    """复制一段和它用到的所有素材，全部换新 id。回传 (新段, {类别: 新素材})"""
    s = copy.deepcopy(seg)
    s["id"] = nid()
    k, mat = idx[s["material_id"]]
    mat = copy.deepcopy(mat); mat["id"] = nid(); s["material_id"] = mat["id"]
    extra.setdefault(k, []).append(mat)
    refs = []
    for r in s["extra_material_refs"]:
        kk, mm = idx[r]
        mm = copy.deepcopy(mm); mm["id"] = nid(); refs.append(mm["id"])
        extra.setdefault(kk, []).append(mm)
    s["extra_material_refs"] = refs
    return s, mat


def ref_of(s, kind):
    for r in s["extra_material_refs"]:
        for lst in (extra.get(kind, []),):
            for m in lst:
                if m["id"] == r:
                    return m
    return None


# ---------- 前半 ----------
fv = copy.deepcopy(F["tracks"][0]["segments"])
for s in fv:
    if st(s) == 562:                      # 白底那一张：延长 2 秒放定位和声明
        s["target_timerange"]["duration"] += us(INS)
        s["source_timerange"]["duration"] += us(INS)
    elif st(s) >= 593:
        shift(s, INS)
last = fv[-1]                             # 笔按一下那一格：加渐隐
tmpl_out = [a for a in B["materials"]["material_animations"] if a["animations"] and a["animations"][0]["name"] == "渐隐"][0]["animations"][0]
for r in last["extra_material_refs"]:
    if r in IF and IF[r][0] == "material_animations":
        a = copy.deepcopy(tmpl_out); a["duration"] = 500000
        a["start"] = last["target_timerange"]["duration"] - 500000
        IF[r][1]["animations"] = [a]
fa = []
for t in F["tracks"][1:]:
    for s in copy.deepcopy(t["segments"]):
        if st(s) >= 570:
            shift(s, INS)
        fa.append((s, IF))

# ---------- 接点：黑幕 + 时钟嘀嗒 ----------
png = [s for s in B["tracks"][0]["segments"] if st(s) == 2315][0]
blk, _ = clone(png, IB)
blk["target_timerange"] = {"start": us(FLEN), "duration": us(BLK)}
blk["source_timerange"] = {"start": 0, "duration": us(BLK)}
tick_src = [s for t in B["tracks"][1:] for s in t["segments"] if st(s) == 2604][0]
tick, _ = clone(tick_src, IB)
TICK = BLK + 30                           # 嘀嗒盖过黑幕，再带进渐显
tick["target_timerange"] = {"start": us(FLEN), "duration": us(TICK)}
tick["source_timerange"] = {"start": 0, "duration": us(TICK)}
for m in extra["audio_fades"]:
    if m["id"] in tick["extra_material_refs"]:
        m["fade_in_duration"] = 0; m["fade_out_duration"] = 800000

# ---------- 三二一到那一句（把 v10 开头那条导出片拆回原来的小段） ----------
mv = []
for s in copy.deepcopy(M["tracks"][0]["segments"]):
    if st(s) >= 1401:
        continue
    if st(s) == 1192:                     # 最后一段只用到 1410
        s["target_timerange"]["duration"] = us(1410 - 1192)
        s["source_timerange"]["duration"] = us(1410 - 1192)
    setvol(s, G_COUNT if st(s) < 282 else G_TALK)
    shift(s, OFF); mv.append(s)
fade_in = copy.deepcopy(B["materials"]["material_animations"][0]); fade_in["id"] = nid()
assert fade_in["animations"][0]["name"] == "渐显"
extra.setdefault("material_animations", []).append(fade_in)
mv[0]["extra_material_refs"].append(fade_in["id"])
ma = []
for t in M["tracks"][1:]:
    for s in copy.deepcopy(t["segments"]):
        setvol(s, G_COUNT if st(s) < 282 else G_TALK)
        shift(s, OFF); ma.append((s, IM))
# 第 53 段的话尾压到下一个镜头（v10 里是那条导出片多留的 13 格声音）
tail_src = B["tracks"][1]["segments"][0]
tail, tmat = clone(tail_src, IB)
p53 = [m for m in M["materials"]["videos"] if os.path.basename(m["path"]).startswith("06-第53段")][0]
tmat.update(name="06-第53段", path=p53["path"], duration=p53["duration"])
tail["source_timerange"] = {"start": us(292 + 218), "duration": us(13)}
tail["target_timerange"] = {"start": us(OFF + 1410), "duration": us(13)}
tail["volume"] = round(3.16 * G_TALK, 4); tail["last_nonzero_volume"] = tail["volume"]

# ---------- v10 后半 ----------
bv = []
for s in copy.deepcopy(B["tracks"][0]["segments"]):
    if st(s) < 1410:
        continue
    shift(s, OFF); bv.append(s)
ba = []
for ti, t in enumerate(B["tracks"][1:]):
    for si, s in enumerate(copy.deepcopy(t["segments"])):
        if ti == 0 and si == 0:
            continue
        shift(s, OFF); ba.append((s, IB))

video = fv + [blk] + mv + bv
pos = 0
for s in video:                           # 主轨要一段接一段，中间不能有空
    assert st(s) == pos, (st(s), pos)
    pos += fr(s["target_timerange"]["duration"])
TOTAL = pos

# ---------- 声音分轨 ----------
IX = {}
for k, lst in extra.items():
    for m in lst:
        IX[m["id"]] = (k, m)


def cat(s, idx):
    m = (IX.get(s["material_id"]) or idx[s["material_id"]])[1]
    t, n = m.get("type", ""), m.get("name", "")
    if "只有声音" in n or t == "video_original_sound":
        return "对白补声"
    if t == "sound":
        return "音效"
    if t == "music" or any(k in n for k in ("片头曲", "主题曲", "BGM")):
        return "配乐"
    return "旁白"


lanes = {}
allaud = fa + [(tick, IB)] + ma + [(tail, IB)] + ba
for s, idx in sorted(allaud, key=lambda p: p[0]["target_timerange"]["start"]):
    c = cat(s, idx)
    L = lanes.setdefault(c, [])
    a = s["target_timerange"]["start"]; b = a + s["target_timerange"]["duration"]
    for lane in L:
        if lane[-1]["target_timerange"]["start"] + lane[-1]["target_timerange"]["duration"] <= a:
            lane.append(s); break
    else:
        L.append([s])
tmpl_a = F["tracks"][1]
audio_tracks = []
for c in ("对白补声", "旁白", "音效", "配乐"):
    for i, lane in enumerate(lanes.get(c, [])):
        t = {k: v for k, v in tmpl_a.items() if k != "segments"}
        t.update(id=nid(), name=c + (str(i + 1) if len(lanes[c]) > 1 else ""), is_default_name=False, segments=lane)
        audio_tracks.append(t)
main = {k: v for k, v in F["tracks"][0].items() if k != "segments"}
main.update(id=nid(), name="画面", is_default_name=False, segments=video)

# ---------- 字幕：把旧时间换到新时间线 ----------
def rd(p):
    out = []
    for b in open(p, encoding="utf-8").read().strip().split("\n\n"):
        l = b.split("\n")
        m = re.findall(r"(\d+):(\d+):(\d+),(\d+)", l[1])
        t = [round((int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / 1000) * 24) for h, mi, s, ms in m]
        out.append([t[0], t[1], "\n".join(l[2:])])
    return out


FIX = {55: (2150, 2214), 57: (3178, 3236), 61: (3426, 3474)}   # 旁白那几句，照旁白声音的位置


def remap(i, a, b):
    if a < 2048:
        return a, b
    a -= 2048; b -= 2048
    if i in FIX:
        a, b = FIX[i]
    else:
        o = 0 if a < 1543 else -3 if a < 2300 else -5 if a < 2935 else 55
        a += o; b += o
    return OFF + a, OFF + b


def tc(f):
    ms = round(f * 1000 / 24); h, r = divmod(ms, 3600000); mi, r = divmod(r, 60000); s, ms = divmod(r, 1000)
    return "%02d:%02d:%02d,%03d" % (h, mi, s, ms)


for nm in ("字幕-中文.srt", "字幕-马来文.srt"):
    rows = rd(J + nm); prev = 0; txt = []
    for i, (a, b, t) in enumerate(rows, 1):
        a, b = remap(i, a, b); a = max(a, prev); prev = b
        txt.append("%d\n%s --> %s\n%s\n" % (i, tc(a), tc(b), t))
    open(OUT + nm, "w", encoding="utf-8").write("\n".join(txt))

# ---------- 我的图层：外观镜头、字卡、字幕 ----------
def seg(path, t0, n, s0):
    return d.VideoSegment(path, Timerange(us(t0), us(t0 + n) - us(t0)), source_timerange=Timerange(us(s0), us(t0 + n) - us(t0)), volume=0.0)


s = d.DraftFolder(FOLDER).create_draft(NAME, 1920, 1080, fps=24)
for n in ("外观镜头", "大字卡"):
    s.append_track(d.TrackSpec(d.TrackType.video, n))
for n in ("字幕-中文", "字幕-马来文"):
    s.append_track(d.TrackSpec(d.TrackType.text, n))
s.add_segment(seg(X + "外观镜头-第94段-剪好2.3秒.mp4", OFF + 1032, 56, 0), "外观镜头")
for a, b in [(564, 638), (917, 988), (1126, 1187), (1218, 1286), (1302, 1404), (1409, 1495), (1506, 1579), (1680, 1793)]:
    s.add_segment(seg(J + "前半-大字卡和声明卡.mov", a, b - a, a), "大字卡")
for a, b, o in [(199, 270, 0), (983, 1088, 0), (1091, 1165, 0), (1505, 1552, 0), (2887, 2935, -5)]:
    s.add_segment(seg(J + "后半-大字卡.mov", OFF + a + o, b - a, a), "大字卡")
s.import_srt(OUT + "字幕-中文.srt", "字幕-中文", text_style=d.TextStyle(size=6.0, bold=True, align=1, auto_wrapping=True, max_line_width=0.96), clip_settings=d.ClipSettings(transform_y=-0.76))
s.import_srt(OUT + "字幕-马来文.srt", "字幕-马来文", text_style=d.TextStyle(size=3.7, align=1, auto_wrapping=True, max_line_width=0.96), clip_settings=d.ClipSettings(transform_y=-0.875))
s.save()
DD = os.path.join(FOLDER, NAME)
C = json.load(open(os.path.join(DD, "draft_content.json"), encoding="utf-8"))

mine_v = [t for t in C["tracks"] if t["type"] == "video"]
mine_t = [t for t in C["tracks"] if t["type"] == "text"]
C["tracks"] = [main] + mine_v + audio_tracks + mine_t
for i, t in enumerate(C["tracks"]):
    if t["type"] in ("video", "text"):
        for sg in t["segments"]:
            sg["render_index"] = i if t is not main else 0
            sg["track_render_index"] = 0
seen = set()
for src in (F["materials"], M["materials"], B["materials"], extra):
    for k, v in src.items():
        if not isinstance(v, list):
            continue
        for it in v:
            if isinstance(it, dict) and it.get("id") in seen:
                continue
            if isinstance(it, dict) and "id" in it:
                seen.add(it["id"])
            C["materials"].setdefault(k, []).append(it)
end = max(sg["target_timerange"]["start"] + sg["target_timerange"]["duration"] for t in C["tracks"] for sg in t["segments"])
C["duration"] = max(us(TOTAL), end)
for fn in ("draft_content.json", "draft_info.json"):
    json.dump(C, open(os.path.join(DD, fn), "w", encoding="utf-8"), ensure_ascii=False)
mp = os.path.join(DD, "draft_meta_info.json")
if os.path.exists(mp):
    mi = json.load(open(mp, encoding="utf-8")); mi["tm_duration"] = C["duration"]; json.dump(mi, open(mp, "w", encoding="utf-8"), ensure_ascii=False)
print("写好了", NAME, "总长", TOTAL, "格 =", round(TOTAL / 24, 2), "秒；后半起点", OFF)
print([(t["type"], t["name"], len(t["segments"])) for t in C["tracks"]])
