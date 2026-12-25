"""Frame helpers for portrait tours. Inputs are uint8 OpenCV BGR frames.
Masks are single-channel uint8 (white = opaque). No file or network I/O.
"""
import colorsys
import functools
import math

import cv2 as cv
import numpy as np


def _palette(*stops):
    bgr = np.array([list(bytes.fromhex(s))[::-1] for s in stops])
    xp = np.linspace(0, 255, len(stops))
    return np.stack([np.interp(np.arange(256), xp, c) for c in bgr.T], -1).astype(np.uint8)


PALETTES = {
    "fire": _palette("590526", "ac001d", "f32306", "ff5809", "ff9625"),
    "sea": _palette("27144c", "452278", "0758bd", "06b6f5", "88ffff"),
    "ice": _palette("22145f", "0a40a2", "0983da", "2adffe", "a9ffff"),
    "sun": _palette("792252", "f33503", "ff6709", "ffb02e", "fff5a0"),
}


@functools.lru_cache(64)
def live(c):
    """从一个颜色配出一条色带：后面越亮，字越深（橙会走向绛红，青会走向蓝）；后面越暗，字越亮。"""
    h, s, v = colorsys.rgb_to_hsv(*(int(c.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)))
    warm = h < .20 or h > .83
    def at(turn, sat, val):
        r = colorsys.hsv_to_rgb((h + turn / 360) % 1, min(1, s * sat), min(1, v * val))
        return "%02x%02x%02x" % tuple(round(x * 255) for x in r)
    stops = [(-26, 1.12, .66), (-18, 1.10, .80), (-7, 1.04, .94), (0, 1, 1), (6, .92, 1.04), (12, .82, 1.1)] if warm else [(12, 1.2, .74), (8, 1.15, .84), (3, 1.08, .93), (0, 1, 1), (-3, .86, 1.04), (-5, .70, 1.08)]
    return _palette(*(at(*x) for x in stops))


def _check(frame):
    if frame.dtype != np.uint8 or frame.ndim != 3 or frame.shape[2] != 3 or not frame.size:
        raise ValueError("Expected a nonempty uint8 BGR frame")


