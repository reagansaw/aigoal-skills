# 缺的画面用 studio 生成

agent 通常只有几张示范单位照片、一张效果图、一份 brochure。下面的做法刚好补齐一支片。

**生成以前先想好怎样剪。** 房产片的运镜是素材加剪辑，素材里镜头没有真的走，剪不出顺的感觉。先把要介绍的地方照走路的次序排好，再决定哪两站中间要生成一段「飞过去」。为什么要这样看 [camera-moves.md](camera-moves.md)。

全部走 [studio_property.py](../scripts/studio_property.py)，要钥匙、要点数。第一次用先读 `../aigoal-studio/SKILL.md` 的钥匙和安全规矩。

| 手上有 | 做成 | 点数（2026-12） |
|---|---|---|
| 两个地方（照片或官方影片） | **飞过去**（`fly`）：从这一站一路飞到下一站，5 秒，接起来没有刀口 | 一段 3 点 |
| 一张房间照片 | 门外推进去：先退到门外（`door`）再推进来（`push`），真的走进房间 | 约 3.2 点 |
| 一张房间照片 | 裁两次的 4 秒影片（`pan` `cover` `up` …），镜头走得不远 | 一段 3 点 |
| 空地图加封顶图 | 楼一路长、镜头跟着升（`rise`） | 一段 3 点 |
| 一张楼的效果图 | 空地 → 四成 → 封顶 → 建好 → 傍晚亮灯，5 张图加 3 段影片 | 约 10 点 |
| 效果图加客厅照片 | 从外墙钻进客厅，一镜到底 | 3 点 |
| 什么都没有的角度 | 照真的图改一张，再变影片 | 一张 0.13 点 |
| 一张夜景 | 灯在流、云在走的 5 秒航拍（`alive`，只给头一格） | 3 点 |
| 真的城市照片，加一张楼的设计 | 把这栋楼放进真的城市里（`similar`），再倒回白天、空地 | 一张 0.13 点 |
| 主持人的样子加一段声音 | 会讲话的主持人，嘴对得上（`talk`） | 7–10 秒 5 点 |
| 一段有人的影片 | 没有人的空镜（`nobody`），给闪现、闪走用，看 [people.md](people.md) | 一张 0.13 点 |
| 一张示范单位的照片 | 清空的房间（`bare`）加分件图（`parts`），剪出家具一件一件飞进来，看 [furnish.md](furnish.md) | 两张 0.26 点 |
| 一张真的空房照片 | 放家具进去（`furnished`），一定要标「效果示意」 | 一张 0.13 点 |
| 角色卡加一段声音 | 坐着讲的 AI 数字人、podcast，看 [podcast-ip.md](podcast-ip.md) | 图 0.13 点，10 秒 5 点 |
| 配乐 | AI Music（就是 Suno），六种味道照字款配，一款两个版本，长度会比你写的短一点。看 [music.md](music.md) | 0.37 点 |

一支 50–60 秒的片全部生成大约 25–60 点，看要多少段、有没有 AI 讲解员。两个实例，同一个新盘：第一版 48 秒，8 张图、8 段影片，大约 29 点，切来切去；第二版 60 秒，站和站之间多了 12 段飞过去，大约 60 点，从头到尾像一支镜头。设施和地图都用发展商自己的动画，不用生成。先跟用户讲点数，点头才跑。价钱会变，以 studio 显示的为准。

## 四步

```bash
S="<本技能目录>/scripts/studio_property.py"
python3 "$S" crop  素材单.json                    # 裁头尾，看「头尾对照.jpg」，不用点数
python3 "$S" build 素材单.json                    # 上传、搭画布，报点数，不扣点
python3 "$S" run   素材单.json 建好 --go           # 先跑「建好」那一张图
python3 "$S" get   素材单.json                    # 等它好，下载，打开来看
python3 "$S" run   素材单.json 空地 四成 封顶 傍晚 --go
python3 "$S" run   素材单.json 起楼1 起楼2 起楼3 --go
```

不写 `--go` 就只试跑，不扣点。素材单有三份范例：空镜、空房、分件图的 [job-example-glow.json](../assets/job-example-glow.json)，一镜到底、站和站飞过去的 [job-example-fly.json](../assets/job-example-fly.json)，照片裁两次的 [job-example.json](../assets/job-example.json)：

