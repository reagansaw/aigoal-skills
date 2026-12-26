"""整支片的声音：人声 + 音乐 + 音效，混成一条 wav。给 film.py 用。
规矩：转场的「呼」最响那一刻在切点前面一点点，切到的时候刚好收完；字一出现同一格就响；讲话的段落音乐退下去、拿掉低音。写了 hype 的镜头鼓全开，有人讲话只退 7 分贝、低音鼓留着，观众才感觉得到卡点。
大小声照耳朵听到的算：每一声先量它最响的那 0.1 秒，再调到「比人声小几分贝」（下面的 LEVEL）。参考片的转场只比人声小 0–5，跟着安静一下，所以很有力。
音效先用你给的 sfx_dir（例如剪映的 lg-*.mp3），没写就用 video-craft 自带的，都没有才用这里合成的。"""
import json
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
    # 照参考片量出来、自己合成的（档名用 suck.、zap.…… 开头，放进 sfx_dir 就会用你的）
    "suck": ["suck."], "zap": ["zap."], "glow": ["glow."], "blip": ["blip."], "puff": ["puff."], "card": ["card."], "knock": ["knock."], "sweep": ["sweep."], "swell": ["swell."],
}
ONSET = {"boom", "hit", "type", "pop", "tick", "ding", "flash", "build", "scan", "shine", "glitch", "land", "punch", "deep", "neon", "tap", "zap", "glow", "blip", "puff", "knock"}      # 一开始就响的；其他的是「呼」一声，对准最响那一刻
VOICE = -9.6                                                                                              # 人声调到 −16 LUFS 以后，讲话响的那 0.1 秒大约在这里
# 比人声小几分贝。转场、砸下来最大；字中间；一点点的嘟、嗒最小
LEVEL = {"suck": -1, "boom": -2, "spin": -4, "whoosh": -5, "zoom": -5, "whoosh2": -6, "fly": -6, "card": -6, "hit": -7, "punch": -7, "deep": -7, "land": -8, "swipe": -8, "flash": -8, "puff": -8, "rise": -8, "swell": -9, "slide": -10, "swish": -10, "build": -10, "glow": -11,
         "glitch": -12, "ding": -13, "scan": -14, "shine": -14, "air": -14, "sweep": -14, "zap": -14, "neon": -15, "knock": -15, "pop": -18, "blip": -19, "tap": -22, "type": -22, "tick": -25}
EARLY = {"whoosh": .085, "whoosh2": .085, "spin": .085, "zoom": .085, "swipe": .06, "flash": .03}         # 转场：最响那一刻在切点前几秒
BODY = {"whoosh", "whoosh2", "spin", "zoom", "fly", "swipe", "slide", "card"}                             # 「呼」底下要垫一层低音，不然很虚
FREE = ("tick", "glitch", "rise", "air", "tap", "blip", "puff", "knock", "zap", "sweep", "shine", "swell")                                                          # 垫在旁边的，跟重的那一声一起响，不算太挤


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


