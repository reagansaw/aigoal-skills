#!/usr/bin/env python3
"""agent 丢来一个文件夹，先清点：有什么、哪些能直接用、缺什么、缺的要重拍还是可以生成。
  python3 intake.py scan 素材文件夹 --out 清点          每张照片、每段影片编号，排成清点图，写 清点.json
  python3 intake.py gaps 清点/清点.json                 看图填好「是什么」以后，列出还缺哪一段、怎样补
  python3 intake.py wipe 图.jpg 出.jpg x,y,宽,高 …      把 brochure 图上印的字擦掉（位置写 0–1，可以几组）
需要 ffmpeg、opencv-python、numpy。HEIC 在 Mac 会自己转；Windows 先转成 JPG。"""
import argparse
import json
import pathlib
import shutil
import subprocess
import sys

import cv2 as cv
import numpy as np

PIC, VID, DOC, SND = {".jpg", ".jpeg", ".png", ".webp", ".heic"}, {".mp4", ".mov", ".m4v"}, {".pdf", ".docx", ".xlsx", ".pptx", ".txt", ".md"}, {".mp3", ".m4a", ".wav"}
# 是什么 → 片子哪一段要用；没有的时候怎么补
NEED = [
    ("host", "讲解的人", "一定要拍", "本人正面走着讲 15–20 秒，手机直拍、镜头比头高一点、旁边留一大块空地或白墙放字。不出镜就全片用旁白。"),
    ("facade", "楼的外观", "可以生成", "跟发展商拿效果图原档（长边 3000 以上）。有一张就能做：起楼过程、日夜变化、钻进屋里。"),
    ("location", "位置", "可以做", "brochure 的鸟瞰图或地图一张就够，路线、图钉、地名用 film.py 画上去。最好再补 2–3 段真的周边街景。"),
    ("living", "客厅 / 餐厅", "照片就可以", "示范单位横拍一张，studio_property.py 变成会动的。"),
    ("master", "主卧", "照片就可以", "同上，拍到门边或窗帘边，可以做「遮挡平移」。"),
    ("room", "其他房间", "照片就可以", "同上。"),
    ("kitchen", "厨房 / 浴室", "照片就可以", "没有就不讲，不要拿别的盘的来顶。"),
    ("amenity", "设施（泳池、健身房、会所）", "照片就可以", "效果图也可以，标「效果示意」。"),
    ("gallery", "展厅 / 沙盘", "可以不要", "沙盘拍一张最好用：可以从沙盘接进单位。"),
]


def frame(p):
    if p.suffix.lower() == ".heic":
        if not shutil.which("sips"):
            return None, {}
        q = OUT / (p.stem + "-转.jpg")
        subprocess.run(["sips", "-s", "format", "jpeg", str(p), "--out", str(q)], capture_output=True)
        p = q
    if p.suffix.lower() in PIC:
        return cv.imdecode(np.fromfile(str(p), np.uint8), 1), {}
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,r_frame_rate:format=duration", "-of", "json", str(p)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    d = json.loads(r.stdout or "{}")
    v = next((s for s in d.get("streams", []) if s["codec_type"] == "video"), None)
    if not v:
        return None, {}
    a, b = map(int, v["r_frame_rate"].split("/"))
    sec = float(d["format"].get("duration") or 0)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{sec * .35:.2f}", "-i", str(p), "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True).stdout
    im = cv.imdecode(np.frombuffer(raw, np.uint8), 1) if raw else None
    return im, {"秒": round(sec, 1), "每秒几格": round(a / max(b, 1), 2), "有声音": any(s["codec_type"] == "audio" for s in d["streams"])}


