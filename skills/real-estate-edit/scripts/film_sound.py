"""整支片的声音：人声 + 音乐 + 音效，混成一条 wav。给 film.py 用。
规矩：转场的声音最响那一刻对准切点；字一出现同一格就响；讲话的段落音乐退下去、拿掉低音。写了 hype 的镜头鼓全开，有人讲话只退 7 分贝、低音鼓留着，观众才感觉得到卡点。
音效先用你给的 sfx_dir（例如剪映的 lg-*.mp3），没写就用 video-craft 自带的，都没有才用这里合成的。"""
import pathlib
import subprocess

import numpy as np

R = 48000
# 用途 → 档名里找什么（前面的优先）。同一种用途会轮流用，不会一直是同一声。
ROLES = {
    "whoosh": ["lg-sou.", "lg-whoosh.", "whoosh_short."], "whoosh2": ["lg-sou2.", "lg-hu.", "swish."], "swipe": ["lg-shua.", "lg-page.", "zip_up."],
    "spin": ["lg-whoosh.", "lg-hu2.", "whoosh_long."], "zoom": ["lg-zoom.", "lg-hu2.", "whoosh_up."], "boom": ["lg-openboom.", "boom.", "lg-filmdong."], "flash": ["lg-flash.", "camera.", "flash."],
    "hit": ["lg-dong2.", "lg-peng.", "hit.", "thud."], "slide": ["lg-sou2.", "lg-hu.", "swish."], "type": ["lg-dazi.", "lg-type.", "tap."], "pop": ["lg-pop.", "lg-bubble.", "lg-click.", "pop."],
    "tick": ["lg-tick.", "lg-gameclick.", "tick."], "ding": ["lg-ding3.", "lg-ding.", "lg-dingding.", "ding."], "scan": ["lg-scan.", "lg-techshow.", "sweep_light."], "shine": ["lg-magic.", "lg-fairy.", "lg-chime.", "shimmer."],
    "build": ["lg-heavy.", "lg-clang.", "stamp."], "glitch": ["lg-glitch.", "glitch."], "rise": ["riser.", "whoosh_up."], "fly": ["lg-hu2.", "whoosh_long.", "lg-whoosh."],
    # 字款自己配的：轻轻放下、扎实一下、很深一声、灯管亮、字甩进来、很轻一点、前面那一口气
    "land": ["lg-impact-light.", "lg-dong2.", "thud."], "punch": ["lg-stamp.", "lg-fist.", "punch."], "deep": ["lg-filmdong.", "lg-dong-film.", "suspense_hit."], "neon": ["lg-scan.", "lg-techshow.", "sweep_light."],
    "swish": ["lg-sou.", "lg-shua.", "swish."], "tap": ["lg-click.", "lg-gameclick.", "tap."], "air": ["lg-hu.", "lg-wind.", "whoosh_short."],
}
ONSET = {"boom", "hit", "type", "pop", "tick", "ding", "flash", "build", "scan", "shine", "glitch", "land", "punch", "deep", "neon", "tap"}      # 一开始就响的；其他的是「呼」一声，对准最响那一刻
LEVEL = {"whoosh": -15, "whoosh2": -15, "swipe": -17, "spin": -14, "zoom": -15, "boom": -10, "flash": -17, "hit": -14, "slide": -17, "type": -22, "pop": -19, "tick": -25, "ding": -17, "scan": -21, "shine": -20, "build": -17, "glitch": -17, "rise": -19, "fly": -13, "land": -13, "punch": -13, "deep": -13, "neon": -21, "swish": -18, "tap": -24, "air": -19}
FREE = ("tick", "glitch", "rise", "air", "tap")                                                          # 垫在旁边的，跟重的那一声一起响，不算太挤


class Lost(SystemExit):
    """声音档读不到。没有人接住，就停下来把这句话印出来。"""


def away(f):
    """档案还在云端（Google Drive、iCloud、OneDrive）：名字看得到，内容还没有下载。"""
    st = pathlib.Path(f).stat()
    return bool(getattr(st, "st_flags", 0) & 0x40000000 or getattr(st, "st_file_attributes", 0) & 0x401000)


