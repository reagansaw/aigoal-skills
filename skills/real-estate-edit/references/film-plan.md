# plan.json 每一栏怎么写

`film.py` 照一张 `plan.json` 出整支片。先复制 [plan-example.json](../assets/plan-example.json) 来改，不要从零写。版式的例子在 [hero-layouts.md](hero-layouts.md)，转场在 [camera-moves.md](camera-moves.md)。

```bash
python3 "<本技能目录>/scripts/film.py" plan.json --sheet 总览.jpg          # 每个镜头头中尾，先看这个
python3 "<本技能目录>/scripts/film.py" plan.json --still 3.2 5.9 看.jpg    # 看某几秒
python3 "<本技能目录>/scripts/film.py" plan.json --grid 开场1 0.8 格.jpg    # 印格线，量地面四个角
python3 "<本技能目录>/scripts/film.py" plan.json --out 片.mp4 --no-music   # 出两版：有音乐、没有音乐
python3 "<本技能目录>/scripts/check_film.py" plan.json 片.mp4 --facts 事实.md --sheet 检查.jpg
```

改过哪个镜头就只重渲哪个。第一次要几分钟（8GB 的 Mac，50 秒的片约 3–5 分钟），之后只改一两个镜头就很快。一次开几个镜头会照电脑的记忆体决定，要自己定就加 `--jobs 3`；开太多反而更慢。渲染放背景跑，先用 `--still` 看字。

## 最外层

| 栏 | 意思 |
|---|---|
| `fps` `size` | 25、`[1080,1920]`。素材多数是 25 格就用 25 |
| `bpm` | 音乐一分钟几拍，用 `beat.py` 量。镜头长度写 `beats` 就会踩拍 |
| `base` | 素材文件夹，相对 plan.json |
| `note` `note_y` | 生成画面的标注，预设「效果示意  Artist's impression」。英文片写 `"Artist's impression"`。`note_y` 是它的高度，预设 0.142，大字要放高一点就写 0.122 |
| `ban` | 不可以出现的字，例如 `["项目名", "发展商名", "agent 名"]`。检查时会查大字、口播、标注；Mac 上还会每 0.2 秒读一次画面里原本印着的字（招牌、地图、楼顶，要装过 Xcode 命令行工具）。只有图案的 logo 机器认不出，要自己看 |
| `shots` `over` `sound` | 镜头、跨镜头的东西、声音 |

## 镜头 `shots`

| 栏 | 意思 |
|---|---|
| `id` | 白话名字，例如「房1」。声音和 `over` 靠它找位置 |
| `src` | 影片或照片。照片会停着，要配 `cam` 才会动 |
| `grow` | 代替 `src`：`[["空地.png",0],["四成.png",0.5]]`，几张同机位的图从下往上长。`reveal:"fade"` 改成慢慢变（白天变晚上），`grow_sec` 一次变多久 |
| `in` `span` | 从素材第几秒开始、用掉几秒 |
| `map` | 画面跟着口播走：`[[镜头第几秒, 素材第几秒], …]`。讲到 MRT 就让地图走到 MRT，等下一句的时候慢下来。写了它就不用 `in` `span` `ramp` |
| `beats` 或 `sec` | 在片里放多久 |
| `ramp` `lo` | `flat` `fsf` `fs` `sf`；最慢时的速度 |
| `crop` | `[中心x, 中心y, 放大]`，先裁好再动 |
| `cam` | 后加的镜头动作：`{"z":[1,1.15],"x":[0,0.03],"y":[..],"r":[-2,1.5],"at":[0.5,0.45]}` |
| `cut` `cut_at` `out_at` | 怎样进来；进来、出去对准哪一点 |
| `dark` | 压暗多少，0.25 左右放小字。写 `[[0,0.1],[0.4,0.42]]` 会慢慢变 |
| `shade` | `[上边, 下边, 多暗]`，例如 `[0.12, 0.30, 0.22]`：只在字后面压一条柔的暗带，代替框。画面亮、字读不到时用这个，不要整张压暗 |
| `ai` | `true` = 生成的画面，自动印标注 |
| `note` | 这个镜头自己的标注，例如「位置示意，不按比例」「示范单位实拍」 |
| `hype` | 0 讲话、1 鼓全开。hype 镜头里有人讲话的话，那几秒鼓会自己退下去 |
| `text` | 这个镜头的字 |
| `blur` `grade` `mute` `person` | 模糊、统一调色（预设开）、不要转场声、有没有人要抠。有人站在字旁边但字不用躲到后面，写 `"person": false` 省时间 |

## 字 `text`