```json
{"name": "房地产 · 素材 · 【项目名】",
 "building": "the two pale high-rise towers with their podium",
 "images": [{"id": "建好", "stage": "finish", "from": "效果图.jpg"},
            {"id": "空地", "stage": "land", "from": "@建好"},
            {"id": "四成", "stage": "mid", "from": "@建好"},
            {"id": "封顶", "stage": "top", "from": "@建好"},
            {"id": "傍晚", "stage": "night", "from": "@建好"}],
 "clips": [{"id": "起楼1", "move": "build", "first": "@空地", "last": "@四成"},
           {"id": "餐厅前推", "move": "push", "photo": "餐厅.jpg", "b": [0.46, 0.62, 1.5], "what": "the flowers and plates on the round table"},
           {"id": "钻进屋", "move": "dive", "first": {"photo": "效果图.jpg", "box": [0.52, 0.40, 3.0]}, "last": "客厅.jpg", "what": "the living and dining room"}]}
```

站和站之间的 `fly`，头尾直接从影片里拿：

```json
{"images": [{"id": "门外", "stage": "door", "from": "主人房.jpg"},
            {"id": "封顶近", "stage": "near", "from": "@封顶"}],
 "clips": [{"id": "飞_大堂到花园", "move": "fly", "first": {"clip": "素材/大堂.mp4", "at": 1.2}, "last": {"clip": "素材/花园.mp4", "at": 0},
            "what": "out through the tall lobby window, over the treetops, down under the round timber canopy, to the low table with candles"},
           {"id": "走进主人房", "move": "push", "first": "@门外", "last": {"photo": "主人房.jpg", "box": [0.56, 0.5, 1.0]},
            "what": "the bed and its pillows, passing between the two sides of the open doorway"},
           {"id": "起_地到顶", "move": "rise", "first": "@空地", "last": "@封顶近", "what": "@up"},
           {"id": "起_顶到夜", "move": "rise", "first": "@封顶近", "last": "@夜景", "what": "@reveal"}]}
```

- `{"clip": 档案, "at": 秒}` 是那支影片的那一格，`"at": "end"` 是最后一格。剪的时候上一站就用到这一格，下一站就从这一格开始，用 `join` 接。
- `fly` 的 `what` 写**经过什么、从哪里出去、从哪里进来**。只写「飞去花园」，中间会变成一团糊。
- `door` 只给同一间房用。`near` 是把远远的楼变成贴得很近的角度，给 `rise` 当头尾。
- 12 段试下来，头尾跟给它的图都只差 2–4 个像素，可以直接接。

- `building` 用英文写楼的样子（几栋、什么颜色），`what` 用英文写镜头走向的那样东西。
- **楼的图是从哪里看的，一定要写对。** 从高处看写 `"view": "aerial"`（预设），站在路边看写 `"view": "street"`（写了 `low_rise` 就预设是这个）。写错的话，模型会照字重画一个角度，头尾两张图等于白给。
- `@建好` 是用上面那张图的结果。`photo` 是 agent 的照片，路径相对素材单。
- 想自己写提示词就加 `"prompt"`。

## 楼还没建好：整段施工怎么来

1. 效果图多数是横的，先补成竖的（`stage:"finish"`）：原图放中间，上下留灰边，叫图片模型只补天空和地面。**看一眼楼有没有变样**，层数、栋数、颜色、招牌要跟效果图一样。
2. 其他阶段**全部拿「建好」那张去改**，不要拿上一个阶段改，不然越改越歪。提示词写明「同一个机位、同一条地平线、同一条路，只有地块变」。
3. 五个阶段：`land` 空地 → `found` 打地基 → `mid` 四成 → `top` 封顶没有外墙 → `finish` 建好。50 秒的片用空地、四成、封顶、建好四张就够。`mid` 那张要讲明「没盖好的楼顶停在地平线那么高」，不然模型会画得太高，跟封顶分不出来。
4. 影片用头尾两张图夹住，提示词讲「相机锁在脚架上」。云在跑、车在流、楼一层一层长。
5. 剪的时候三段接起来，4 秒压成 1–1.5 秒，每段踩一拍。旁边放会跑的层数。

**要有力，就让镜头跟着楼一起升。** 机位锁死是看着楼长；`rise` 是你站在它旁边，跟它一路冲上去。头一格用空地那张，最后一格用 `near` 做出来的楼顶近景，`what` 写 `"@up"`，同一段里楼从零长到封顶。再接一段 `封顶近 → 夜景`，`what` 写 `"@reveal"`：楼好了，天黑，灯亮，歌刚好打下来。

**排屋、半独立、店屋**在素材单写 `"low_rise": true`，提示词会换成矮楼的：`mid` 只盖好一楼，`top` 有屋顶没有油漆，不会冒出塔吊和几十层。图小到 960×540 也补得起来。（四张图和「空地 → 一楼」那段影片试过，头尾只差 2 个像素。后面两段、还有排屋的「钻进屋」还没有跑过，先跑一段看。）