def read(path, a=0., d=None, rate=R, af=None):
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{a:.4f}", "-i", str(path), "-vn", "-ac", "2", "-ar", str(rate)] + (["-t", f"{d:.4f}"] if d else []) + (["-af", af] if af else []) + ["-f", "f32le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode:
        raise Lost(f"这个声音档读不到：{path}\n" + ("它还在云端，没有下载到这台电脑。在 Finder（或档案总管）对它按右键，选「立即下载」，再跑一次。" if away(path) else r.stderr.decode(errors="replace").strip()[-300:]))
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()


def synth(role):
    """没有音效档时自己做一个。"""
    g = np.random.default_rng(len(role))
    if role in ONSET:
        d, f0, f1, k, nz = {"boom": (.9, 95, 38, 5, .25), "hit": (.35, 150, 55, 11, .3), "build": (.3, 210, 90, 12, .5), "type": (.05, 2400, 1500, 70, .6), "tick": (.03, 3000, 2600, 110, .3), "pop": (.09, 520, 980, 34, .05),
                            "ding": (.7, 1760, 1760, 7, 0), "flash": (.12, 1800, 700, 30, .8), "glitch": (.16, 900, 3400, 16, 1.4), "scan": (.35, 700, 2100, 6, .05), "shine": (.8, 2093, 2637, 5, .02),
                            "land": (.6, 82, 44, 7, .12), "punch": (.3, 170, 62, 13, .4), "deep": (1.6, 62, 36, 3, .1), "neon": (.4, 900, 1800, 7, .3), "tap": (.04, 2100, 1700, 90, .3)}[role]
        t = np.arange(int(d * R)) / R
        x = np.sin(2 * np.pi * np.cumsum(np.linspace(f0, f1, len(t))) / R) + nz * g.normal(0, .6, len(t))
        x *= np.exp(-k * t) * np.minimum(1, t / .002)
    else:
        d = {"rise": 1.1, "fly": .7}.get(role, .42)
        t = np.arange(int(d * R)) / R
        X = np.fft.rfft(g.normal(0, 1, len(t)))
        f = np.fft.rfftfreq(len(t), 1 / R)
        a, b = (np.fft.irfft(X * np.exp(-.5 * (np.log(np.maximum(f, 1) / c) / .45) ** 2), len(t)) for c in (600, 2600))
        p = t / d
        x = (a * (1 - p) + b * p) * (p ** 2.2 * np.minimum(1, (1 - p) / .03) if role == "rise" else np.sin(np.pi * p) ** 2.4)
    x = x / np.abs(x).max()
    return np.stack([x, x], 1).astype(np.float32)