一个词：`t`（或 `count`）、`font`（`round` `cond` `serif` `didone` `smile`，或自己品牌字体的档案位置）、`wght` 100–900、`it` 斜体、`w` 或 `cap` 定大小、`x` `y` 位置、`anchor` `l` `c` `r`、`rot` 角度、`spacing` 字距。

- 时间：`at` 第几秒进、`to` 第几秒走，从这个镜头开始算。
- 进来 `in`：`pop` 弹、`grow` 由小到大、`shrink` 由大到小、`rise` 升、`fade` 淡、`wipe` 从左揭开、`slide_l` `slide_r` 从旁边滑进、`drop` 字母一个个掉下来、`letters` 一个个升、`type` 打字、`pop_l` 一个个弹。
- 离开 `out`：`cut` `fade` `up`（往上走）`through`（镜头从字中间穿过去）。
- 位置关系：`behind` 躲在人后面、`hide` 躲在楼后面、`follow` 跟着人头、`track` + `region` + `ref` 钉在墙上。
- `hide` 写成 `[左, 上, 右, 下]` 更稳：只有这一框里的楼可以挡字。夜景的云、远处的山就不会把字咬掉一块。
- `pin` 钉在会动的东西上，画面转到哪里，名字就跟到哪里：`"pin": [[素材第几秒, x, y], …]`，每 0.4 秒量一点就够。`up` 是字离它多高，会自己拉一条细线下来，不要线就写 `"stem": false`。例子在 hero-layouts.md 第 15 种。
- 质感：`fill` `thick` `side` `shadow` `glow` `sheen`。

一组词（写 `type`）：`stair` `stack` `cap` `card` `end` `plane` `route`，例子在 hero-layouts.md。

- `stair` 不想叠在一起：写 `top`（最上面那行的上边）和 `gap`（行和行空多少，0.012 左右）。上一行有 g、p、y 这种往下伸的字母，会自动多留一点。
- `cap` 讲到哪个字才出哪个字：整组写 `"word": true`，或每一行后面多写一串秒数 `[0.06, "every condo sells you", [0.06, 0.30, 0.74, 1.08]]`，有几个词就几个数。中文一个字算一个词。

`plane` 会自己跟着地面走。跟不稳就写 `region` 圈出地面上有纹路的部分，避开人和会动的东西；镜头完全没动就写 `"track": false`。

## 跨镜头 `over`

`from` 从哪个镜头、`at` 那个镜头的第几秒开始、`until` 到哪个镜头结束，其他跟 `text` 一样。资料卡、会跑的层数、「画面换字不换」都放这里。

## 声音 `sound`

```json
{"lufs": -14.5,
 "sfx_dir": "音效文件夹",
 "music": {"src": "配乐.mp3", "arrange": [[0.47,22.47],[28.47,46.47]], "fade": 0.6, "fade_in": 0},
 "voice": [{"src": "口播.mp4", "in": 0, "to": 2.5, "at": 0, "say": "每个 agent 都跟你讲 location"},
           {"src": "口播.mp4", "in": 5.05, "to": 5.8, "at": ["河1", 0], "say": "河"}],
 "sfx": [{"at": ["名字", 0.1], "role": "boom"}]}
```

- 音效会自己配：转场对准切点，大字出来同一格响，数字跑的时候滴滴响，太挤的会拿掉。`sfx_dir` 放剪映下载的 `lg-` 音效最好；不写就用 video-craft 自带的。
- `say` 一定要写讲了什么。检查的时候靠它对数字和错别字。
- 人出现在画面里讲话：画面的 `in` 和声音的 `in` 要一样，镜头不可以变速。
- 每个录音档会先调到一样响，音乐再压到比人声小 13 dB，hype 段放开。渲完会印「讲话的时候音乐比人声小几 dB」，11–16 刚好：少过 11 听不清讲什么，大过 16 会没有气氛，改 `music` 的 `db_talk`。
- 开场第一秒就有人讲话，`fade_in` 写 1，音乐慢慢进来，第一个字才听得清。
- 第一下重拍要落在项目名出来那一格：用 `beat.py` 找鼓全开的小节，照它排 `arrange`，在那之前只放没有鼓的小节。
- 每次都出两版：有音乐那版看节奏，没有音乐那版拿去发，发的时候在 IG / TikTok 里加平台的歌。所以 `--no-music` 不要省。

## 抠人和电脑

- `behind`、`follow` 要抠人：Mac 用系统自带的，第一次几秒；Windows 走 video-craft 的后备，一格约 0.6 秒，所以人后字的镜头尽量短。
- 需要 ffmpeg，和 Python 的 `numpy opencv-python-headless pillow`。缺了就在项目里开一个虚拟环境装。
- Windows 用 `py -3` 代替 `python3`。