没有点数、只有一张空地照片：用 [版式 19](hero-layouts.md)，框起地皮、长一个发光的楼，全部后期画，0 点。

二手屋、现楼不做这一段。别假装拍到真的施工。

### 楼的样子不可以公开，只能「像七成」

有些 agent 不能放项目名，也不能放真的外墙。做法是把一栋相似的楼放进真的城市照片：

1. `"stage": "similar"`，`from` 写两张：第一张是真的城市照片（楼的位置、高度照它），第二张是相似的设计。提示词已经写死「没有 logo、没有字」。
2. `"stage": "day"` 把它变成白天，空地、四成、封顶再从白天那张改。第三段起楼用 `封顶 → 夜景`，楼盖好的同时天黑、亮灯，最好看。
3. 设施、户型、地点照官方的，不可以跟着「像七成」。换掉的只有外墙。
4. 项目名、发展商名写进 `plan.json` 的 `ban`，`check_film.py` 会去找。只有图案的 logo 它认不出，出片后自己再看一遍。

`half`（盖到一半）比 `mid` 高，五十层以上的楼用 `half` 比较自然。

## 从外墙钻进客厅

头一格从**原尺寸**的效果图裁一块外墙（要裁得出 620 像素宽以上），尾一格是真的客厅照片。提示词写清楚路线：冲向一个阳台 → 越过栏杆 → 从打开的玻璃门、窗帘旁边进去 → 慢下来停在最后一格。这一段是整支片最贵的感觉，成本 3 点。

## 房间照片

- 一段一个动作，照 [camera-moves.md](camera-moves.md) 的裁法。提示词最后一定有「东西都不动、不加人、不加字、不剪」，脚本已经写进去。
- 出来以后跟真照片比：家具多了、窗少了、墙弯了，就不能用。改裁法再跑，不要改成别的房子。
- 先选「门外推进去」，镜头真的走进房间。照片裁两次的那种，镜头走不远（画面宽的 0.3–0.8），只能当落地以后停一停的画面。
- 影片出来先量：`motion.py 素材/*.mp4`。走得不够远，后面怎样加速都救不回来，换做法，不要硬剪。

## 讲解的人

先用 agent 本人的影片，最有说服力。没有的话：

1. **全片旁白**。请他用手机录一条声音，一口气讲完，剪的时候一句一句拆。
2. **他本人的 AI 版**。一定要他本人同意，用他的正面照和 15 秒声音，用下面的 `talk` 做。
3. **虚构的讲解员**。样子不能像真的人，不能写成某某 agent。

2 和 3 不用在画面上写字，发布的时候一定打开平台的「AI 生成内容」。用户自己有角色（角色卡加参考声音）就用他的，每一支都同一个人。

**开场要走路登场**，不要站着讲：全身低机位迎面走来 → 侧面跟着走 → 近景边走边讲，三个机位动作接得上，风吹头发、步子大。站定讲话留给后面「回来讲重点」那一段。

开场要留空地给字，提示词写「高角度往下 40 度，人站右边，左边和下面三分之一是空的地面」。同一个人第二个景别：第一段的声音当参考声音、人像当参考图，这样脸和声音才会一样。

`talk` 这样写，一段可以有两个镜头，每句话写第几秒到第几秒、那时候在做什么：

```json
{"id": "重点结尾", "move": "talk", "who": ["@主持近"], "voice": "主持人声音.mp3", "sec": 10,
 "lang": "English with a light Malaysian Chinese accent", "tone": "calm, sure of himself, warm, not shouting",
 "shots": [{"cam": "Chest up at eye level, very slow push in",
            "say": [[0.2, 2.2, "Every condo sells you one view.", "small shake of the head"]]},
           {"cam": "Slightly wider, waist up, same place, same clothes, same light",
            "say": [[4.9, 6.4, "From one million ringgit."]]}]}
```

- `who` 第一张一定是讲话那个人站在现场的图。先用图片模型把他放进去（头顶多留天空，大字才有地方放），看过再跑影片。
- 不写 `lang` 就是大马华语。一秒大约两个半英文词、4–5 个中文字，写多了会念得很赶。
- 旁白和主持人要像同一个人：旁白的声音从主持人那段拿去做，不要另外找一把。

### 讲话的时候，镜头也要在走

讲话那几段最容易变成站着念稿。生成的时候就叫镜头走，后期推一推补不回来。三种写法，一支片里换着用（写进 `cam` 或自己的 `prompt`）：