def scan(folder, out):
    global OUT
    OUT = out
    out.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in folder.rglob("*") if p.is_file() and not p.name.startswith(".") and out not in p.parents)
    got, bad, other = [], [], []
    for p in files:
        e, name = p.suffix.lower(), str(p.relative_to(folder))
        if e not in PIC | VID:
            if e in DOC | SND:
                other.append(name)
            continue
        im, more = frame(p)
        if im is None:
            bad.append({"档名": name, "是什么": "no", "备注": "打不开，转成 JPG / MP4 再来"})
            continue
        h, w = im.shape[:2]
        g = cv.resize(cv.cvtColor(im, cv.COLOR_BGR2GRAY), (480, round(480 * h / w)), interpolation=cv.INTER_AREA)
        q = cv.resize(g, (9, 8), interpolation=cv.INTER_AREA).astype(int)
        t = np.full((250, 250, 3), 24, np.uint8)
        k = min(250 / w, 250 / h)
        x = cv.resize(im, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv.INTER_AREA)
        y0, x0 = (250 - x.shape[0]) // 2, (250 - x.shape[1]) // 2
        t[y0:y0 + x.shape[0], x0:x0 + x.shape[1]] = x
        got.append(dict(name=name, vid=e in VID, w=w, h=h, cw=min(w, h * 9 / 16), more=more, sharp=float(cv.Laplacian(g, cv.CV_64F).var()), code=(q[:, 1:] > q[:, :-1]).ravel(), tile=t))
    keep, same = [], []
    for a in sorted(got, key=lambda a: (-a["cw"], a["name"])):             # 同一张图只留最大的那份
        o = next((b for b in keep if b["vid"] == a["vid"] and (b["code"] != a["code"]).sum() <= 4 and abs(b["w"] / b["h"] - a["w"] / a["h"]) < .03 and (not a["vid"] or b["more"]["秒"] == a["more"]["秒"])), None)
        same.append(f"{a['name']} = {o['name']}") if o else keep.append(a)
    rows, tiles = [], []
    for k, a in enumerate(sorted(keep, key=lambda a: a["name"]), 1):
        note = [f"裁成竖的只剩 {a['cw']:.0f} 像素宽，全屏会糊，只能放小窗或当参考"] * (a["cw"] < 700) + ["有点糊"] * (a["sharp"] < 60)
        rows.append({"编号": k, "档名": a["name"], "种类": "影片" if a["vid"] else "照片", "宽高": [a["w"], a["h"]], **a["more"], "是什么": "", "备注": "；".join(note)})
        cv.rectangle(a["tile"], (0, 0), (118 if a["vid"] else 44, 26), (0, 0, 0), -1)
        cv.putText(a["tile"], f"{k}" + (f" {a['more']['秒']:.0f}s" if a["vid"] else ""), (5, 20), 0, .65, (80, 200, 255) if a["vid"] else (0, 255, 255), 2, cv.LINE_AA)
        tiles.append(a["tile"])
    rows += bad
    for n in range(0, len(tiles), 40):
        T = tiles[n:n + 40]
        T += [np.zeros_like(T[0])] * (-len(T) % 8)
        f = out / f"清点-{n // 40 + 1}.jpg"
        cv.imencode(".jpg", np.vstack([np.hstack(T[i:i + 8]) for i in range(0, len(T), 8)]), [1, 86])[1].tofile(str(f))
        print("看这张：", f)
    f = out / "清点.json"
    f.write_text(json.dumps({"文件夹": str(folder), "是什么可以填": {k: n for k, n, *_ in NEED} | {"no": "不用"}, "素材": rows, "其他档案": other, "重复的小图": same}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(rows)} 件：照片 {sum(r.get('种类') == '照片' for r in rows)}、影片 {sum(r.get('种类') == '影片' for r in rows)}；资料档 {len(other)} 份{('：' + '、'.join(other[:8])) if other else ''}")
    if same:
        print(f"跳过 {len(same)} 张重复的（同一张图有大有小，只留最大的）")
    for r in rows:
        if r["备注"]:
            print("△", r.get("编号", "—"), r["档名"], r["备注"])
    print(f"看着清点图，在 {f} 每一件的「是什么」填上代号，再跑 gaps。")


def gaps(f):
    d = json.loads(f.read_text(encoding="utf-8"))
    have = {}
    for r in d["素材"]:
        for k in str(r.get("是什么", "")).replace("，", ",").split(","):
            have.setdefault(k.strip(), []).append(r)
    blank = len(have.get("", []))
    if blank:
        print(f"△ 还有 {blank} 件没填「是什么」")
    for k, name, how, tip in NEED:
        L = have.get(k, [])
        if L:
            ok = [r for r in L if "会糊" not in r["备注"] and "打不开" not in r["备注"]]
            print(f"✓ {name}：{len(L)} 件（{'、'.join(str(r.get('编号')) for r in L[:8])}）" + ("" if ok else "，可是都太小，要跟 agent 拿原图"))
        else:
            print(f"✗ {name}：没有。{how}。{tip}")
    print("\n资料：" + ("、".join(d["其他档案"]) if d["其他档案"] else "没有。要有发展商 brochure，才写得出项目名、地契、几层、几房、设施、距离；没有的数字一律不写。"))


def wipe(src, dst, boxes):
    a = cv.imdecode(np.fromfile(str(src), np.uint8), 1)
    h, w = a.shape[:2]
    b = a.copy()
    k = max(7, round(w / 150)) | 1
    for q in boxes:
        x, y, bw, bh = (float(v) for v in q.split(","))
        X0, Y0, X1, Y1 = round(x * w), round(y * h), round((x + bw) * w), round((y + bh) * h)
        r = a[Y0:Y1, X0:X1]
        t = cv.morphologyEx(r.min(2), cv.MORPH_TOPHAT, np.ones((k, k), np.uint8))
        M = np.zeros((h, w), np.uint8)
        M[Y0:Y1, X0:X1] = cv.dilate(((t > 38) & (r.min(2) > 120)).astype(np.uint8), np.ones((5, 5), np.uint8))
        s = np.s_[max(0, Y0 - 12):Y1 + 12, max(0, X0 - 12):X1 + 12]
        b[s] = cv.inpaint(b[s], M[s], 5, cv.INPAINT_TELEA)
        # 补过的地方太滑，看得出一块一块：从上面或下面最像的那一条借纹理（只借细节，不借颜色）
        near = [(np.abs(a[y:y + Y1 - Y0, X0:X1].mean((0, 1)) - b[Y0:Y1, X0:X1].mean((0, 1))).sum(), y) for y in (Y1 + 4, Y0 - (Y1 - Y0) - 4) if y >= 0 and y + Y1 - Y0 <= h]
        if near:
            y = min(near)[1]
            g = a[y:y + Y1 - Y0, X0:X1].astype(np.float32)
            m = cv.GaussianBlur((M[Y0:Y1, X0:X1] * 255).astype(np.uint8), (0, 0), 1.2)[..., None] / 255.
            b[Y0:Y1, X0:X1] = np.clip(b[Y0:Y1, X0:X1] + np.clip(g - cv.GaussianBlur(g, (0, 0), 5), -26, 26) * m * .9, 0, 255)
    cv.imencode(dst.suffix, b, [1, 96] if dst.suffix.lower() in (".jpg", ".jpeg") else [])[1].tofile(str(dst))
    print("→", dst, "（只擦白色的字；彩色的字或底很花的，改用 Nano Banana 3 改图）")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = ap.add_subparsers(dest="do", required=True)
    q = s.add_parser("scan")
    q.add_argument("folder", type=pathlib.Path)
    q.add_argument("--out", type=pathlib.Path, default=pathlib.Path("清点"))
    q = s.add_parser("gaps")
    q.add_argument("file", type=pathlib.Path)
    q = s.add_parser("wipe")
    q.add_argument("src", type=pathlib.Path)
    q.add_argument("dst", type=pathlib.Path)
    q.add_argument("boxes", nargs="+")
    a = ap.parse_args()
    at = {"scan": "folder", "gaps": "file", "wipe": "src"}[a.do]
    if not getattr(a, at).exists():
        ap.error(f"找不到：{getattr(a, at)}")
    if a.do == "scan":
        scan(a.folder.resolve(), a.out.resolve())
    elif a.do == "gaps":
        gaps(a.file)
    else:
        wipe(a.src, a.dst, a.boxes)


if __name__ == "__main__":
    main()