def ink(frame, tone="fire", offset=0):
    """Return the fill for the rectangle under a word, before its shadow."""
    _check(frame)
    if tone == "difference":
        return 255 - frame
    if tone.startswith("ink:"):
        h, w = frame.shape[:2]
        small = cv.resize(frame, (max(2, w // 7), max(2, h // 7)), interpolation=cv.INTER_AREA)
        g = cv.resize(cv.cvtColor(cv.GaussianBlur(small, (5, 5), 1.15), cv.COLOR_BGR2GRAY), (w, h)).astype(np.float32)
        return live(tone[4:])[np.clip((255 - g) * .74 + 70 + offset, 0, 255).astype(np.uint8)]
    if tone not in PALETTES:
        raise ValueError(f"Unknown tone: {tone}")
    h, w = frame.shape[:2]
    small = cv.resize(frame, (max(2, w // 7), max(2, h // 7)), interpolation=cv.INTER_AREA)
    neg = 255 - cv.resize(cv.GaussianBlur(small, (5, 5), 1.15), (w, h))
    # Signed arithmetic matters here. An unsigned blue-minus-red wraps around.
    luminance = cv.cvtColor(neg, cv.COLOR_BGR2GRAY).astype(np.float32)
    light = .75 * luminance + .25 * neg[:, :, 2]
    value = (light - 127) * 1.05 + 126 + .39 * (neg[:, :, 0].astype(np.float32) - neg[:, :, 2])
    if tone == "ice":
        value -= 12
    elif tone == "sea":
        value = (value - 138) * 1.30 + 112
    elif tone == "sun":
        value = (value - 125) * 1.24 + 108
    else:
        value -= 29
    return PALETTES[tone][np.clip(value + offset, 0, 255).astype(np.uint8)]


def hero(frame, mask, x, y, tone="fire", *, person=None, opacity=1., offset=0):
    """Composite a glyph mask at its top left, optionally behind a full-frame matte."""
    _check(frame)
    if mask.ndim != 2 or mask.dtype != np.uint8:
        raise ValueError("Expected a uint8 glyph mask")
    if person is not None and (person.shape != frame.shape[:2] or person.dtype != np.uint8):
        raise ValueError("The person mask must match the frame")
    out = frame.copy()
    x, y = round(x), round(y)
    l, t = max(x, 0), max(y, 0)
    r, b = min(frame.shape[1], x + mask.shape[1]), min(frame.shape[0], y + mask.shape[0])
    if r <= l or b <= t:
        return out
    alpha = mask[t-y:b-y, l-x:r-x].astype(np.float32) / 255
    alpha *= np.clip(opacity, 0, 1)
    if person is not None:
        alpha *= 1 - person[t:b, l:r].astype(np.float32) / 255
    roi = frame[t:b, l:r]
    fill = ink(roi, tone, offset)
    out[t:b, l:r] = np.rint(roi + (fill.astype(np.float32) - roi) * alpha[..., None])
    return out


def ramp(q, mode="race"):
    """Map normalized output time to normalized source time, without reversing."""
    u = min(1., max(0., q))
    if mode == "sync":
        return u
    if mode == "out":
        return .54 * u + .46 * u**4
    if mode == "in":
        return .53 * u + .47 * (1 - (1-u)**4)
    if mode == "race":
        return .40 * u + .30 * (u**4 + 1 - (1-u)**4)
    raise ValueError(f"Unknown speed curve: {mode}")


# Frames at 24 fps, outgoing and incoming (degrees, dx, dy, added scale), light.
MOVES = {
    "whip":    (6, 7, (-5, -.31, -.035, .89), (-4, .26, .035, .77), .43),
    "launch":  (5, 8, (6, 0, -.08, 1.35), (-18, .015, 0, .99), .40),
    "pull":    (6, 8, (4, -.26, -.12, 1.03), (-2, .08, .03, 1.42), .44),
    "insideL": (8, 7, (2, .47, .06, 1.72), (0, -.12, .015, .93), .34),
    "slide":   (6, 6, (-3, -.43, .01, 1.11), (2, .36, 0, .89), .18),
    "roll":    (6, 7, (-21, -.12, -.04, 1.61), (30, .04, .045, 1.21), .12),
    "pillar":  (4, 4, (0, -.09, 0, .25), (0, .12, 0, .32), 0),
    "orbit":   (6, 7, (-30, 0, -.09, 1.17), (32, .02, .06, 1.24), .08),
}


def transition(frame, move, delta, fps=24, *, strength=1., light=1., mirror=False):
    """delta = output frame index minus first incoming index. Use one side only."""
    _check(frame)
    if not math.isfinite(fps) or fps <= 0 or not 0 <= strength <= 1 or not 0 <= light <= 1:
        raise ValueError("Use positive fps and strength/light in [0, 1]")
    before, after, exit_pose, entry_pose, lift = MOVES[move]
    incoming = delta >= 0
    length = after if incoming else before
    distance = (delta if incoming else -delta-1) * 24 / fps
    if distance >= length or not strength:
        return frame
    angle, dx, dy, zoom = entry_pose if incoming else exit_pose
    if mirror:
        angle, dx = -angle, -dx

    def power(d):
        return strength * max(0., min(1., 1 - (d+.12)/length)) ** (2.6 if incoming else 2.85)

    p = power(distance)
    shutter = .84 * 24 / fps
    velocity = power(distance - .4 * 24/fps) - power(distance + .4 * 24/fps)
    samples = min(14, max(1, int(velocity * (zoom+.35) * 59)))
    height, width = frame.shape[:2]
    down = 2 if samples >= 5 and min(height, width) >= 4 else 1
    w, h = width // down, height // down
    src = cv.resize(frame, (w, h)) if down == 2 else frame
    total = np.zeros_like(src, dtype=np.uint16)
    for j in range(samples):
        q = power(distance + shutter * ((j+.5)/samples - .5))
        matrix = cv.getRotationMatrix2D((w/2, h/2), angle*q, 1 + zoom*q)
        matrix[:, 2] += (w*dx*q, h*dy*q)
        total += cv.warpAffine(src, matrix, (w, h), borderMode=cv.BORDER_REFLECT_101)
    gain = p * lift * light
    result = cv.convertScaleAbs(total, alpha=(1 + gain*1.4)/samples, beta=gain*72)
    if down == 2:
        result = cv.resize(result, (width, height))
    if p > .26 and move in {"slide", "whip", "pull"}:
        result = cv.blur(result, (round(40*p*width/1080)+1, 1))
    return result
