#!/usr/bin/env python3
"""照真实厘米把产品和手拼到场景上，做成「比例草图」。只要 Pillow。
产品图、手图：纯白背景、正面平视。手图：手指朝上，手腕看得到。
例：python3 scale_draft.py --product 产品.jpg --product-cm 18.5 --hand 手.jpg --hand-tip 142 --hand-wrist 824 \
      --scene 场景.jpg --px-per-cm 21.6 --product-at 350,900 --hand-at 162,745 --rotate 90 --out 比例草图.jpg
--product-cm 是产品最宽那边；--hand-tip / --hand-wrist 是中指尖和手腕在手图里的 y（像素）。
--product-at 是产品底部中间的位置；--hand-at 是转好以后手图左边中间的位置。"""
import argparse
from PIL import Image, ImageChops, ImageFilter, ImageOps

def cut(path, t):
    m = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    r, g, b = ImageChops.difference(m, Image.new("RGB", m.size, "white")).split()
    a = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 * (v > t)).filter(ImageFilter.MedianFilter(5))
    if not a.getbbox():
        raise SystemExit(f"{path}：找不到东西，背景要纯白")
    m.putalpha(a.filter(ImageFilter.GaussianBlur(1)))
    return m, a.getbbox()

def pair(s):
    return tuple(int(float(v)) for v in s.split(","))

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
for n in ("product", "hand", "scene", "out"):
    p.add_argument("--" + n, required=True)
for n in ("product-cm", "hand-tip", "hand-wrist", "px-per-cm"):
    p.add_argument("--" + n, type=float, required=True)
p.add_argument("--hand-cm", type=float, default=17.5, help="手腕到中指尖，预设成年女性 17.5")
p.add_argument("--product-at", type=pair, required=True)
p.add_argument("--hand-at", type=pair, required=True)
p.add_argument("--rotate", type=float, default=90, help="手逆时针转几度；90 = 手指朝左")
p.add_argument("--threshold", type=int, default=35)
a = p.parse_args()
if a.hand_wrist <= a.hand_tip:
    raise SystemExit("手腕的 y 要比指尖大")
scene = ImageOps.exif_transpose(Image.open(a.scene)).convert("RGB")
prod, box = cut(a.product, a.threshold)
prod = prod.crop(box)
w = round(a.product_cm * a.px_per_cm)
prod = prod.resize((w, round(w * prod.height / prod.width)), Image.LANCZOS)
hand, box = cut(a.hand, a.threshold)
q = a.hand_cm * a.px_per_cm / (a.hand_wrist - a.hand_tip)
hand = hand.crop(box)
hand = hand.resize((round(hand.width * q), round(hand.height * q)), Image.LANCZOS).rotate(a.rotate, expand=True, resample=Image.BICUBIC)
scene.paste(prod, (a.product_at[0] - prod.width // 2, a.product_at[1] - prod.height), prod)
scene.paste(hand, (a.hand_at[0], a.hand_at[1] - hand.height // 2), hand)
scene.save(a.out, quality=95)
print(f"{a.out}：产品宽 ÷ 手长 = {a.product_cm / a.hand_cm:.2f}（出图后照这个数字量）")