| 用在哪里 | 镜头怎样走 | 提示词 |
|---|---|---|
| 开场 | 低机位迎面走过来，越走越大 | `Wide lens low near the ground, looking up. She walks fast straight towards the lens in long strides, the camera glides backwards slower than she walks, so she grows from full body to waist up. Strong wind in the open blazer.` |
| 讲位置 | 人走、镜头同样快往后退，后面的地方一路变小 | `She walks calmly straight towards the lens, the camera glides backwards at exactly her speed, so her size stays the same and the arches behind her grow smaller.` |
| 讲价钱 | 人站着，镜头绕半圈再靠近一点 | `She stands in the middle of the room. The camera arcs slowly around her from the left to the right and comes a little closer, so the lamps and the staircase slide past behind her.` |

- **有角色图，就不用先把人放进现场。** 角色图 = 一张脸的近照加全身前后，放第一张；第二张给那个地方没有人的照片。提示词写清楚：`@image1 is the character sheet … show one woman only, never the sheet or its grey background. @image2 is the empty place and its light.` 这样写要自己写整段 `prompt`，三段写好的在 [job-example-zh.json](../assets/job-example-zh.json)。
- 头上面留一片空的：`her head stays at about 40 percent from the top`。大字才有地方放。
- 穿黑色外套的人，胸前是最干净的一块，数字放那里最清楚。
- **两句中间的停顿剪掉**，换一个大小接回去（`cam` 从 1.0 换 1.2），镜头再走，看起来是故意换景别。
- 看脚。人走过水面、台阶的时候，模型会让他踩在水上。`cam` 跟着往前推，把脚推出画面就好，不用重跑：`"cam": {"z": [1.0, 1.1, 1.21, 1.27, 1.33], "at": [0.5, 0.04]}`。

**听有没有念错。** 地名、英文、多音字最容易错。示范片里「泳池」就念歪了，改讲「游泳池」、再在提示词写 `Pronounce 游泳池 clearly as yóu yǒng chí`，重录 5 秒才对。用 `../video-craft/tools/audio/transcribe.py` 转成字，一个字一个字对。

## 配乐

用 studio 的 AI Music，就是 Suno。先挑字款，歌跟着字款走：

```bash
python3 "$S" music 素材单.json                      # 列出六种味道
python3 "$S" music 素材单.json 酷 --go              # 一款两个版本，0.37 点
python3 "<本技能目录>/scripts/beat.py" studio/出片/配乐-酷-1.mp3 --bpm 140
```

六种是：酷、优雅、高级、电影、停顿、hype。每一种从哪几支参考片量来、什么片用、音乐怎样跟讲话进退，看 [music.md](music.md)。

## 会出事的地方

- **模型会自己加东西。** 起楼那段它加过一大块绿色安全网，放快以后变成闪一下绿光。影片出来先一格一格看头尾半秒，有就剪掉那几格，从后面一点开始接，不用重跑。
- **`what` 写了绕路，它就真的绕。** 叫它「绕过床」，它钻进衣柜角落再退出来。同一间房只写一条直线。
- **给了头尾两张图，模型也不一定照着走。** 实测过一次：路边看的排屋图，提示词写了 aerial（高空），出来整段变成从天上看，3 点白花。自己写 `prompt` 时，角度、高低、白天晚上都要跟图一样。`get` 下载后会自动拿影片的头尾两格跟图比：好的差 2–7 个像素，写「✗ 没有照给它的图走」的不要用。
- **还在跑的时候不要存画布**，网页也不要动它。存了会把结果冲掉，格子变回空的。脚本的 `build` 会先查有没有在跑。
- 断线、超时，用 `get` 接回来，**不要重跑**，重跑就再扣一次。
- 影片一次最多跑 3 支，脚本会自己分批。
- 用户的画布开着的话，叫他重新整理才看得到结果。
- 跑一半没有回应，等 10 分钟再 `get`。

## 要老实标

| 画面 | 标什么 |
|---|---|
| 效果图、效果图变的影片、施工过程 | 效果示意 Artist's impression |
| 示范单位照片变的影片 | 效果示意 Artist's impression |
| 示范单位真的照片、真的影片 | 示范单位实拍 |
| 地图、鸟瞰图上的路线 | 位置示意，不按比例 |

发布平台有「AI 生成内容」的开关就打开。

**新盘广告在大马要先批准。** 还没拿到广告准证（APDL）的项目，价钱、面积、平面图、立面图都不要放出来。广告上要有发展商资料和准证号码，这些跟发展商拿。交片时提醒用户：发布前先给发展商或公司看过。