def join(x, parts, fade=.02):
    """把一首歌按小节重新接：parts = [[从, 到], …]（秒，都落在小节线上）。接口叠 20 毫秒，听不出来。"""
    k, out = int(fade * R), None
    r = np.linspace(0, 1, k)[:, None].astype(np.float32)
    for a, b in parts:
        i = max(0, int(a * R) - k // 2)
        y = x[i:int(b * R) + k // 2].copy()
        if out is None:
            out = y
        else:
            out[-k:] = out[-k:] * np.sqrt(1 - r) + y[:k] * np.sqrt(r)
            out = np.concatenate([out, y[k:]])
    return out


class Bank:
    told = False

    def __init__(s, folder):
        s.files = sorted(pathlib.Path(folder).expanduser().glob("*.*")) if folder else []
        s.turn, s.mem = {}, {}

    def get(s, role):
        c = [f for k in ROLES[role] for f in s.files if f.name.startswith(k) and f.suffix.lower() in (".mp3", ".wav", ".m4a")]
        if not c:
            return s.load("synth:" + role, role)
        i = s.turn.get(role, 0)
        s.turn[role] = i + 1
        f = c[i % min(len(c), 2)]
        try:
            return s.load(str(f), role)
        except Lost:                                              # 读不到就不要停：还在云端的一次过全部跳过，改用自己做的
            gone = {q for q in s.files if q == f or away(q)}
            s.files = [q for q in s.files if q not in gone]
            if not Bank.told:                                     # 有音乐、没有音乐各混一次，讲一次就够
                print(f"△ {len(gone)} 个音效档读不到（多数是还在云端，没有下载到这台电脑），先用脚本自己做的声音。要用原来的：对 {f.parent.name} 文件夹按右键选「立即下载」，或者在 sound.sfx_dir 写一个在电脑里的音效文件夹")
            Bank.told = True
            return s.get(role)

    def load(s, key, role):
        if key not in s.mem:
            x = synth(role) if key.startswith("synth:") else read(key, d=3)
            e = np.sqrt(np.convolve((x ** 2).mean(1), np.ones(480) / 480, "same"))
            pk = e.max() + 1e-9
            on = int(np.argmax(e > pk * .22)) if role in ONSET else int(np.argmax(e))
            s.mem[key] = (x / (np.abs(x).max() + 1e-9), on, key)
        return s.mem[key]


def events(p):
    """从镜头和字自动列出该响的地方：(秒, 用途, 额外分贝)。"""
    from effects import name_of
    from film import SOUND_OF
    from type_styles import LAYOUT as STYLED, landed
    ev = []
    for t, w in landed(p):                                        # 字款自己配的：落地一声，前面垫一口气
        ev += [(t, w[a], 0) for a in ("sfx", "lead") if w.get(a)]
    def tick(a, q):
        n = max(3, int(q.get("sec", 1.) / .07))
        return [(a + q.get("sec", 1.) * (.12 + .76 * k / n), "tick", -3) for k in range(n)] + [(a + q.get("sec", 1.) * .9, "ding", 0)]
    for i, s in enumerate(p["shots"]):
        t = s["_t"]
        kind = name_of(s.get("cut", "cut"))
        if i and kind in SOUND_OF and not s.get("mute"):
            ev += [(t, "rise", 0)] if kind == "slam" else [(t, SOUND_OF[kind], 0)]
        if s.get("ramp") == "fly" and not s.get("mute"):
            ev.append((t + s.get("peak", .46) * s["_n"] / p["fps"], "fly", 0))
        for q in s.get("text", []):
            if q.get("mute") or "_off" in q:                      # 从前一个镜头带过来的字，已经响过了
                continue
            a, ty = t + q.get("at", 0), q.get("type")
            if ty in STYLED:
                continue
            if "count" in q:
                ev += tick(a, q)
            elif ty == "plane":
                ev += [(t + w.get("at", q.get("at", 0)), {"slide": "slide", "slide_l": "slide", "slide_r": "slide", "drop": "type"}.get(w.get("in"), "hit"), 0) for w in q["words"] if w.get("w", 0) > .3 and not w.get("mute")]
            elif ty == "stack":
                ev += [(a + k * q.get("step", .32), "hit" if k == 0 else "pop", 0) for k in range(len(q["lines"]))]
            elif ty == "route":
                ev += [(a, "scan", 0)] + [(a + x.get("at", 0), "pop", 2) for x in q.get("pins", [])]
            elif ty == "stair":
                ev += [(t + r.get("at", q.get("at", 0)), "hit" if r.get("w", 0) >= .5 else "pop", 0) for r in q["lines"] if r.get("w", 0) >= .34 and not r.get("mute")]
            elif ty is None and q.get("w", 0) >= .45:
                ev.append((a, "hit", 0))
            if "sheen" in q:
                ev.append((a + q["sheen"], "shine", 0))
    for o in p.get("over", []):
        if o.get("type") == "card":
            a = p["_ids"][o["from"]]["_t"] + o.get("at", 0)
            ev += [(a + k * o.get("step", .28), "pop", 0) for k in range(len(o["rows"]))]
        for w in o.get("words", [o]):
            if "count" in w:
                ev += tick(p["_ids"][o["from"]]["_t"] + o.get("at", 0) + (w.get("at", 0) if w is not o else 0), w)
    late = p.get("sound", {}).get("lag", .03)                    # 画面比拍子早一格到，重击的声音要跟鼓同一刻
    for h in p["_hits"]:
        pw = h.get("power", 1.)
        ev += [(h["t"] + late, "boom" if pw >= .7 else "hit", round(20 * np.log10(max(.35, min(1, pw))), 1))] + ([(h["t"] + .03, "glitch", 0)] if h.get("glitch", 1.) and pw >= .7 else [])
    ev.sort(key=lambda e: (e[0], LEVEL[e[1]] * -1))
    out = []
    for e in ev:                                                # 太挤的拿掉，留呼吸
        near = [o for o in out[-6:] if o[1] not in FREE]
        if near and e[1] not in FREE and e[0] - near[-1][0] < .16:
            if LEVEL[e[1]] > LEVEL[near[-1][1]] + 1:              # 同一刻两个声音：留重的那个
                out[out.index(near[-1])] = e
            continue
        out.append(e)
    return out


def swells(p):
    """口播的重点句底下，慢慢涌上来一层低音，字收掉它也收掉：[(从第几秒, 到第几秒)]。不要就在那一组写 "swell": 0。"""
    from film import words_of
    out = []
    for k, s in enumerate(p["shots"]):
        for q in s.get("text", []):
            if q.get("type") != "hero" or q.get("mute") or "_off" in q or not q.get("swell", (q.get("style") or s.get("style") or p.get("style")) == "talk"):
                continue
            ws = words_of(p, k, q)
            a, b = min(w.get("at", 0) for w in ws), max(w.get("to", s["_n"] / p["fps"]) for w in ws)
            if b - a > .4:
                out.append((s["_t"] + a, s["_t"] + b))
    return out


def rumble(d):
    """低音慢慢变大，最后 40 毫秒收掉。手机喇叭放不出很低的声音，所以上面加一点听得到的。"""
    n = int(d * R)
    t = np.arange(n) / R
    X = np.fft.rfft(np.random.default_rng(7).normal(0, 1, n))
    f = np.fft.rfftfreq(n, 1 / R)
    x = sum(g * np.fft.irfft(X * np.exp(-.5 * (np.log(np.maximum(f, 1) / c) / .35) ** 2), n) for c, g in ((62, 1.), (150, .5)))
    x = x / (np.abs(x).max() + 1e-9) + .5 * np.sin(2 * np.pi * np.cumsum(np.linspace(44, 58, n)) / R)
    x *= (t / d) ** 1.5 * np.minimum(1, (d - t) / .04)
    return np.repeat((x / np.abs(x).max())[:, None], 2, 1).astype(np.float32)


def loud(x):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-f", "f32le", "-ar", str(R), "-ac", "2", "-i", "-", "-af", "ebur128", "-f", "null", "-"], input=x.astype(np.float32).tobytes(), capture_output=True)
    v = [l for l in r.stderr.decode("utf8", "ignore").splitlines() if l.strip().startswith("I:")]
    return float(v[-1].split()[1]) if v else -70.


def hear(x):
    """每 10 毫秒多响（分贝），比这一句平常讲话的响度大多少。"""
    k = R // 100
    y = np.pad((x ** 2).mean(1), (0, -len(x) % k)).reshape(-1, k).mean(1)
    d = 10 * np.log10(y + 1e-10)
    return d - np.percentile(d, 90) if len(d) else np.zeros(1)


def opens(x):
    """真正开口是第几秒（前面那一点静的不算）。"""
    on = np.flatnonzero(hear(x) > -18)
    return on[0] / 100 if len(on) else 0.


def placed(p, v, x):
    """这一句放在片子第几秒。写 on = [镜头, 第几拍] 的话，开口那一刻刚好踩在拍子上。"""
    from film import when
    if "on" in v:
        return when(p, [v["on"][0], v["on"][1] * 60 / p.get("bpm", 120)]) - opens(x)
    return when(p, v.get("at", 0))


def listen(p, said):
    """耳朵听不到的人也查得出来：有没有一句切在声音中间、两句有没有叠在一起。"""
    say, last = lambda v: v.get("say", v["src"])[:28], None
    for v, x in said:
        d, name = hear(x), say(v)
        for side, z, at in (("开头", d[:1], v.get("in", 0)), ("结尾", d[-2:], v.get("to"))):
            if at is None or side == "开头" and at < .05 or z.max() < -14:
                continue
            a = max(0, at - .10)
            w = hear(read(p["_base"] / v["src"], a, .30))
            if w.min() > d[len(d) // 2] - 60 and len(w) > 5:
                print(f"△ 旁白「{name}」{side}切在声音中间：{at:.2f} 改成 {a + int(np.argmin(w)) / 100:.2f}")
    row = sorted((placed(p, v, x) + opens(x), placed(p, v, x) + (np.flatnonzero(hear(x) > -18)[-1] + 1) / 100 if (hear(x) > -18).any() else 0, say(v)) for v, x in said)
    for a, b in zip(row, row[1:]):
        if b[0] < a[1] - .03:
            print(f"△ 两句叠在一起 {a[1] - b[0]:.2f} 秒：「{a[2]}」还没讲完，「{b[2]}」就开始了（{b[0]:.2f} 秒）")


def mix(p, out, music=True):
    from film import when
    S, base = p.get("sound", {}), p["_base"]
    n = int(p["_total"] / p["fps"] * R)
    bus = {k: np.zeros((n, 2), np.float32) for k in ("voice", "music", "sfx")}

    def add(b, x, t, db=0.):
        i = round(t * R)
        a = max(0, -i)
        m = min(len(x) - a, n - max(i, 0))
        if m > 0:
            bus[b][max(i, 0):max(i, 0) + m] += x[a:a + m] * 10 ** (db / 20)
    said = [(v, read(base / v["src"], v.get("in", 0), v["to"] - v.get("in", 0) if "to" in v else None, af=v.get("af"))) for v in S.get("voice", [])]
    listen(p, said)
    even = {}                                                    # 几次录的声音大小不一样：每个档案先调到一样响
    for f in {v["src"] for v, _ in said}:
        l = loud(np.concatenate([x for v, x in said if v["src"] == f]))
        even[f] = min(12, max(-12, -16 - l)) if S.get("even", True) and l > -50 else 0.
    for v, x in said:
        f = min(int(.012 * R), len(x) // 2)
        x[:f] *= np.linspace(0, 1, f)[:, None]
        x[-f:] *= np.linspace(1, 0, f)[:, None]
        add("voice", x, placed(p, v, x), v.get("db", 0) + even[v["src"]])
    m = S.get("music")
    if music and m:
        af = f"atempo={m['speed']}" if m.get("speed") else None
        d = n / R + .2
        full = read(base / m["src"], 0, None, af=af)
        thin = read(base / m["src"], 0, None, af=",".join(x for x in (af, "highpass=f=240", "highpass=f=240") if x))
        q = min(len(full), len(thin))
        full, thin = (join(x[:q], m.get("arrange") or [[m.get("in", 0), q / R]]) for x in (full, thin))
        while len(full) < d * R:                                # 不够长就从头接一次，接口淡一下
            full, thin = np.concatenate([full, full]), np.concatenate([thin, thin])
        full, thin = (x * 10 ** ((-16 - loud(x)) / 20) for x in (full, thin))      # 两种音乐都先调到跟人声一样响，下面的 db 就是「比人声小多少」
        g = np.zeros(n, np.float32)
        for s in p["shots"]:
            a, b = int(s["_t"] * R), int((s["_t"] + s["_n"] / p["fps"]) * R)
            g[a:b] = float(s.get("hype", 0))
        busy = sorted((placed(p, v, x), placed(p, v, x) + len(x) / R) for v, x in said)      # 有人讲话的地方；两句隔不到半秒当成一句，不会一上一下
        talk = np.zeros(n, np.float32)
        for i, (a, b) in enumerate(busy):
            if i + 1 < len(busy) and busy[i + 1][0] - b < .5:
                b = busy[i + 1][0]
            talk[max(0, int((a - .06) * R)):int((b + .06) * R)] = 1
        k = int(.10 * R)
        ease = lambda z: np.convolve(np.pad(z, (k // 2, k - k // 2 - 1), "edge"), np.ones(k) / k, "valid")[:n, None]
        g, talk = ease(g), ease(talk)
        over = 10 ** (m.get("db_over", -7) / 20)                 # hype 里有人讲话：整首退 7 分贝，低音鼓留着
        bus["music"] = full[:n] * g * (1 - talk * (1 - over)) * 10 ** (m.get("db_hype", 0) / 20) + thin[:n] * (1 - g) * 10 ** (m.get("db_talk", -13) / 20)
        hyped = g[:, 0] > .6
        f = int(m.get("fade", .8) * R)
        bus["music"][-f:] *= np.linspace(1, 0, f)[:, None]
        f = int(m.get("fade_in", 0) * R)
        bus["music"][:f] *= np.linspace(0, 1, f)[:, None]
    own = pathlib.Path(__file__).resolve().parents[2] / "video-craft/remotion/public/sfx"          # 没写 sfx_dir 就用 video-craft 自带的
    bank, log = Bank(base / pathlib.Path(S["sfx_dir"]).expanduser() if S.get("sfx_dir") else own), []
    for t, role, db in (events(p) if S.get("auto", True) else []):
        x, on, key = bank.get(role)
        add("sfx", x, t - on / R, LEVEL[role] + db + S.get("sfx_db", 0))
        log.append((t, role, key.split("/")[-1]))
    for a, b in (swells(p) if S.get("auto", True) else []):
        add("sfx", rumble(b - a), a, -17 + S.get("sfx_db", 0))
    for e in S.get("sfx", []):
        t = when(p, e["at"])
        x, on, key = bank.load(str(base / e["src"]), "hit") if "src" in e else bank.get(e["role"])
        add("sfx", x, t - on / R, e.get("db", LEVEL.get(e.get("role"), -14)))
        log.append((t, e.get("role", "手放"), key.split("/")[-1]))
    note = ""
    if music and m and said:                                     # 讲话的时候，音乐比人声小多少（照耳朵听到的响度量，不是照波形）
        on = np.zeros(n, bool)
        for a, b in busy:
            on[max(0, int(a * R)):int(b * R)] = True
        gap = lambda z: loud(bus["voice"][z]) - loud(bus["music"][z]) if z.sum() > R else None
        a, b = gap(on & ~hyped), gap(on & hyped)
        note = (f"平常讲话的时候音乐比人声小 {a:.0f} dB（11–16 刚好：小过 11 听不清讲什么，大过 16 没有气氛。改 db_talk，预设 -13）" if a is not None else "") + (f"；hype 里讲话小 {b:.0f} dB（4–9 刚好：鼓要听得到。改 db_over，预设 -7）" if b is not None else "")
        print(note)
    y = bus["voice"] + bus["music"] + bus["sfx"]
    y *= 10 ** ((S.get("lufs", -14.5) - loud(y)) / 20)
    env = np.abs(y).max(1)                                      # 简单限幅：尖的地方压下来，不破音
    k = int(.004 * R)
    env = np.max(np.lib.stride_tricks.sliding_window_view(np.pad(env, (k, k), "edge"), 2 * k + 1), 1)
    y *= np.minimum(1, .84 / np.maximum(env, 1e-6))[:, None]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(R), "-ac", "2", "-i", "-", "-c:a", "pcm_s16le", str(out)], input=y.astype(np.float32).tobytes(), check=True)
    (pathlib.Path(out).with_suffix(".txt")).write_text((note + "\n" if note else "") + "人声每个档案调了几分贝：" + "，".join(f"{k} {v:+.1f}" for k, v in sorted(even.items())) + "\n" + "\n".join(f"{t:6.2f}  {r:8s} {f}" for t, r, f in sorted(log)), encoding="utf-8")
    return out
