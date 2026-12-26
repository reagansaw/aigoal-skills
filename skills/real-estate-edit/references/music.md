# 配乐和音效

**配乐一律用 Suno，就是 studio.aigoal.ai 里面的 AI Music。** 不用另外开 Suno 户口，跟做图、做影片用同一份点数。每做一次出两个版本（2026-12 是 0.37 点）。

参考片的歌只学它的拍子、什么时候停、什么时候打下来，不要扒下来用。每一支片都做一首新的。

## 六种味道，照参考片量出来的

先挑字款（[type-styles.md](type-styles.md)），歌跟着字款走。

| 名字 | 听起来 | 拍子 | 从哪几支参考片量的（括号里是拍子） | 配哪一款字 | 什么片 |
|---|---|---|---|---|---|
| **酷** | 慢半拍的 trap，长低音，很多空位 | 140（听起来像 70） | [DgXXsOJRs8c](https://www.instagram.com/reel/DgXXsOJRs8c/)（140）、[DfzaFE1xv02](https://www.instagram.com/reel/DfzaFE1xv02/)（140）、[DdGs8HcRd6j](https://www.instagram.com/reel/DdGs8HcRd6j/)（131）、[DYA3T5jysDC](https://www.instagram.com/reel/DYA3T5jysDC/)（150） | 留白、细重、空心、窄高 | 主持人走路带看、新盘 |
| **优雅** | 六十年代意大利度假片，木吉他、低音大提琴 | 100 | [Dezo4IxqPRi](https://www.instagram.com/reel/Dezo4IxqPRi/)（100）、[DhOTKjWh9pu](https://www.instagram.com/reel/DhOTKjWh9pu/)（118） | 海报、老电影、换体 | 豪宅、别墅、慢慢看 |
| **高级** | 很安静的 house，钢琴加圆圆的低音 | 121 | [DYwset0R5kP](https://www.instagram.com/reel/DYwset0R5kP/)（121）、[DafOg8QTaAL](https://www.instagram.com/reel/DafOg8QTaAL/)（126） | 留白、换体、海报 | 讲话多、个人品牌 |
| **电影** | 电影预告那种低音，像关上一扇厚门 | 157（像 78） | [DVrNL3Mkf_S](https://www.instagram.com/reel/DVrNL3Mkf_S/)（157） | 细重、窄高 | 整支都是运镜，几乎没有讲话 |
| **停顿** | 每一两小节整首停一下，再砸回来 | 114 | [DcZonrtuORg](https://www.instagram.com/reel/DcZonrtuORg/)（114，没有字，全靠停顿换镜头） | 窄高 | 设施一站一站跳 |
| **hype** | 一路顶上去的 house | 126 | [DWyR6r_k-nK](https://www.instagram.com/reel/DWyR6r_k-nK/)（127）、[DgpYLI-RCwA](https://www.instagram.com/reel/DgpYLI-RCwA/)（132） | 空心、窄高、热闹款 | 起楼、倒数、开卖 |

用户没有讲要哪一种：讲话多的用「高级」，主持人走路的用「酷」，豪宅用「优雅」。拿不定就两款都出，花 0.74 点，听了再选，比排完片才换便宜很多。

## 怎样叫

```bash
S="<本技能目录>/scripts/studio_property.py"
python3 "$S" music 素材单.json                    # 列出六款
python3 "$S" music 素材单.json 酷 高级             # 报点数，印出要贴给 Suno 的那段话，不扣点
python3 "$S" music 素材单.json 酷 高级 --go        # 真的出，一款两个版本
python3 "$S" music 放歌的文件夹 优雅 --go          # 没有素材单也可以
```

- 照 `--go` 的规矩：先讲几点，用户叫跑才跑。断线了用同一句再跑，会接回同一首，不会扣两次。
- 用户想自己在网页做：打开 studio.aigoal.ai 的 AI Music，选没有人声（instrumental），把第二句印出来那段话贴进去。
- 要自己写一款，素材单里放 `"music": {"style": "…", "duration": 60}`。

### 自己写的时候，写这五样

1. **哪一种音乐**，加一个画面：`quiet luxury deep house, golden hour`。
2. **拍子写数字**，慢半拍的写两次：`140 BPM felt as 70`。出来的误差大约 2 拍。
3. **最多五样乐器**，写得出它的样子：`round warm sub bass`、`one hard dry snare`。
4. **结构照次序写**：前面几小节安静、哪里整个打下来、哪里停一拍、最后怎样结束。
5. **不要什么**：没有人声、不要淡出、最后一下要收得干净。

它会照味道，拍子差一点点，**不一定照秒数**。实测「优雅」叫它前四秒几乎不要有声音，它一开口就有鼓；「高级」叫 60 秒，出来 32 秒和 42 秒。所以每一首都要量过才排镜头。

## 出来以后先量，再排镜头

```bash
python3 "<本技能目录>/scripts/beat.py" 配乐-酷-1.mp3 --bpm 140
```

- 叫 Suno 做几拍，就写 `--bpm` 几拍，它会在那附近找真正的拍子。不写它也会自己分（以前慢半拍的歌会认成三分之二的速度，140 认成 93，已经修好）。
- **拍子跟大鼓、小鼓，不跟镲。** 镲很亮、很多歌打在半拍上，跟着它剪，每一刀都早半拍，看的人讲不出哪里怪，就是觉得没有卡到。脚本现在只认大鼓和小鼓。换了歌、换了接法，一定再跑一次 `check_film.py`：它会讲「整支片跟鼓错开了几毫秒」，照它写的加减就对。
- **`plan.json` 的 `bpm` 写量出来的那个数字，不是你叫的那个。** 叫 126 交来 130，试过。照 126 排，头几刀还对，十秒以后每一刀都不在鼓上。`check_film.py` 会拿歌里真正的鼓来对，差太多会讲。
- 记三样：第一下鼓在第几秒、在哪里整个打下来、哪里停。两个版本挑**第一次打下来在 3–6 秒**的那个，开场才不会拖。
- 停下来那几秒最值钱，放全片最重要那一句话，或者开门、灯亮之前那一格。
- 不够长，用 `arrange` 照小节线接，写法在 [cuts.md](cuts.md)。

## 声音怎样跟画面走

参考片量到的，照着写：

| 时候 | 音乐 | 怎样写 |
|---|---|---|
| 有人讲话 | 压低 12–18 dB，低音拿掉 | 不用写，预设 −13 |
| 讲完那一句 | 马上整个打回来，跟换镜头同一格 | 下一个镜头写 `"hype": 1` |
| 主持人最重要那一句 | 音乐整个停 | 排在歌本来就停的那几拍 |
| 开门、灯亮、穿过大门 | 先静一秒，门打开那格打下来 | `arrange` 把停顿接到那个镜头前面 |
| 起楼、一路加速 | 声音一直往上爬 | 挑歌里有 riser 那一段 |
| 坐着讲（podcast） | 没有歌，只有重点句底下一层低音 | 见 [podcast-ip.md](podcast-ip.md) |

片子从头到尾一样大声，就没有哪里是大声了。

## 音效

### 换段落以前那一口气 `swell`

照 [DYwset0R5kP](https://www.instagram.com/reel/DYwset0R5kP/) 量的：切以前 1 秒，风从 900 赫兹扫到 11000 赫兹，越来越大；最后 0.4 秒低音涌上来；最响刚好落在切的那一格，一切就没有。镜头写 `"swell": true` 就有。

- 只给换大段落的刀：人讲完甩去项目名、掀开、去下一章。90 秒的片三四次。
- 前面要留半秒没有人讲话，才听得到它涌上来。
- 走着讲的片，字不要叮、不要啵。声音只给三样：东西出现（咚）、换段落（swell）、手的动作（响指、敲门）。


**每一个转场、每一组大字都要有一声**，脚本会自己配、自己对准，不用自己算。

### 参考片怎样放

量 [DeVp1cryAru](https://www.instagram.com/reel/DeVp1cryAru/)、[DZKYkHXyNix](https://www.instagram.com/reel/DZKYkHXyNix/)、[DfuLqjFS57Y](https://www.instagram.com/reel/DfuLqjFS57Y/)、[DafOg8QTaAL](https://www.instagram.com/reel/DafOg8QTaAL/)、[DNlQdltuLkz](https://www.instagram.com/reel/DNlQdltuLkz/) 的波形得来的，没有用耳朵听。

| 哪里 | 他们怎样放 | 脚本里叫 |
|---|---|---|
| 甩、冲过去 | 一声「呼」，**底下有低音，不是只有风**。最响那一刻在刀口前 0.08–0.1 秒，跟人声差不多响；刀后马上静下来，0.3–1 秒才回来 | `whoosh` `zoom` `spin` |
| 人不见 | 低音加风涨半秒，不见那一刻最响，鼓整个停，底下留一个长音 | `suck` |
| 项目名、天黑 | 很低的一拳 | `boom` `hit` |
| 照片卡飞来 / 针插下去 | 一小口气加低低的「呼」/ 很短的「叩」 | `card` `knock` |
| 家具落地 | 一件一声闷的「噗」，越大件越低 | `puff` |
| 会亮的字 | 低低的「嗡」；会闪的，跟着亮的那几格响 | `glow` `zap` |
| 小字一个一个出来 | 0.02 秒的「嘀」，每次高低不一样 | `blip` |
| 价钱一个一个数字打出来 | 一串很小的「嗒」，底下一道往上爬的声音 | `type` `sweep` |
| 最重那一刀以前 | 歌先收掉四分一秒，那一刀听起来更重 | 上一个镜头写 `"stop": 0.25` |

### 响多少

照「比人声小几 dB」配。**转场不够力、大字太吵，都是改这里**：

| | 小几 dB | 哪几种 |
|---|---|---|
| 最响 | 1–6 | suck、boom、spin、whoosh、zoom、fly、card |
| 中间 | 7–10 | hit、punch、deep、land、puff、swipe、flash、rise、slide、swish |
| 小 | 11–15 | glow、glitch、ding、scan、shine、air、sweep、zap、neon、knock |
| 很小 | 18–25 | pop、blip、tap、type、tick |

- 旁边有人讲话，转场自己再小 4 dB。所以最重的转场不要跟口播叠在一起，挪开 0.1–0.2 秒，力道就回来。
- 整批加减写 `"sfx_db": -3`。太吵就先减小字的声音，不要减转场。
- 以前剪好的片拿这一版再渲一次，画面照旧，有几下大字和转场会响 3–6 dB（以前太小声，又没有低音）。要跟以前一样就写 `"sfx_db": -5`。
- 大字一组是两声：前面一口气，落地那格一下。每一款字配哪一声，看 [type-styles.md](type-styles.md)「每组字都有音效」。

### 用自己的音效

- 有剪映的 `lg-` 音效文件夹，写 `"sound": {"sfx_dir": "…"}`，会照档名自己挑；没有就用脚本自己合成的，一样会响。
- 自己有买音效包：放进 `assets/sfx-private/`，加一张 `roles.json` 写每个用途用哪几个档（`{"whoosh": ["a.wav", "b.wav"], "land": ["c.wav"]}`）。没写 `sfx_dir` 就自动用这一包。买来的多数不准分享，这个文件夹不上 GitHub、不打包给别人。
- 音效要跟画面讲同一件事：讲到钱 → 收银机，讲到距离 → 拉尺，地图画线 → 滴答，数字在跑 → 数码声，开片 → 充电声。一支片每种用一次，普通换镜头只用风声。
- 要换掉某一种，把档案叫做 `suck.mp3`、`glow.mp3`、`blip.mp3`、`card.mp3`、`knock.mp3`、`puff.mp3`、`zap.mp3`、`sweep.mp3`，放进同一个文件夹。
- 自己加一声：`"sound": {"sfx": [{"at": ["镜头 id", 1.2], "role": "neon"}]}`，或者 `"src": "自己的音效.mp3"`。上面两张表里的名字都可以写。不写响度就照上面那张表；要大一点写 `"gain": 3`，小一点写 `"gain": -3`。想定死这一声最高到几 dB，写 `"db": -13`。
- 只有环境声也很贵：水声、鸟、脚步、开门。素材本身有声音就留着，比音乐小很多。

## 交片前

渲完会印出「讲话的时候音乐比人声小多少」，11–16 dB 刚好。`check_film.py` 会量全片响度（−14.5 LUFS 左右）、哪几组字没有音效。

**你听不见，只能量。** 一定跟用户讲清楚：拍子、大小声、有没有对准都量过了，好不好听要他自己听一次。