def heard(x):
    """耳朵听到多大声：最响的那 0.1 秒（K 加权：低音打折、高音加一点），分贝。"""
    x = x.mean(1) if x.ndim > 1 else x
    n = len(x) + R // 5
    f = np.fft.rfftfreq(n, 1 / R)
    q = (f / 38.1) ** 2
    w = np.minimum(q / np.sqrt((1 - q) ** 2 + 4 * q + 1e-9), 1.2) * 10 ** (.2 / (1 + (1500 / np.maximum(f, 1)) ** 4))
    c = np.cumsum(np.concatenate([[0.], np.fft.irfft(np.fft.rfft(x, n) * w, n) ** 2]))
    return 10 * np.log10((c[R // 10:] - c[:-(R // 10)]).max() / (R // 10) + 1e-12)


def band(n, lo, hi, seed=1):
    """只有 lo 到 hi 赫兹的风声，两边慢慢收。"""
    f = np.fft.rfftfreq(n, 1 / R)
    k = 1 / (1 + (lo / np.maximum(f, 1)) ** 6) / (1 + (f / hi) ** 6)
    x = np.fft.irfft(np.fft.rfft(np.random.default_rng(seed).normal(0, 1, n)) * k, n)
    return x / (np.abs(x).max() + 1e-9)


def made(role, i=0):
    """照参考片的频谱做的声音。i = 第几次用：小字的嘟、家具落地每次音高不一样，不会像机器。"""
    T = lambda d: np.arange(int(d * R)) / R
    if role == "suck":                                            # 人不见：低音和风一起涨上来，不见那一刻整个断掉
        d = .62
        t = T(d)
        u = t / d
        low = band(len(t), 45, 230, 3) + .8 * np.sin(2 * np.pi * np.cumsum(np.interp(u, [0, 1], [48, 128])) / R)
        a, b, c = band(len(t), 500, 1500, 5), band(len(t), 1500, 5000, 6), band(len(t), 4000, 11000, 7)
        x = low * u ** 1.7 + 1.0 * (a * (1 - u) + b * u) * u ** 2.4 + .65 * c * u ** 4
        x *= np.minimum(1, (d - t) / .004)
    elif role == "zap":                                           # 灯管接触不好：跟画面一样，亮两下、灭、再亮
        t = T(.46)
        gate = np.zeros(len(t))
        for a, b, g in ((0, .034, 1.), (.067, .100, .9), (.167, .20, .5), (.215, .25, .45), (.268, .46, .30)):
            m = (t >= a) & (t < b)
            q = t[m] - a
            gate[m] = g * np.minimum(1, q / .0015) * np.minimum(1, (b - a - q) / .003) * (.55 + .45 * (np.sin(2 * np.pi * 66 * q) > 0)) * np.exp(-q / (.12 if a > .26 else 9))
        x = (.75 * np.sin(2 * np.pi * 8900 * t) * (1 + .5 * np.sin(2 * np.pi * 100 * t)) + .8 * band(len(t), 5200, 11000, 4) + .24 * np.sin(2 * np.pi * 1040 * t) + .07 * np.sign(np.sin(2 * np.pi * 100 * t))) * gate
    elif role == "glow":                                          # 大字点亮：「嗡」一声通电，上面一点亮亮的，慢慢退
        t = T(.75)
        hum = sum(g * np.sin(2 * np.pi * f * t) for f, g in ((98, 1.), (196, .7), (294, .35), (588, .18)))
        x = hum * np.exp(-t / .20) * np.minimum(1, t / .012) + .55 * band(len(t), 2600, 8000, 8) * np.exp(-t / .07) * np.minimum(1, t / .004) + .12 * np.sin(2 * np.pi * 1568 * t) * np.exp(-t / .22)
    elif role == "blip":                                          # 胸前换小字：18 毫秒，一个音
        t = T(.026)
        x = np.sin(2 * np.pi * (1480, 1660, 1860, 1660)[i % 4] * t) * np.minimum(1, t / .0015) * np.exp(-np.maximum(0, t - .012) / .004)
    elif role == "puff":                                          # 家具落地：闷闷的一下，带一点风
        t = T(.26)
        f0 = (92, 108, 82, 120, 98)[i % 5]
        x = np.sin(2 * np.pi * np.cumsum(f0 * (.58 + .42 * np.exp(-t / .045))) / R) * np.exp(-t / .060) + .42 * band(len(t), 240, 1100, 9 + i % 5) * np.exp(-t / .034) + .14 * band(len(t), 2000, 6000, 20 + i % 5) * np.exp(-t / .020)
        x *= np.minimum(1, t / .003)
    elif role == "card":                                          # 卡片飞进来：先一口气，再「呼」
        t = T(.46)
        x = .30 * band(len(t), 1800, 5200, 11) * np.exp(-((t - .10) / .055) ** 2) + band(len(t), 420, 4200, 12) * np.exp(-((t - .29) / .062) ** 2)
    elif role == "knock":                                         # 针插下去：木头敲一下
        t = T(.09)
        f = (610, 680, 560, 740)[i % 4]
        x = np.sin(2 * np.pi * f * t) * np.exp(-t / .011) + .7 * np.sin(2 * np.pi * f * .5 * t) * np.exp(-t / .015) + .4 * band(len(t), 250, 1600, 13) * np.exp(-t / .005)
        x *= np.minimum(1, t / .0008)
    elif role == "swell":                                         # 转场前那一口气：风从低扫到高（900 → 11000 赫兹），最后 0.4 秒低音涌上来，最响刚好在切的那一格
        pk, d = 1.0, 1.10
        t = T(d)
        u = np.clip(t / pk, 0, 1)
        c = 900 * (11000 / 900) ** u
        cs = np.geomspace(900, 11000, 10)
        x = sum(band(len(t), q * .80, q * 1.25, 40 + k) * np.exp(-.5 * (np.log(c / q) / .22) ** 2) for k, q in enumerate(cs)) * u ** 2.4
        x += 1.5 * band(len(t), 42, 150, 51) * np.clip((t - pk + .42) / .42, 0, 1) ** 1.7
        x *= np.where(t > pk, np.exp(-np.maximum(0, t - pk) / .022), 1.)
    elif role == "sweep":                                         # 数字一个一个跑出来：一条从高滑到低的风
        d = .42
        t = T(d)
        u = t / d
        ks = [band(len(t), c * .82, c * 1.2, 30 + k) for k, c in enumerate((8000, 7000, 6000, 5000))]
        x = sum(k * np.clip(1 - np.abs(u * 3 - j), 0, 1) for j, k in enumerate(ks)) * np.minimum(1, t / .03) * np.minimum(1, (d - t) / .08)
    else:
        return None
    x = x / np.abs(x).max()
    return np.stack([x, x], 1).astype(np.float32)


def low(d=.34, peak=.24, seed=2):
    """垫在「呼」底下的低音：涨上来，最响那一刻以后很快收掉。手机喇叭放不出太低的，所以 180 赫兹那边也有一点。"""
    t = np.arange(int(d * R)) / R
    e = np.where(t < peak, np.clip(t / peak, 0, 1) ** 1.8, np.exp(-np.maximum(0, t - peak) / .032))
    x = (band(len(t), 45, 130, seed) + .75 * band(len(t), 120, 300, seed + 1)) * e * np.minimum(1, (d - t) / .01)
    x = x / np.abs(x).max()
    return np.stack([x, x], 1).astype(np.float32), int(peak * R)


def sub(x, on):
    """砸下来那一声如果没有低音（有些音效档只有中间），补一个往下掉的低音鼓。"""
    X = np.abs(np.fft.rfft(x[on:on + R // 5].mean(1), R // 5)) ** 2
    f = np.fft.rfftfreq(R // 5, 1 / R)
    if X[(f > 35) & (f < 160)].sum() > .25 * X.sum():
        return x
    t = np.arange(int(.62 * R)) / R
    y = np.sin(2 * np.pi * np.cumsum(46 + 74 * np.exp(-t / .055)) / R) * np.exp(-t / .17) * np.minimum(1, t / .002)
    out = np.zeros((max(len(x), on + len(y)), 2), np.float32)
    out[:len(x)] += x * 10 ** ((-3 - heard(x)) / 20)
    out[on:on + len(y)] += (y * 10 ** ((-1.5 - heard(y)) / 20))[:, None]
    return out


def synth(role, i=0):
    """没有音效档时自己做一个。"""
    if (x := made(role, i)) is not None:
        return x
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
        q = pathlib.Path(folder).expanduser() / "roles.json" if folder else None      # 文件夹里有这张表，就照表挑：{"whoosh": ["档名", "档名"], …}
        s.roles = json.loads(q.read_text(encoding="utf-8")) if q and q.exists() else {}

    def get(s, role):
        c = [f for k in ROLES[role] for f in s.files if f.name.startswith(k) and f.suffix.lower() in (".mp3", ".wav", ".m4a")]
        c = [f for k in s.roles.get(role, []) for f in s.files if f.name == k] or c
        i = s.turn.get(role, 0)
        s.turn[role] = i + 1
        if not c:
            return s.load(f"synth:{role}:{i % 20 if role in ('blip', 'puff', 'knock') else 0}", role)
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
        """(声音, 对准画面的那一刻在第几个取样, 哪个档)。声音已经调到耳朵听起来一样大（最响 0.1 秒 = 0 分贝）。"""
        if (key, role) not in s.mem:
            x = synth(role, int(key.split(":")[2])) if key.startswith("synth:") else read(key, d=3)
            if key.startswith("synth:") and role != "suck":       # 尾巴淡掉，不会「嗒」一声
                f = min(len(x) // 3, int(.012 * R))
                x[-f:] *= np.linspace(1, 0, f)[:, None]
            e = np.sqrt(np.convolve((x ** 2).mean(1), np.ones(480) / 480, "same"))
            pk = e.max() + 1e-9
            on = int(np.argmax(e > pk * .22)) if role in ONSET else len(x) - int(.030 * R) if role == "suck" else int(np.argmax(e))
            if role in BODY:                                      # 垫低音：两层最响的地方对齐，低音那层小 3 分贝
                b, k = low()
                n = max(on, k)
                y = np.zeros((n + max(len(x) - on, len(b) - k), 2), np.float32)
                y[n - on:n - on + len(x)] += x * 10 ** (-heard(x) / 20)
                y[n - k:n - k + len(b)] += b * 10 ** ((-3 - heard(b)) / 20)
                x, on = y, n
            elif role == "boom":
                x = sub(x, on)
            s.mem[key, role] = (x * 10 ** (-heard(x) / 20), on, key)
        return s.mem[key, role]


def events(p):
    """从镜头和字自动列出该响的地方：(秒, 用途, 额外分贝)。"""
    from effects import name_of
    from film import SOUND_OF
    from type_styles import LAYOUT as STYLED, landed
    ev = []
    for t, w in landed(p):                                        # 字款自己配的：落地一声，前面垫一口气
        ev += [(t, "zap" if a == "sfx" and w.get("in") == "flicker" else w[a], 0) for a in ("sfx", "lead") if w.get(a)]
        if w.get("in") == "type" and w.get("sfx") and w.get("t"):         # 一个一个打出来的字：每个字母一声小小的嗒，上面一条往下滑的风
            n, g = sum(c not in " ,." for c in w["t"]), float(w.get("gap", .045))
            a = t - w["land"] + w["at"]
            ev += [(a, "sweep", 0)] + [(a + k * g, "tick", 0) for k in range(0, n, max(1, round(.055 / g)))]
        if w.get("blow"):                                         # 画面白掉那一下
            ev.append((t, "flash", 0))
    def tick(a, q):
        n = max(3, int(q.get("sec", 1.) / .07))
        return [(a + q.get("sec", 1.) * (.12 + .76 * k / n), "tick", -3) for k in range(n)] + [(a + q.get("sec", 1.) * .9, "ding", 0)]
    for i, s in enumerate(p["shots"]):
        t = s["_t"]
        kind = name_of(s.get("cut", "cut"))
        if i and kind in SOUND_OF and not s.get("mute"):
            r = SOUND_OF[kind]
            ev += [(t, "rise", 0)] if kind == "slam" else [(t - (.0 if kind == "pillar" else EARLY.get(r, 0)), r, 0)]
            if kind in ("appear", "swap"):                        # 人闪进来：跟着白影闪两下，底下一声短的「呼」
                ev.append((t - .02, "whoosh2", -3))
        elif i and kind == "cut" and s.get("light") and not s.get("mute"):
            ev.append((t - EARLY["flash"], "flash", 0))
        if s.get("furnish") and not s.get("mute"):                # 家具一件一件落地
            from furnish import landings
            last = -1.
            for a, _, size in sorted(landings(p, s)):
                if a - last >= .055:
                    ev.append((t + a, "puff", round(min(0., 7 * np.log10(max(size, .004) / .12)), 1)))
                    last = a
            ev += [(t + float(g[1]), "boom", -3) for g in s["furnish"].get("then", [])]
        if i and s.get("swell"):                                  # 换大段落以前：一条往上扫的风 + 低音涌上来，落在切的那一刻。写数字就是大小声再加减几分贝
            ev.append((t, "swell", 0 if s["swell"] is True else float(s["swell"])))
        if hushed(s) and s["_n"] / p["fps"] >= .4 and i + 1 < len(p["shots"]) and not s.get("mute"):   # 安静完，下一个画面一到就要有力
            e = t + s["_n"] / p["fps"]
            if not any(abs(h["t"] - e) < .2 for h in p["_hits"]):
                ev.append((e + .01, "land", 1))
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
    air = lambda r: r in BODY or r in ("suck", "rise", "flash")
    for e in ev:                                                # 太挤的拿掉，留呼吸。「呼」跟「砸」不算挤：呼一声到切点收掉，砸那一下接上去
        near = [o for o in out[-8:] if o[1] not in FREE and air(o[1]) == air(e[1])]
        if near and e[1] not in FREE and e[0] - near[-1][0] < .16:
            if LEVEL[e[1]] > LEVEL[near[-1][1]] + 1:              # 同一刻两个声音：留重的那个
                out[out.index(near[-1])] = e
            continue
        out.append(e)
    return out


def hushed(s):
    """这个镜头音乐要不要停掉（0–1）。人刚闪走的空镜预设会停，底下留最后那个和弦；写 "hush": 0 就不停，"hush": "dead" 就连那个和弦都不要。"""
    h = s.get("hush", s.get("cut") == "vanish")
    return 1. if h == "dead" else float(h)


def hang(x, d):
    """歌停了，最后那个和弦还挂着：拿停之前那半秒，去掉鼓，拉成一个长音。人闪走以后空房间那半秒，参考片底下就有这一层（比讲话小 5 分贝左右），全静听起来像档案坏掉。"""
    N, n = 8192, int(d * R)
    if len(x) < R or np.abs(x).max() < 1e-4:
        return np.zeros((n, 2), np.float32)
    w, f = np.hanning(N)[:, None], np.fft.rfftfreq(N, 1 / R)[:, None]
    best, M = 0., None
    for z in range(len(x), max(len(x) - 4 * R, R // 2) - 1, -R // 4):          # 往回找四秒，挑音最清楚的那一小段（刚好碰到鼓花、沙沙声就没有和弦）
        m = np.median([np.abs(np.fft.rfft(x[i:i + N] * w, axis=0)) for i in range(z - R // 2, z - N, 2048)], 0)       # 取中间值：鼓只响一下，会被拿掉，留着的音留下来
        floor = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(m, ((20, 20), (0, 0)), "edge"), 41, axis=0), -1)
        q = m * (m > 2.4 * floor)                                             # 只要一根一根的音，沙沙声不要
        band = (f[:, 0] > 130) & (f[:, 0] < 2200)
        k = float(q[band].sum() / (m[band].sum() + 1e-9)) * (1 - .04 * (len(x) - z) / R)
        if k > best:
            best, M = k, q + .05 * m
    M = M * np.clip((f - 150) / 90, 0, 1) / (1 + (f / 2200) ** 2)
    g, y = np.random.default_rng(11), np.zeros((n + 2 * N, 2))
    for i in range(0, n + N, N // 4):
        a = g.uniform(0, 2 * np.pi, (len(f), 1)) + g.uniform(-.5, .5, (len(f), 2))             # 左右差一点点，才有空间
        y[i:i + N] += np.fft.irfft(M * np.exp(1j * a), N, axis=0) * w
    y = y[N // 2:N // 2 + n]
    return (y / (np.sqrt((y ** 2).mean()) + 1e-9)).astype(np.float32)


def rest_of(x, d):
    """音乐突然停：最后那一下在空间里回响，一路收掉。参考片停的那半秒不是全静，是小 7 分贝左右再一路掉下去。"""
    n, k = int(d * R), int(.25 * R)
    x = x[-k:]
    if len(x) < k or np.abs(x).max() < 1e-4:
        return np.zeros((n, 2), np.float32)
    t = np.arange(n + k) / R
    ir = np.random.default_rng(5).normal(0, 1, (n + k, 2)) * np.exp(-t / .11)[:, None]
    N = 1 << int(np.ceil(np.log2(2 * k + n)))
    y = np.fft.irfft(np.fft.rfft(x, N, axis=0) * np.fft.rfft(ir, N, axis=0), N, axis=0)[k:k + n]
    a, b = (np.sqrt((v ** 2).mean()) + 1e-9 for v in (x[-int(.12 * R):], y[:int(.06 * R)]))
    return (y * a / b * 10 ** (-7 / 20)).astype(np.float32)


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


def closes(x):
    """真正讲完是第几秒（后面那一点静的不算）。"""
    on = np.flatnonzero(hear(x) > -18)
    return (on[-1] + 1) / 100 if len(on) else 0.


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
    row = sorted((placed(p, v, x) + opens(x), placed(p, v, x) + closes(x), say(v)) for v, x in said)
    for a, b in zip(row, row[1:]):
        if b[0] < a[1] - .03:
            print(f"△ 两句叠在一起 {a[1] - b[0]:.2f} 秒：「{a[2]}」还没讲完，「{b[2]}」就开始了（{b[0]:.2f} 秒）")


def crack(x):
    """响指、拍手那种又尖又短的一声，在第几秒响起来（没有就 None）：高音突然比前面 80 毫秒大十倍以上，30 毫秒后就剩不到三成。讲话的开头会一直响下去，不算。"""
    k = int(.004 * R)
    y = np.diff(x.mean(1) if x.ndim > 1 else x, prepend=0)
    y = np.sqrt((y[:len(y) // k * k].reshape(-1, k) ** 2).mean(1))
    before = np.array([y[max(0, i - 20):i].max() if i >= 5 else 9. for i in range(len(y))])
    after = np.array([y[i + 8:i + 25].mean() if i + 12 < len(y) else 9. for i in range(len(y))])
    good = np.flatnonzero((y > 10 * before) & (y > .012) & (after < .3 * y))
    return float(good[np.argmax(y[good])]) * k / R if len(good) else None


def snapped(p, i):
    """人弹指不见（cut: vanish）：上一个镜头的素材里，手指弹开那一声在第几秒。旁白通常刚好收在弹指以前，真的响指会被一起剪掉。
    给回 (素材, 素材第几秒响, 应该在片子第几秒响)；素材没有声音、没有弹指就是 None。"""
    s, a = p["shots"][i], p["shots"][i - 1]
    if not i or s.get("cut") != "vanish" or not a.get("src") or pathlib.Path(a["src"]).suffix.lower() not in (".mp4", ".mov", ".m4v"):
        return None
    end = a["map"][-1][1] if "map" in a else a.get("in", 0) + float(a.get("span", a["_n"] / p["fps"]))
    head = max(0., end - .22)
    try:
        at = crack(read(p["_base"] / a["src"], head, .40))
    except (Lost, OSError):                                      # 素材没有声音、档案不在
        return None
    return at and (a["src"], head + at, s["_t"] + max(-.04, min(.04, head + at - end)))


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
    quiet = np.ones(n, np.float32)
    for s in p["shots"]:                                         # hush：这个镜头没有音乐；stop：切走以前最后几秒停一下，下一刀才有力
        a, b = s["_t"], s["_t"] + s["_n"] / p["fps"]
        for x, y, h in ((a, b, hushed(s)), (b - float(s.get("stop", 0)), b, 1. if s.get("stop") else 0.)):
            if h:
                quiet[int(max(0, x) * R):int(y * R)] *= 1 - h
    q = int(.012 * R)
    quiet = np.convolve(np.pad(quiet, (q // 2, q - q // 2 - 1), "edge"), np.ones(q) / q, "valid")[:n, None]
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
        ring = [(b - float(s["stop"]), rest_of(bus["music"][:int((b - float(s["stop"])) * R)], float(s["stop"]))) for s in p["shots"] if s.get("stop") for b in [s["_t"] + s["_n"] / p["fps"]]]
        bus["music"] *= quiet
        for t, y in ring:
            k = int(.01 * R)
            y *= (np.minimum(1, np.arange(len(y)) / k) * np.minimum(1, (len(y) - np.arange(len(y))) / k))[:, None]
            add("music", y, t)
        for s in p["shots"]:
            if hushed(s) and s.get("hush") != "dead" and s["_n"] / p["fps"] >= .4:      # 空镜太短，挂着的和弦响一下就断，听起来像慢半拍的一声闷响
                a, b = int(s["_t"] * R), min(n, int((s["_t"] + s["_n"] / p["fps"]) * R))
                y, k = hang(full[max(0, a - 5 * R):a], (b - a) / R), int(.02 * R)
                env = np.linspace(-6, -12, len(y))                # 比讲话小 6 分贝开始，慢慢收到小 12
                y *= (10 ** ((VOICE + env) / 20) * np.minimum(1, np.arange(len(y)) / k) * np.minimum(1, (len(y) - np.arange(len(y))) / (4 * k)))[:, None] * hushed(s)
                bus["music"][a:a + len(y)] += y
        hyped = g[:, 0] > .6
        f = int(m.get("fade", .8) * R)
        bus["music"][-f:] *= np.linspace(1, 0, f)[:, None]
        f = int(m.get("fade_in", 0) * R)
        bus["music"][:f] *= np.linspace(0, 1, f)[:, None]
    own = pathlib.Path(__file__).resolve().parents[2] / "video-craft/remotion/public/sfx"          # 没写 sfx_dir：自己有放 assets/sfx-private 就用那一包，没有就用 video-craft 自带的
    mine = pathlib.Path(__file__).resolve().parents[1] / "assets/sfx-private"
    own = mine if (mine / "roles.json").exists() else own
    bank, log = Bank(base / pathlib.Path(S["sfx_dir"]).expanduser() if S.get("sfx_dir") else own), []
    spoken = [(placed(p, v, x) + opens(x), placed(p, v, x) + closes(x)) for v, x in said]
    for t, role, db in (events(p) if S.get("auto", True) else []):
        x, on, key = bank.get(role)
        over_ = role in BODY | {"boom", "hit", "punch", "deep", "land"} and any(a - .02 < t < b - .03 for a, b in spoken)      # 正在讲话：小 4 分贝，不要盖掉那个字
        add("sfx", x, t - on / R, VOICE + LEVEL[role] + db - 4 * over_ + S.get("sfx_db", 0))
        log.append((t, role, key.split("/")[-1]))
    for a, b in (swells(p) if S.get("auto", True) else []):
        add("sfx", rumble(b - a), a, -17 + S.get("sfx_db", 0))
    for i, s in enumerate(p["shots"]):                           # 人弹指不见：把素材里真的那一声放回来，对准弹开那一格
        got = snapped(p, i) if s.get("snap", True) else None
        if got and not any(abs(when(p, e["at"]) - got[2]) < .05 for e in S.get("sfx", [])) and not any(v["src"] == got[0] and v.get("in", 0) <= got[1] and v.get("to", 1e9) > got[1] + .03 for v, _ in said):      # 旁白已经带着这一声就不要两次
            x = read(base / got[0], max(0., got[1] - .008), .60)
            x *= np.minimum(1, np.arange(len(x)) / (.004 * R))[:, None] * np.clip((len(x) / R - np.arange(len(x)) / R) / .30, 0, 1)[:, None]
            add("sfx", x / (np.abs(x).max() + 1e-9), got[2] - min(got[1], .008), float(s.get("snap_db", -3)))
            log.append((got[2], "响指", got[0].split("/")[-1]))
    for e in S.get("sfx", []):
        t = when(p, e["at"])
        x, on, key = bank.load(str(base / e["src"] if (base / e["src"]).exists() or not (mine / e["src"]).exists() else mine / e["src"]), "hit") if "src" in e else bank.get(e["role"])
        if "db" in e:                                             # 自己定死的：这一声最高到几分贝（照波形）。以前排好的片子重新出，大小才不会变
            x, db = x / (np.abs(x).max() + 1e-9), e["db"]
        else:                                                    # 不写就照 LEVEL，gain = 比它再大几分贝
            db = VOICE + LEVEL.get(e.get("role"), -8) + e.get("gain", 0)
        add("sfx", x, t - on / R, db)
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
