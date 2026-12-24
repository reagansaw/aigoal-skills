#!/usr/bin/env python3
"""用 studio.aigoal.ai 把 agent 的照片变成房产片素材：照片 → 有运镜的影片；效果图 → 整段施工过程；外墙 → 钻进屋里。
  python3 studio_property.py crop  素材单.json              裁好每段的头一格和最后一格，排成一张图给你看（不用点数）
  python3 studio_property.py build 素材单.json              上传、搭画布、试跑一次（不扣点），列出每格几点
  python3 studio_property.py run   素材单.json 图1 图2 --go  真的跑（扣点）。不写 --go 只试跑
  python3 studio_property.py get   素材单.json              等它跑完，下载到 出片/
  python3 studio_property.py music 素材单.json 酷 高级 --go  用 AI Music（Suno）出配乐，一款两个版本。不写名字就列出有哪几款，不写 --go 只报点数
素材单怎么写、每种运镜的提示词：references/studio-broll.md。
钥匙放环境变量 AIGOAL_STUDIO_KEY 或 AIGOAL_API_KEY，脚本不会印出来，也不会写进档案。需要 curl、opencv-python、numpy。"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import uuid

import cv2 as cv
import numpy as np

URL = "https://lqcgpujpfdnrxtpuvyfq.supabase.co/functions/v1/aigoal-api"
W, H = 1080, 1920
POINTS = {"image": .13, "video": lambda s: 3 if s <= 5 else 5 if s <= 10 else 8 if s <= 15 else 15}     # 2026-12 的价钱，以 get_schema 为准

# ---------- 提示词 ----------
SAME = "Same photograph, same camera position, same lens, same horizon, same roads, same neighbouring buildings, same trees and water, same light. Only the building plot changes. "
STAGE = {
    "finish": "Extend this vertical picture. The flat grey bands at the very top and the very bottom are empty areas: paint them in. Top band: continue the same sky and clouds. Bottom band: continue the same ground, trees and road towards the viewer. "
              "Keep everything that is already in the picture exactly as it is: {building}, the surroundings, the light and the perspective. Photographic aerial view, natural colour, no borders, no added buildings, no text overlay.",
    "land": SAME + "{Building} is completely gone. In its place is an empty cleared plot of bare reddish-brown earth with the same outline: tyre tracks, a few puddles, small heaps of soil, two excavators, a thin construction hoarding along the road. Nothing taller than an excavator stands on the plot. Realistic aerial photo.",
    "found": SAME + "{Building} is gone. On the same footprint a construction site has just started: excavated reddish-brown soil, rows of concrete pile caps, steel reinforcement bars, the first concrete floor being cast, three tower cranes, site cabins, trucks. Nothing is standing yet. Realistic aerial photo.",
    "mid": SAME + "{Building} is at an early stage, on exactly the same footprint: the lower floors stand in raw grey concrete and it is still short. The flat unfinished top stops exactly at the height of the far horizon line, not higher. Above the horizon there is only sky and three tower cranes. Bare concrete slabs and columns with open floors, green safety netting on the top two floors. Realistic aerial construction photo.",
    "half": SAME + "{Building} is half built, on exactly the same footprint: raw grey concrete, only about half of the final height, bare slabs and columns with open floors, green safety netting on the top floors, and tower cranes rising above. Where the upper half will be you see what is really behind it: the city and the sky. Realistic aerial construction photo.",
    "top": SAME + "{Building} has reached its full final height and is topped out, on exactly the same footprint and with exactly the same silhouette as the finished building, but the skin is not finished: raw grey concrete frame, open window holes, green safety netting on the upper third, two tower cranes on the roof, hoists on the sides. The lower third already has the panels and windows. Realistic aerial construction photo.",
    "similar": "Picture 1 is a real photograph of the place. Picture 2 shows a building design. In picture 1, replace only {building} with the building design of picture 2: the same outline, the same materials, the same light lines. It stands on exactly the same footprint and has the same total height, and it is seen from the camera position of picture 1, with the same perspective and the same light. "
               "Everything else in picture 1 stays exactly as it is: the sky, the roads, the light trails, every neighbouring building. The new building carries no logo, no letters and no sign. One single photograph, sharp, natural colour, no text overlay.",
    "near": "Make a new photograph of the same place at the same moment in the same light, taken by a drone that has flown much closer to {building}. The camera now hovers a little above its roof, close to its front corner, with an ultra-wide lens, looking slightly down. "
            "The roof and the upper floors are large and sharp and fill the middle of the picture; the tower falls away below in steep perspective down to its foot. Far below and behind it lies the same city with the same neighbouring buildings, up to the same horizon, under the same sky. "
            "{Building} keeps exactly the same shape, the same materials and the same stage of construction as in the picture. Realistic drone photo, no text, no logo, no people close to the camera.",
    "door": "Make a new photograph of the same room at the same moment, taken from further back with an ultra-wide lens. The camera now stands low, just outside the room, right behind an open doorway: the dark door frame is very close to the lens and fills the left and the right edge of the picture, out of focus. "
            "Through the doorway you see exactly the same room: the same furniture in the same places, the same materials, the same window and view, the same light. Nothing is added to the room and nothing is taken away. Realistic interior photo, natural colour, no text, no people.",
    "day": SAME.replace("same light. Only the building plot changes. ", "") + "Every building stays finished and identical. Only the time of day changes to a clear late afternoon: soft blue sky with light clouds, warm low sun from one side, long shadows, no lamps, no light trails, normal traffic on the roads. Realistic aerial photo.",
    "nobody": "Remove the person from this photograph completely, together with the person's shadow and reflection. Where the person stood you see exactly what is behind: the same floor, walls, furniture, water and light, with every line and pattern continuing. "
              "Everything else stays exactly as it is: the same camera position, the same lens, the same framing, the same objects in the same places, the same colours and the same light. Nobody is in the picture. No new objects, no text.",
    "bare": "The same photograph of the same room: same camera position, same lens, same framing, same light. Take away everything that is not built in: sofas, tables, chairs, beds, rugs, curtains, cushions, television, pictures, plants, standing lamps, hanging lamps and every small object. "
            "What stays, exactly where it is now and in the same material: walls, wall panels, floor, ceiling, light strips in the ceiling and the walls, windows, doors, built-in cabinets, staircase and railings. The floor and the walls where the furniture stood are clean and continue naturally. Realistic photo of an empty, newly handed over home. No people, no text.",
    "parts": "Turn this photograph into a flat colour map of its furniture. Same camera, same framing, every outline exactly where it is in the photograph. Paint each of these things as one solid flat colour with hard edges, no shading, no texture, no gradient: {what}. "
             "Everything else, the floor, the walls, the ceiling, the windows, the doors and all built-in cabinets, is pure solid black #000000. Where one thing stands in front of another, the front one keeps its whole shape. No text, no legend, no outlines.",
    "furnished": "The same photograph of the same empty room: same camera position, same lens, same framing, same light. The walls, the floor, the ceiling, the windows and the doors stay exactly as they are. Add furniture that fits the real size of the room: {what}. "
                 "Every piece stands firmly on the floor with a soft natural shadow, nothing blocks a door or a window. Realistic interior photo of a finished show home, no people, no text.",
    "night": SAME.replace("same light. Only the building plot changes. ", "") + "The building stays finished and identical. Only the time of day changes to blue hour just after sunset: deep blue sky, warm lights in many windows, pool and landscape lights on, soft car light trails on the road. Realistic aerial photo.",
}
LOW = {      # 排屋、半独立、店屋：素材单写 "low_rise": true
    "found": SAME + "{Building} is gone. On the same footprint a construction site has just started: foundation trenches in reddish-brown soil, concrete footings, steel bars, the ground slab being cast, one mobile crane, a cement truck, site cabins. Nothing is standing yet. Realistic construction photo.",
    "mid": SAME + "{Building} is at an early stage, on exactly the same footprint: only the ground floor stands, raw grey concrete columns, beams and the first-floor slab with scaffolding around it. No roof, no upper walls, no windows, no paint, no signs, no shops open, no parked cars, no planting. Nothing is taller than the first-floor slab except the scaffolding and one mobile crane. The sky fills the space where the upper floor and the roof will be. Realistic construction photo.",
    "half": SAME + "{Building} is half built, on exactly the same footprint: all floors stand in raw concrete columns and red brick, but there is no roof yet. Scaffolding on every side, no windows, no paint, no signs. Realistic construction photo.",
    "top": SAME + "{Building} has its roof on and exactly the same silhouette as the finished building, but the skin is not finished: grey cement render and red brick, open window holes without glass, scaffolding on the front, no paint, no signs, no lamps, bare earth where the planting will be. Realistic construction photo.",
}
STILL = " Nothing in the place itself moves or changes: same furniture, same objects, same light as in the first and the last frame. No people, no new objects, no text, no cut, no fade. Real camera footage, true-to-life colour, sharp detail."
LOCK = " The camera is locked on a tripod and does not move at all. The roads, the water, the neighbouring houses, the trees and the horizon stay exactly in place. Time-lapse of real construction: clouds race across the sky, shadows sweep, cars stream along the road. Realistic aerial footage, no text, no cut, no fade."
LOCK_STREET = " The camera is locked on a tripod at eye level, standing exactly where the first frame was taken, and does not move at all: same height, same angle, same horizon line from the first frame to the last. The road, the kerb, the neighbouring houses, the trees and the horizon stay exactly in place. Time-lapse of real construction: clouds race across the sky, shadows sweep, workers and trucks come and go on the site. Realistic street-level footage, no text, no cut, no fade."
MOVE = {     # 抖音那八招里看得到的七招，加「起楼」「钻进去」。a、b = 头一格 / 最后一格从照片哪里裁：[中心 x, 中心 y, 放大]
    "push": dict(zh="前推", a=[.5, .5, 1.], b=[.48, .58, 1.5], t="One continuous slow dolly-in. The camera moves forward in small steady steps at chest height with the lens tilted slightly up, gliding towards {what}, and arrives at the last frame. True parallax: near things grow faster than the things behind." + STILL),
    "pull": dict(zh="后拉", a=[.55, .42, 1.75], b=[.5, .5, 1.], t="One continuous slow dolly-out. The camera starts close to {what} and moves straight backwards in small steady steps with the lens tilted slightly down, revealing the whole space, and arrives at the last frame. True parallax." + STILL),
    "pan": dict(zh="摇镜", a=[.17, .5, 1.06], b=[.74, .5, 1.06], t="The camera stands on one spot and turns to one side in one move, ending on {what}. The turn is quick in the first half and then settles gently on the last frame. Natural motion blur during the turn." + STILL),
    "cover": dict(zh="遮挡平移", a=[.09, .42, 1.75], b=[.45, .5, 1.], t="The camera starts very close behind {what}, which fills the picture, then it slides sideways past its edge and reveals the room, and arrives at the last frame. The near object moves faster than the room behind it." + STILL),
    "down": dict(zh="下降", a=[.5, .22, 1.3], b=[.5, .66, 1.3], t="One continuous move straight down. The camera starts high near {what} and sinks slowly, as if the operator bends the knees and squats, and arrives at the last frame." + STILL),
    "up": dict(zh="上升", a=[.5, .86, 1.75], b=[.5, .34, 1.35], t="One continuous crane move straight up. The camera starts low near {what} and rises smoothly to the view in the last frame." + STILL),
    "orbit": dict(zh="环绕", a=[.5, .5, 1.], b=[.5, .5, 1.], t="The camera walks a slow quarter circle around {what}, always looking at it, and arrives at the last frame. Smooth steady speed, true parallax between the near and far objects." + STILL),
    "dive": dict(zh="钻进屋里", a=[.5, .5, 1.], b=[.5, .5, 1.], sec=5, t="One continuous FPV drone shot, no cuts, no dissolve. It starts exactly on the first frame, high in the air beside the building. {through}, and flies into {what}, slowing down smoothly until it settles exactly on the last frame. "
                 "The room and everything in it keep the same shape, colour and position as in the last frame. Straight building lines stay straight. Natural daylight outside, warm light inside. No people, no text, no logos added."),
    "fly": dict(zh="飞过去", a=[.5, .5, 1.], b=[.5, .5, 1.], sec=5, t="One continuous FPV drone shot, no cuts, no dissolve, no morphing. It starts exactly on the first frame and accelerates at once: {what} "
                "The drone is fastest in the middle of the shot, with natural motion blur and near things rushing past the edges of the picture, then it slows down smoothly and settles exactly on the last frame. "
                "Real camera movement with true parallax: the camera really travels a long way through space. Both places keep exactly the shape, furniture, materials and light of the first and the last frame. Straight building lines stay straight. No people, no text, no logos, no new objects."),
    "rise": dict(zh="楼长、镜头跟着升", a=[.5, .5, 1.], b=[.5, .5, 1.], sec=5, t="One continuous FPV drone shot together with a very fast construction time-lapse, no cuts, no dissolve. It starts exactly on the first frame. {what} It slows down smoothly and settles exactly on the last frame. "
                 "Real camera movement with true parallax: the camera really travels a long way through space, clouds race across the sky, light and shadows sweep. The neighbouring buildings, the roads and the horizon stay real and stay in their place. Straight building lines stay straight. No text, no logos, no people close to the camera."),
    "alive": dict(zh="一张图活起来", one=True, a=[.5, .5, 1.], b=None, t="One continuous slow drone shot that starts exactly on the first frame. The camera glides forward very slowly and steadily towards {what}. Car lights stream along the roads, clouds drift, water ripples gently, a few windows switch on. Every building keeps its shape and its place, straight lines stay straight. No new objects, no people close to the camera, no text, no logos, no cut, no fade. Real footage, true-to-life colour, sharp detail."),
    "talk": dict(zh="主持人讲话", one=True, a=None, b=None, sec=8, t=""),
    "build": dict(zh="起楼", t="Fast construction time-lapse from the first frame to the last frame. {what}" + LOCK),
}
RISE = {"up": "The drone races forward and down towards the empty plot while piles, columns and the podium appear, then the tower shoots up out of the ground floor by floor and the drone climbs side by side with its growing top floor, until it hovers beside the topped-out roof.",
        "reveal": "The drone pulls back fast and swings around the tower while the green netting and the cranes disappear, glass and panels cover the tower from the bottom to the top, the sky turns from afternoon to deep blue and the lights come on window by window."}      # 素材单写 "what": "@up" 或 "@reveal"
THROUGH = {"balcony": "The drone accelerates fast toward one balcony, the facade rushes closer and fills the picture, it skims over the balcony railing, slips through the open sliding glass door past a pale curtain",
           "window": "The drone accelerates fast toward one tall lit window, the facade rushes closer and fills the picture, the big glass panel is already slid open, it slips through the opening past the edge of a pale curtain"}      # 素材单写 "through": "window"：单位没有阳台
GROW = {("land", "found"): "Excavators dig, trucks come and go, rows of piles and pile caps appear, the first concrete floor is cast.",
        ("land", "mid"): "Excavators dig, rows of piles and columns appear, the podium rises floor by floor, then the building begins to climb one floor after another while the cranes swing.",
        ("found", "mid"): "Columns appear, the podium rises floor by floor, then the building begins to climb one floor after another while the cranes swing.",
        ("mid", "top"): "The building climbs steadily, one floor after another, the green safety netting and the cranes move up together with the top floors.",
        ("land", "mid@low"): "Trucks bring materials, trenches are dug, the ground slab is cast, columns and beams of the ground floor rise, the first-floor slab closes.",
        ("found", "mid@low"): "Columns and beams of the ground floor rise, the first-floor slab closes, scaffolding goes up.",
        ("mid", "top@low"): "The upper floor rises in columns and red brick, the roof structure is lifted on and covered, cement render spreads over the walls.",
        ("top", "finish@low"): "The scaffolding comes down, paint, glass and doors appear from the bottom to the top, signs and lamps light up, planting and parking bays are finished.",
        ("top", "finish"): "The netting comes off, the cranes and hoists disappear, panels and windows cover the building from the bottom to the top, trees and the pool deck fill the podium roof, the lights come on."}


def talk_prompt(c):
    """主持人讲话那一段：谁、什么声音、每个镜头讲哪一句。say = [开始秒, 结束秒, 一句话, 这时候的动作（可以不写）]。"""
    n, t = len(c["who"]), [f"@image1 is the presenter: keep exactly the same face, hair, clothes and place{', and the same light' if len(c['who']) == 1 else ''}."]
    t += [f"@image{i} shows the same person in the same clothes, for {c.get('who_for', {}).get(str(i), 'shot ' + str(i))}." for i in range(2, n + 1)]
    if c.get("voice"):
        t.append("@audio1 is the presenter's voice: use the same voice, tone and accent.")
    side = c.get("look")                                                   # 坐着像被访问：写 "left" / "right"，眼睛看镜头旁边的人
    where = f"to a person who sits just outside the {side} edge of the picture, eyes on that person the whole time, never into the lens," if side else "straight to the camera"
    t.append(f"The presenter talks {where} in {c.get('lang', 'Mandarin Chinese with a relaxed Malaysian Chinese accent')}: {c.get('tone', 'quick, warm and confident, like telling a friend')}. Exact lip sync, natural blinks, small real hand gestures.")
    for k, q in enumerate(c["shots"], 1):
        a, b = q["say"][0][0] if k > 1 else 0, c["shots"][k]["say"][0][0] if k < len(c["shots"]) else c["sec"]
        t.append((f"Shot {k}, {a:g}-{b:g}s{', hard cut' if k > 1 else ''}: " if len(c["shots"]) > 1 else "One continuous shot, no cut. ") + q["cam"].rstrip(".") + ".")
        t += [f"{x:g}-{y:g}s {'(' + do[0] + ') ' if do else ''}says: “{line}”" for x, y, line, *do in q["say"]]
    return " ".join(t) + " Say only these words, in this order, and add nothing. Sound: only the close clear voice" + (", recorded on a studio microphone in a quiet room" if side else " and very light outdoor air") + ". No music, no text, no subtitles, no other people."


def seen_from(t, street):
    """图是站在路边看的，提示词就不可以有「aerial」：模型会照字把整个地盘重画成从天上看。"""
    if not street:
        return t
    for a, b in ((LOCK, LOCK_STREET), ("high in the air beside the building", "in the air in front of the house, low above the road"), ("Photographic aerial view", "Photograph taken at eye level"), ("Realistic aerial construction photo", "Realistic construction photo"), ("Realistic aerial photo", "Realistic photo")):
        t = t.replace(a, b)
    return t


# ---------- 连 studio ----------
def key():
    k = (os.getenv("AIGOAL_STUDIO_KEY") or os.getenv("AIGOAL_API_KEY") or "").strip()
    for f in (".zshrc", ".zprofile", ".bashrc", ".bash_profile"):           # 从桌面 app 开的时候读不到环境变量，自己去设定档找
        p = pathlib.Path.home() / f
        if not k and p.exists():
            m = re.search(r"AIGOAL_(?:STUDIO|API)_KEY=[\"']?(aig_sk_[\w-]+)", p.read_text(encoding="utf-8", errors="ignore"))
            k = m.group(1) if m else ""
    if not k:
        sys.exit("找不到 studio 钥匙。去 studio.aigoal.ai → Billing → API Keys 建一把，放进环境变量 AIGOAL_STUDIO_KEY。")
    return k


def api(action, **kw):
    real = action == "run_nodes" and not kw.get("dry_run")                  # 真的跑只送一次，不自动重试，免得跑两份
    with tempfile.TemporaryDirectory() as t:
        f = pathlib.Path(t) / "q.json"
        f.write_text(json.dumps({"action": action, **kw}, ensure_ascii=False), encoding="utf-8")
        conf = f'url = "{URL}"\nheader = "authorization: Bearer {key()}"\nheader = "content-type: application/json"\ndata-binary = "@{f.as_posix()}"\n'      # 钥匙走标准输入，不会出现在指令里
        r = subprocess.run(["curl", "-sS", "--retry", "0" if real else "5", "--retry-all-errors", "--connect-timeout", "20", "--max-time", "170", "-K", "-"], input=conf.encode(), capture_output=True)
    try:
        d = json.loads(r.stdout)
    except ValueError:
        sys.exit(f"studio 没有回应（{action}）：{r.stderr.decode('utf8', 'ignore')[:200] or r.stdout[:200]}")
    if d.get("error"):
        sys.exit(f"studio 回了错误（{action}）：{str(d['error'])[:400]}")
    return d


def upload(path, book):
    m = hashlib.md5(path.read_bytes()).hexdigest()
    if m not in book:
        top = path.read_bytes()[:12]                                        # 用英文档名传，中文档名有些地方会乱；副档名照里面真正的格式（下载回来的 .png 常常其实是 JPG）
        name = m[:12] + (".jpg" if top[:3] == b"\xff\xd8\xff" else ".png" if top[:4] == b"\x89PNG" else path.suffix.lower())
        a = api("create_upload", filename=name, size_bytes=path.stat().st_size)
        subprocess.run(["curl", "-sS", "--fail", "--retry", "4", "--retry-all-errors", "-o", os.devnull, "-X", "PUT", a["upload_url"], "-H", "Content-Type: " + a.get("headers", {}).get("Content-Type", "image/jpeg"), "--data-binary", f"@{path}"], check=True)
        book[m] = {k: v for k, v in api("finish_upload", path=a["path"], file_name=name)["node_config"].items() if k != "label"}
    return book[m]


# ---------- 裁图 ----------
def imread(p):
    im = cv.imdecode(np.fromfile(str(p), np.uint8), 1)
    if im is None:
        sys.exit(f"打不开这张图：{p}（HEIC 先转成 JPG）")
    return im


def frame_of(f, at):
    """影片第 at 秒那一格。at = "end" 就是最后一格。"""
    with tempfile.TemporaryDirectory() as t:
        q = pathlib.Path(t) / "f.png"
        cut = ["-sseof", "-0.4", "-i", str(f), "-update", "1"] if at == "end" else ["-ss", f"{float(at):.4f}", "-i", str(f), "-frames:v", "1"]
        subprocess.run(["ffmpeg", "-v", "error", "-y", *cut, str(q)], check=True)
        return imread(q)


def crop(im, cx=.5, cy=.5, z=1.):
    h, w = im.shape[:2]
    ch = min(h, w * 16 / 9) / z
    cw = ch * 9 / 16
    x, y = min(max(cx * w - cw / 2, 0), w - cw), min(max(cy * h - ch / 2, 0), h - ch)
    c = im[round(y):round(y + ch), round(x):round(x + cw)]
    return cv.resize(c, (W, H), interpolation=cv.INTER_AREA if ch > H else cv.INTER_CUBIC), cw


def pad(im, cx=.5, top=.23, bottom=.05):
    """横的效果图 → 竖的：上下留灰边给图片模型补天空和地面。"""
    h, w = im.shape[:2]
    ih = round(H * (1 - top - bottom))
    cw = min(w, h * W / ih)
    x = min(max(cx * w - cw / 2, 0), w - cw)
    out = np.full((H, W, 3), 128, np.uint8)
    out[round(H * top):round(H * top) + ih] = cv.resize(im[:, round(x):round(x + cw)], (W, ih), interpolation=cv.INTER_AREA)
    return out


class Job:
    def __init__(s, path):
        s.path = pathlib.Path(path).resolve()
        s.d = json.loads(s.path.read_text(encoding="utf-8"))
        s.base = s.path.parent
        s.work = s.base / s.d.get("work", "studio")
        for n in ("裁图", "出片"):
            (s.work / n).mkdir(parents=True, exist_ok=True)
        s.images, s.clips = s.d.get("images", []), s.d.get("clips", [])
        s.building = s.d.get("building", "the building")
        s.street = s.d.get("view", "street" if s.d.get("low_rise") else "aerial") == "street"
        ids = [x["id"] for x in s.images + s.clips]
        if len(ids) != len(set(ids)):
            sys.exit("素材单里有重复的 id")
        s.f = s.work / "画布.json"
        s.book = json.loads(s.f.read_text(encoding="utf-8")) if s.f.exists() else {"id": None, "uploads": {}}

    def keep(s):
        s.f.write_text(json.dumps(s.book, ensure_ascii=False, indent=1), encoding="utf-8")

    def ends(s, c):
        """一段影片的头一格和最后一格：@图的 id，或从照片裁。"""
        m = MOVE[c["move"]]
        for side in "ab" if not m.get("one") else "a" if m["a"] else "":
            v = c.get({"a": "first", "b": "last"}[side])
            if isinstance(v, str) and v.startswith("@"):
                yield side, v[1:], None
                continue
            if isinstance(v, dict) and v.get("clip"):                       # 从另一支影片拿一格：前后两支才接得看不见
                yield side, {"clip": v["clip"], "at": v.get("at", 0)}, v.get("box") or [.5, .5, 1.]
                continue
            photo = (v if isinstance(v, str) else (v or {}).get("photo")) or c.get("photo2" if side == "b" and "photo2" in c else "photo")
            if not photo:
                sys.exit(f"{c['id']}：没写{'头一格' if side == 'a' else '最后一格'}用哪张照片")
            yield side, photo, (v.get("box") if isinstance(v, dict) else None) or c.get(side) or m[side]


PAINT = {"red": "#ff0000", "green": "#00ff00", "blue": "#0000ff", "yellow": "#ffff00", "magenta": "#ff00ff", "cyan": "#00ffff", "orange": "#ff8000", "purple": "#8000ff", "white": "#ffffff", "grey": "#808080"}      # 分件图：一件家具一个颜色，照这个次序派


def painted(names):
    if len(names) > len(PAINT):
        raise SystemExit(f"分件图最多 {len(PAINT)} 件，现在写了 {len(names)} 件。小件的并进大件（杯子、书跟桌子一起）")
    return ", ".join(f"{n} = pure {c} {PAINT[c]}" for n, c in zip(names, PAINT))


WHERE = "a comfortable sofa with cushions, a low coffee table on a rug, a dining table with chairs, a pendant lamp above it, a television on a low cabinet, one picture on the wall and one tall plant"


def pic(J, i, r):
    """图片那一格要参考的图：一张档案，或影片的某一格 {"clip": 档案, "at": 秒}。"""
    if isinstance(r, dict):
        f = J.work / "裁图" / f"{i['id']}_源.jpg"
        im = frame_of(J.base / r["clip"], r.get("at", 0))
        cv.imencode(".jpg", im, [1, 96])[1].tofile(str(f))
        return f
    return J.work / "裁图" / f"{i['id']}_底.jpg" if i.get("stage") == "finish" else J.base / r


def do_crop(J):
    rows, warn = [], []
    for c in J.clips:
        if c["move"] not in MOVE:
            sys.exit(f"{c['id']}：没有「{c['move']}」这种运镜，可以用：" + "、".join(k + "（" + v["zh"] + "）" for k, v in MOVE.items()))
        got = []
        for side, src, box in J.ends(c):
            if box is None:
                got.append(np.full((400, 225, 3), 60, np.uint8))
                cv.putText(got[-1], "@" + str(src.encode("ascii", "replace").decode()), (8, 200), 0, .6, (255, 255, 255), 1, cv.LINE_AA)
                continue
            im, cw = crop(frame_of(J.base / src["clip"], src["at"]) if isinstance(src, dict) else imread(J.base / src), *box)
            if cw < 620:
                warn.append(f"{c['id']} {'头一格' if side == 'a' else '最后一格'}只剩 {cw:.0f} 像素宽，会糊：放大少一点，或跟 agent 拿原图")
            cv.imencode(".jpg", im, [1, 94])[1].tofile(str(J.work / "裁图" / f"{c['id']}_{side}.jpg"))
            got.append(cv.resize(im, (225, 400), interpolation=cv.INTER_AREA))
        t = np.hstack((got + [np.zeros((400, 225, 3), np.uint8)] * 2)[:2] + [np.zeros((400, 10, 3), np.uint8)])
        cv.putText(t, f"{len(rows) + 1} {c['move']}", (6, 22), 0, .7, (0, 0, 255), 2, cv.LINE_AA)
        rows.append(t)
    for i in J.images:
        if i.get("stage") == "finish":
            cv.imencode(".jpg", pad(imread(J.base / i["from"]), i.get("cx", .5), *i.get("pad", (.23, .05))), [1, 94])[1].tofile(str(J.work / "裁图" / f"{i['id']}_底.jpg"))
    if rows:
        rows += [np.zeros_like(rows[0])] * (-len(rows) % 4 if len(rows) > 4 else 0)
        f = J.work / "头尾对照.jpg"
        cv.imencode(".jpg", np.vstack([np.hstack(rows[k:k + 4]) for k in range(0, len(rows), 4)]), [1, 90])[1].tofile(str(f))
        print("看一眼头尾：", f)
        for n, c in enumerate(J.clips, 1):
            print(f"  {n} {c['id']}（{MOVE[c['move']]['zh']}）")
    for w in warn:
        print("△", w)


def do_build(J):
    do_crop(J)
    if J.book["id"]:
        busy(J)
    nodes, edges, cost = [], [], {}
    kinds = {i["id"]: i.get("stage") for i in J.images}
    fill = lambda t, what="": t.replace("{what}", what).replace("{building}", J.building).replace("{Building}", J.building[0].upper() + J.building[1:])

    def add(i, t, x, y, label, note, **cfg):
        nodes.append({"id": i, "type": t, "position": {"x": x, "y": y}, "data": {"label": label, "description": note, "config": {"label": label, **cfg}}})

    def link(a, b, h):
        kind = next(n["type"] for n in nodes if n["id"] == a)
        edges.append({"id": f"{a}-{b}-{h}", "type": "deletable", "source": a, "target": b, "sourceHandle": {"textInput": None, "fileUpload": "output"}.get(kind, "result"), "targetHandle": h})

    def up(i, f, x, y, label):
        add(i, "fileUpload", x, y, label, "agent 给的真照片", **upload(f, J.book["uploads"]))
        J.keep()
        return i
    from_of = lambda i: i["from"] if isinstance(i.get("from"), list) else [i["from"]] if i.get("from") else []
    need = [pic(J, i, r) for i in J.images for r in from_of(i) if not str(r).startswith("@")]
    need += [J.work / "裁图" / f"{c['id']}_{side}.jpg" for c in J.clips for side, _, box in J.ends(c) if box is not None] + [J.base / r for c in J.clips for r in [*c.get("who", []), *([c["voice"]] if c.get("voice") else [])] if not r.startswith("@")]
    with cf.ThreadPoolExecutor(5) as ex:                            # 先一起传上去，下面再一格一格放
        list(ex.map(lambda f: upload(f, J.book["uploads"]), {hashlib.md5(f.read_bytes()).hexdigest(): f for f in need}.values()))
    J.keep()
    for k, i in enumerate(J.images):
        y, refs = k * 460, []
        for n, r in enumerate(from_of(i)):
            if str(r).startswith("@"):
                refs.append(r[1:])
            else:
                refs.append(up(f"up_{i['id']}_{n}", pic(J, i, r), 0, y + n * 200, f"真照片 · {i['id']}"))
        i["_refs"] = refs
    for k, i in enumerate(sorted(J.images, key=lambda q: any(r in kinds for r in q["_refs"]))):
        y, wait = k * 460, [r for r in i["_refs"] if r in kinds]
        add("t_" + i["id"], "textInput", 380, y, f"{i['id']} · 提示词", "改字就改这里", text=fill(i.get("prompt") or seen_from((LOW if J.d.get("low_rise") and i["stage"] in LOW else STAGE)[i["stage"]], J.street), painted(i["pieces"]) if i.get("stage") == "parts" else i.get("what", WHERE)))
        add(i["id"], "aiImage", 760, y, f"图 · {i['id']}", f"等「{'、'.join(wait)}」出来再跑" if wait else "🟢 可以先跑", model="nano-banana-3", resolution="1K", aspectRatio="9:16", imageInputCount=len(i["_refs"]), nb3Background="opaque", status="idle")
        link("t_" + i["id"], i["id"], "prompt")
        cost[i["id"]] = POINTS["image"]
    for i in J.images:
        for n, r in enumerate(i["_refs"]):
            link(r, i["id"], f"image-{n}")
    for k, c in enumerate(J.clips):
        y, m, src = k * 640, MOVE[c["move"]], {}
        refs = []
        for n, r in enumerate(c.get("who", [])):                    # 主持人的图：@图的 id，或一张档案
            refs.append(r[1:] if r.startswith("@") else up(f"up_{c['id']}_w{n}", J.base / r, 1500, y + n * 200, f"{c['id']} · 主持人 {n + 1}"))
        for side, s, box in J.ends(c):
            src[side] = s if box is None else up(f"up_{c['id']}_{side}", J.work / "裁图" / f"{c['id']}_{side}.jpg", 1500, y + (0 if side == "a" else 300), f"{c['id']} · {'头一格' if side == 'a' else '最后一格'}")
        what = RISE.get(str(c.get("what")).lstrip("@")) or c.get("what") or (GROW.get((kinds.get(src["a"]), str(kinds.get(src["b"])) + "@low" * bool(J.d.get("low_rise")))) or GROW.get((kinds.get(src["a"]), kinds.get(src["b"])), "The building climbs steadily, one floor after another.") if c["move"] == "build" else "the middle of the room")
        sec, talk = c.get("sec", m.get("sec", 4)), c["move"] == "talk"
        add("t_" + c["id"], "textInput", 1900, y, f"{c['id']} · 提示词", "改字就改这里", text=c.get("prompt") or (talk_prompt({**c, "sec": sec}) if talk else fill(seen_from(m["t"].replace("{through}", THROUGH[c.get("through", "balcony")]), J.street), what)))
        add(c["id"], "aiVideo", 2280, y, f"{m['zh']} · {c['id']}", "第 1 张图一定要是讲话那个人" if talk else "只有头一格" if m.get("one") else "头尾两格都是定好的图", model="magi-2", generationType="reference-to-video" if talk else "image-to-video", resolution="1080p", aspectRatio="9:16", duration=str(sec),
            refImageCount=len(refs), referenceVideoCount=0, referenceAudioCount=int(talk and bool(c.get("voice"))), generateAudio=talk, status="idle")
        link("t_" + c["id"], c["id"], "prompt")
        for side, h in (("a", "first-frame"), ("b", "last-frame")):
            if side in src:
                link(src[side], c["id"], h)
        for n, r in enumerate(refs, 1):
            link(r, c["id"], f"ref-image-{n}")
        if talk and c.get("voice"):
            link(up(f"up_{c['id']}_v", J.base / c["voice"], 1500, y + len(refs) * 200, f"{c['id']} · 声音"), c["id"], "ref-audio-1")
        cost[c["id"]] = POINTS["video"](sec)
    r = api("save_workflow", name=J.d["name"], nodes=nodes, edges=edges, **({"workflow_id": J.book["id"]} if J.book["id"] else {}))
    J.book["id"] = r.get("workflow_id") or (r.get("workflow") or {}).get("id") or r.get("id")
    J.keep()
    err = (r.get("validation") or {}).get("errors") if isinstance(r.get("validation"), dict) else None
    print(f"\n画布：https://studio.aigoal.ai/workflow?id={J.book['id']}")
    if any(c["move"] in ("build", "dive", "fly", "rise") for c in J.clips) or J.images:
        print("楼的图是" + ("站在路边看的" if J.street else "从高处看的") + "（不对的话在素材单写 \"view\": \"" + ("aerial" if J.street else "street") + "\"，不然模型会换掉角度）")
    print("画布检查：" + (f"有 {len(err)} 个问题：{json.dumps(err, ensure_ascii=False)[:400]}" if err else "没有问题"))
    done = [i for i in cost if i in J.book.get("got", {})]
    print(f"全部跑一次大约 {sum(cost.values()):.1f} 点（{len(J.images)} 张图、{len(J.clips)} 段影片）" + (f"；已经跑好 {len(done)} 格，剩下大约 {sum(v for i, v in cost.items() if i not in done):.1f} 点" if done else "") + "。现在还没有扣点。")
    pics = [i for i in J.images if i["id"] not in done]
    ready = [i["id"] for i in pics if all(r not in kinds or r in done for r in i["_refs"])]
    print("先跑图：" + " ".join(ready) if pics else "图都好了，可以跑影片：" + " ".join(c["id"] for c in J.clips if c["id"] not in done) if any(c["id"] not in done for c in J.clips) else "全部都跑好了")


def busy(J):
    s = api("run_status", workflow_id=J.book["id"])
    run = [n.get("title") or n.get("node_id") for n in s.get("nodes", []) if any(g.get("status") in ("running", "pending", "processing", "queued", "still_confirming") for g in n.get("generations") or [])]
    if s.get("running") or run:
        sys.exit(f"还有东西在跑（{'、'.join(map(str, run)) or s.get('running')}），现在存画布会把它们的结果冲掉。等跑完再 build。")


def do_run(J, ids, go):
    if not J.book["id"]:
        sys.exit("还没有画布，先 build")
    known = {x["id"] for x in J.images + J.clips}
    if [i for i in ids if i not in known]:
        sys.exit(f"素材单里没有：{'、'.join(i for i in ids if i not in known)}")
    d = api("run_nodes", workflow_id=J.book["id"], node_ids=ids, dry_run=True)
    if d.get("blocked"):
        sys.exit("还不能跑：" + json.dumps(d["blocked"], ensure_ascii=False)[:600])
    vids = {c["id"]: c.get("sec", MOVE[c["move"]].get("sec", 4)) for c in J.clips}
    print(f"试跑通过：{'、'.join(ids)}，大约 {sum(POINTS['video'](vids[i]) if i in vids else POINTS['image'] for i in ids):.1f} 点")
    if not go:
        return print("没有写 --go，所以没有真的跑，没有扣点。")
    pics, movs = [i for i in ids if i not in vids], [i for i in ids if i in vids]
    for part in ([pics] if pics else []) + [movs[k:k + 3] for k in range(0, len(movs), 3)]:          # 影片一次最多 3 支
        r = api("run_nodes", workflow_id=J.book["id"], node_ids=part)
        print("开始跑：", "、".join(str(x.get("title") or x.get("node_id")) for x in r.get("started", [])), ("没跑到：" + str(r["failed"])[:300]) if r.get("failed") else "")
    print("接着用 get 等结果。跑完以前不要再 build，也不要在网页上动这张画布。")


def drift(got, want):
    """影片的一格跟给它的图差多少：回传 (相差几像素, 对得上几个点)。"""
    a, b = (cv.cvtColor(cv.resize(x, (540, 960), interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY) for x in (got, want))
    f = cv.SIFT_create(3000)
    (k1, d1), (k2, d2) = f.detectAndCompute(a, None), f.detectAndCompute(b, None)
    if d1 is None or d2 is None:
        return 999., 0
    ok = [m for m, n in (q for q in cv.BFMatcher().knnMatch(d1, d2, k=2) if len(q) == 2) if m.distance < .75 * n.distance]
    if len(ok) < 8:
        return 999., len(ok)
    p, q = (np.float32([k[i].pt for i in idx]) for k, idx in ((k1, [m.queryIdx for m in ok]), (k2, [m.trainIdx for m in ok])))
    _, mask = cv.findHomography(p, q, cv.RANSAC, 4.)
    if mask is None or mask.sum() < 8:
        return 999., 0
    return float(np.median(np.linalg.norm(p - q, axis=1)[mask.ravel() > 0]) * W / 540), int(mask.sum())


def verify(J, c, f):
    """模型不一定照头尾两张图走，拿影片的第一格和最后一格跟给它的图比。"""
    say, good = [], True
    for side, src, box in J.ends(c):
        want = J.work / "裁图" / f"{c['id']}_{side}.jpg" if box is not None else next(iter((J.work / "出片").glob(src + ".*")), None)
        if not want or not want.exists():
            continue
        cut = ["-i", str(f), "-frames:v", "1"] if side == "a" else ["-sseof", "-0.5", "-i", str(f), "-update", "1"]
        with tempfile.TemporaryDirectory() as t:
            q = pathlib.Path(t) / "f.png"
            subprocess.run(["ffmpeg", "-v", "error", "-y", *cut, str(q)], check=True)
            px, n = drift(imread(q), imread(want))
        good &= px <= 25 and n >= 25
        say.append(f"{'头' if side == 'a' else '尾'}一格" + (f"差 {px:.0f} 像素" if px < 200 and n >= 25 else "完全不一样"))
    if say:
        print("  ✓ 跟给它的图对得上：" if good else "  ✗ 没有照给它的图走，这段不要用：", "，".join(say), "" if good else "。通常是提示词写的角度跟图不一样，看 references/studio-broll.md 的「会出事的地方」", flush=True)


def same_angle(J, c, f):
    """拿掉人、清空家具、放家具：角度一定要跟原来那张一样，不然接起来房间会跳。"""
    r = c["from"][0] if isinstance(c["from"], list) else c["from"]
    want = next(iter((J.work / "出片").glob(str(r)[1:] + ".*")), None) if str(r).startswith("@") else pic(J, c, r)
    if want and pathlib.Path(want).exists():
        got, was = imread(f), imread(want)
        px, n = drift(got, was)
        ok = px <= 25 and n >= 25
        if not ok:                                                       # 白墙、木地板太素，对得上的点不够多：改看墙线、门框、灯槽有没有移动
            g = [cv.GaussianBlur(cv.cvtColor(cv.resize(x, (270, 480), interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY), (0, 0), 1.2).astype(np.float32) for x in (got, was)]
            e = [np.minimum(cv.magnitude(cv.Sobel(x, cv.CV_32F, 1, 0), cv.Sobel(x, cv.CV_32F, 0, 1)), 60) for x in g]
            (dx, dy), sure = cv.phaseCorrelate(e[0], e[1], cv.createHanningWindow((270, 480), cv.CV_32F))
            far = float(np.hypot(dx, dy))                                    # 不同的画面会差几十格，刚好落在两格以内的，把握小一点也算
            px, ok = far * W / 270, sure > .12 and far < 4 or sure > .025 and far < 2
        print(f"  ✓ 角度跟原来那张一样（差 {px:.0f} 像素，剪的时候会自己对准）" if ok else "  ✗ 角度变了，这张不要用，换一张清楚一点的原图再出一次", flush=True)


def do_get(J, wait=540):
    t0, out = time.time(), J.work / "出片"
    while True:
        left, seen = [], []
        for n in api("run_status", workflow_id=J.book["id"]).get("nodes", []):
            i, g = n.get("node_id") or n.get("id"), sorted(n.get("generations") or [{}], key=lambda q: q.get("created_at") or "")[-1]
            st, u = g.get("status") or n.get("status"), g.get("result_url") or n.get("result_url")
            if st == "completed" and u:
                f = out / f"{i}{'.mp4' if '.mp4' in u else pathlib.Path(u.split('?')[0]).suffix or '.png'}"
                mark = J.book.setdefault("got", {})
                if mark.get(i) != u or not f.exists():
                    subprocess.run(["curl", "-sS", "--fail", "--retry", "5", "--retry-all-errors", "-o", str(f), u], check=True)
                    mark[i] = u
                    J.keep()
                    print("✓", f, flush=True)
                    for c in J.clips:
                        if c["id"] == i:
                            verify(J, c, f)
                    for c in J.images:
                        if c["id"] == i and c.get("stage") in ("nobody", "bare", "furnished", "parts"):
                            same_angle(J, c, f)
                seen.append(i)
            elif st == "failed":
                print("✗", n.get("title") or i, str(g.get("error"))[:300], flush=True)
            elif st in ("running", "pending", "processing", "queued", "still_confirming"):
                left.append(i)
        if not left or time.time() - t0 > wait:
            print(f"已经有 {len(seen)} 个结果" + (f"，还在跑：{'、'.join(left)}（再 get 一次就好，不要重跑）" if left else "，没有在跑的了"))
            return
        time.sleep(20)


# ---------- 配乐：Suno，就是 studio.aigoal.ai 里面的 AI Music ----------
# 名字 → (什么片用, 风格)。速度、第几秒打下来、低音怎样走，都是照参考片量出来的，对照表在 references/music.md。Suno 不会每次都照足，出来一定要用 beat.py 量。
_END = " Instrumental only, no singing, no vocal chops, no spoken words. Hard clean ending, no fade out. Loud, wide, modern master."
SONGS = {
    "酷": ("留白、细反、细重、空心、窄高：慢半拍的 trap，很多空位", "Half-time luxury trap, 140 BPM felt as 70, A minor. Long gliding 808 sub bass, one hard dry snare every fourth beat, very sparse crisp hats, a single lonely filtered bell or pluck motif, lots of empty space, confident, expensive, cool. "
          "Structure: two bars of tense filtered intro, about three seconds, then the first heavy 808 drop; full beat for eight bars; one bar where everything stops; slam back in with the full 808; another eight bars; one bar of silence; final drop." + _END),
    "优雅": ("海报、老电影、换体：慢慢来，像六十年代意大利度假片", "Elegant Italian riviera lounge, 100 BPM, 1960s film score feel, warm nylon guitar plucks, upright bass, soft brushed drums, light Rhodes and vibraphone, sunlit, unhurried, refined, sophisticated. "
            "Structure: the first four seconds are almost empty, one soft guitar phrase and room air; then the bass and brushes enter gently; the melody opens up at about sixteen seconds; a short pause before the last phrase; one final held chord." + _END),
    "高级": ("留白、换体、海报：安静的 house，讲话多的片最好用", "Quiet luxury deep house, 121 BPM, soft four on the floor kick, round warm sub bass, felt piano chords, airy pads, tiny shaker, minimal, classy, golden hour. "
            "Structure: one deep sub hit on the very first beat, then piano and air only; kick and bass enter at about four seconds; every eight bars the bass drops out for one bar and comes back with a deep hit; calm confident groove, never busy." + _END),
    "电影": ("整支都是运镜、几乎没有讲话：电影感 trap，低音像关门", "Cinematic dark trap, 157 BPM felt as 78, A minor, huge deep sub hits, low string ostinato, ticking clock hats, metallic tension, short risers, blockbuster trailer weight, luxurious and dangerous. "
            "Structure: four seconds of tension, then one enormous low hit; full beat for eight bars; four bars of stripped tension with the clock only; a bigger second drop; last enormous hit and silence." + _END),
    "停顿": ("设施一站一站跳：每一两小节整首停一下再砸回来", "Tight stop-start luxury funk house, 114 BPM, punchy kick and snare together, deep slap bass, short brass stabs, dry and percussive. The whole band stops dead for half a beat to one beat at the end of every bar or two, total silence, then everyone slams back in together on the downbeat. "
            "Structure: starts immediately on a big hit; the stops keep coming at the end of every phrase; each return is a huge clean hit; last hit ends hard." + _END),
    "hype": ("起楼、倒数、开卖：一路顶上去的 house", "Hyped slap house, 126 BPM, A minor, big plucky sliding sub bass, punchy four on the floor kick, big claps, rolling open hats, short festival risers, young, flashy, night city energy. "
             "Structure: four bars of stripped tension with ticking hats and a fast rising riser, one beat of total silence, then a huge full drop non-stop for sixteen bars; two bar break with a riser; second even bigger drop." + _END),
}


class Tunes:
    """只要歌、没有素材单的时候：给一个文件夹就好，歌和单号都放在里面。"""

    def __init__(s, folder):
        s.out, s.f = pathlib.Path(folder), pathlib.Path(folder) / "配乐单号.json"
        s.d = {"name": s.out.resolve().name}
        s.book = json.loads(s.f.read_text(encoding="utf-8")) if s.f.exists() else {}

    def keep(s):
        s.f.write_text(json.dumps(s.book, ensure_ascii=False, indent=1), encoding="utf-8")


def do_music(J, names, go):
    """一款一张单，几款一起送。单号先记下来再送：断线了用同一个单号接，不会扣两次。"""
    mine = J.d.get("music")
    if bad := [n for n in names if n not in SONGS]:
        sys.exit(f"没有「{bad[0]}」这款配乐。有：{'、'.join(SONGS)}")
    if not names and not mine:
        return print("配乐用 studio.aigoal.ai 的 AI Music（Suno）。挑一两款，写在后面：\n" + "\n".join(f"  {k:4s} {v[0]}" for k, v in SONGS.items()) + "\n例：studio_property.py music 素材单.json 酷 高级 --go（一款出两个版本）")
    out = J.out if isinstance(J, Tunes) else J.work / "出片"
    todo = {n: ("music:" + n, f"配乐-{n}", {"title": f"{J.d['name'][:50]} {n}", "style": SONGS[n][1], "duration": 60}) for n in names} or {"自己写的": ("music", "配乐", {"title": J.d["name"][:60], "duration": 60, **mine})}
    cost = {n: api("music_quote", **m)["credits"] for n, (_, _, m) in todo.items()}
    print("AI Music（Suno）：" + "、".join(f"{n} {c} 点" for n, c in cost.items()) + "。每款出两个版本")
    if not go and any(k not in J.book for k, *_ in todo.values()):
        for n, (_, _, m) in todo.items():
            print(f"\n【{n}】要自己在网页的 AI Music 做，把这段贴进 style，选没有人声：\n{m['style']}")
        return print("\n没有写 --go，所以没有真的跑，没有扣点。")
    for k, *_ in todo.values():
        J.book.setdefault(k, str(uuid.uuid4()))
    J.keep()

    def one(n):
        k, name, m = todo[n]
        api("generate_music", request_id=J.book[k], expected_credits=cost[n], **m)
        for _ in range(30):
            r = api("music_status", request_id=J.book[k])
            if r.get("status") == "completed":
                for i, t in enumerate(r["tracks"], 1):
                    f = out / f"{name}-{i}.mp3"
                    subprocess.run(["curl", "-sS", "--fail", "--retry", "5", "--retry-all-errors", "-o", str(f), t["audio_url"]], check=True)
                    print("✓", f, f"{t['duration']:.0f} 秒", flush=True)
                return
            if r.get("status") == "failed":
                return print(f"✗ {n} 没有出来：" + str(r)[:300])
            time.sleep(15)
        print(f"{n} 还没好，等一下再跑一次同一句，会接回同一首。")
    with cf.ThreadPoolExecutor(3) as ex:
        list(ex.map(one, todo))
    print(f"再用 beat.py 量拍子和 drop。不喜欢要重出一首，把 {J.f.name} 里 music 那一行删掉再跑。")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("do", choices=["crop", "build", "run", "get", "music"])
    ap.add_argument("job")
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--go", action="store_true", help="真的跑，会扣点")
    a = ap.parse_args()
    if not pathlib.Path(a.job).exists():
        ap.error(f"找不到这份素材单：{a.job}")
    if a.do == "music":
        return do_music(Tunes(a.job) if pathlib.Path(a.job).is_dir() else Job(a.job), a.ids, a.go)
    J = Job(a.job)
    if a.do == "run":
        do_run(J, a.ids or sys.exit("要写跑哪几格"), a.go)
    else:
        {"crop": do_crop, "build": do_build, "get": do_get}[a.do](J)


if __name__ == "__main__":
    main()
