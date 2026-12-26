# AIGOAL Skills

AIGOAL 学员用的 Claude skills。装好之后，在 Claude 里打 `/` 选，或直接用一句话叫它做。

## 第一次用，只要记两句

1. 装好之后打：**「帮我检查装好了没有」**（`ip-check` 会查 skills、工具、studio 钥匙，缺什么教你补）
2. 然后打：**「我要做我的 AI IP」**（制片会看你做到哪里，告诉你下一步找谁）

不知道下一步做什么，随时打：**「下一步做什么」**。

## AI IP 剧组：9 个 agents + 制片

你是老板，只要讲你要什么。每个 agent 管一件事，做完会告诉你下一步找谁。

| 号 | 谁 | 做什么 | 怎么叫它 |
|---|---|---|---|
| 0 | 制片 `ip-0-producer` | 看你做到哪里，讲下一步找谁 | 「下一步做什么」「我卡住了」 |
| 1 | 编剧 `ip-1-writer` | 一句话定位、点子、逐句剧本 | 「编剧，我卖 ___，帮我想一支片」 |
| 2 | 选角造型 `ip-2-casting` | 角色卡、道具图 | 「帮我做角色卡」 |
| 3 | 导演 `ip-3-director` | 剧本变分镜，表情怎么演 | 「导演，把剧本变成分镜」 |
| 4 | 灯光 `ip-4-lighting` | 打光图，让片有电影感 | 「灯光，这个场景怎么打」 |
| 5 | 摄影 `ip-5-camera` | 搭 studio 画布、出片、省点数 | 「摄影，搭画布」 |
| 6 | 配音 `ip-6-voice` | 角色的声音、旁白 | 「配音，做我的声音」 |
| 7 | 配乐 `ip-7-music` | 音效、片头曲、音乐放哪里 | 「配乐，这支片放什么音乐」 |
| 8 | 剪辑 `ip-8-editor` | 接成一支片，或出剪映草稿 | 「剪辑，接起来」 |
| 9 | 后期 `ip-9-post` | 字幕、封面、文案、发片 | 「后期，上字幕」 |

片做好之后拿客人：`lead-magnet` → `aigoal-landing` → `aigoal-whatsapp`，发片用 `aigoal-social`，看数字用 `read-data`。

## 全部 skills

剧组的 agents 背后用的就是下面这些，熟了可以直接叫。

| skill | 做什么 | 怎么叫它 |
|---|---|---|
| `thai-ad` | 泰式搞笑广告：只要讲卖什么、品牌名、一个卖点，用逆向演绎法反推出 3 个点子，写成 30 秒剧本和 Seedance 2.5 分镜，直接搭好 studio 画布 | 「帮我想一支泰国广告」「写广告剧本」 |
| `drama` | 剧情广告的剧本：讲卖什么和一个卖点，先出 3 个点子（都过「换产品测试」），选中的写成 20–30 秒短梗或 90–135 秒大片，也写 8–10 集的系列；剧本不好笑会先诊断缺哪一样，再用七个工具改，每次都用白话文讲一次 | 「用 drama 写一支洗衣机的剧情广告」「这个剧本不好笑，帮我诊断」 |
| `lead-magnet` | 想一个 lead magnet、当场做出来：讲行业和客人最常问什么，推荐 3 个不同形式的提案（清单、避坑、价钱表、对比表、必问问题、步骤图、自测、模板、体验券），选中的写成 PDF + 封面图，再接 `aigoal-landing` 做领取页。有 10 个行业的对照和马来西亚的写法 | 「帮我想 lead magnet」「送什么换名单」「做一份清单」 |
| `hook` | 开头 3 秒的钩子：讲卖什么、给谁看，用「8 个按钮 × 一个具体细节」出 10 条不同路线的钩子，再写成 60 秒口播稿，或「一段正文配 3 个钩子」的广告测试组 | 「帮我想开头」「写口播稿」「广告钩子」 |
| `find-viral` | 找爆款：到抖音、TikTok、Instagram、Facebook、YouTube、Meta 广告资料库找你这一行最近真的在跑的影片和广告，用「倍数」（这条 ÷ 这个账号平常的）排名，拆出钩子和结构，交一张爆款表和 3 个你可以马上拍的版本 | 「帮我找爆款」「同行在投什么广告」「这周拍什么」 |
| `guide-explainer` | 向导科普：写「外星人科普」那种对话科普片。向导拦住一个正在做日常小事的人，带他缩小进身体里或把东西变巨大来看，一问一答，最后人自己问出「那我该怎么办」，产品才当成答案之一出场。出 3 个点子、逐句剧本、白话讲一次、自查表，再交给 `video-reverse` 出片 | 「写一支外星人科普」「外星人带货」「科普带货」 |
| `video-reverse` | 给一条爆款视频，逐镜头看懂，换成你的人物、产品、场景，写出可以直接贴进 Seedance 2.0 的分段提示词。另有「贴原片模式」：把原片切段当参考视频，镜头和动作照原片，只换人物、产品或场景。会出一张图看全片、量语速和谁讲几成，做完还能跟原片左右并排对比 | 「反推这条」「做同款」 |
| `character-sheet` | 人物角色卡：一人一张 16:9 三格图（脸部特写 / 正面全身 / 背面全身），文字生成或用你的照片做，出片前先锁住脸和衣服 | 「做角色卡」「定妆」 |
| `aigoal-landing` | 落地页：lead magnet（Opt-in + Thank you）或 webinar（报名 + VIP + 登记成功），换成你的品牌色，放进 app.aigoal.ai | 「帮我做领取页」「做 webinar 报名页」 |
| `aigoal-social` | 排程发片：把做好的片排到 FB 专页、IG、TikTok，一次排一个礼拜；查排程、取消、看观看数；设定留言关键字自动私讯 | 「这礼拜一三五晚上 8 点发」「帮我发到 FB IG」 |
| `aigoal-whatsapp` | WhatsApp 讯息：活动前 7 条预热、webinar 报名后提醒、lead magnet 领取后跟进，附配图 | 「写预热讯息」「写报名后提醒」 |
| `aigoal-studio` | studio.aigoal.ai 的做法：问清楚、写提示词、搭画布、放素材、检查、交链接；你叫它跑它才跑，跑之前先讲多少点 | 「搭画布」「帮我跑这几格」 |
| `car-edit` | 给实车照片，做新场景图、图生视频、Studio AI Music 原创配乐、渐入、双向车身遮挡和卡点剪辑。马来西亚车检查右舵 | 「用这几张车照做一支 Hype Reel，配乐和剪辑一起做」 |
| `product-hands` | 好物手持片：贴 Shopee / Lazada / Amazon 商品 link 抓产品影片（插件装一次），或给几张真产品照片，做一支约 10 秒、只露手不露脸的带货短片（打开、倒进去、收纳、冲洗），也做一次几样和空房间布置。一镜一张图再变影片，分清哪几镜要实拍、哪几镜可以用 AI | 「帮我做这个产品的好物片」「不露脸带货」「产品照片变影片」 |
| `real-estate-edit` | 楼盘片。给照片、效果图、brochure，就做到一支竖屏片：开场大字、空地起楼、hype、位置、进屋、设施、叫人留言。开头有 12 种、字有 12 款（留白、优雅、细字配反相、会亮的 glow 字、华语拼字都有），先给你看图挑，整支片只用一款字；字出来带一点 zoom、一点 shake 和音效。主持人一闪就出现，讲完一闪不见才转场；讲到哪个词，字就出现在头两边；打一下响指，画面掉到空地，或者烧开变成夜景。空屋的家具一件一件飞进来，变成装修好，这一幕镜头一路在走，不会停；华语大字有七种排法，有大有小、有空心，讲到哪个字就出哪个字；附近配套做成小照片卡，讲到哪张插哪张。转场声有低音，跟人声差不多响。配乐用 Studio 的 AI Music（就是 Suno）。镜头一站接一站飞过去，画面、大字、旁白踩在鼓上。缺的画面用 studio 生成，而且照着要剪的运镜去生成（飞去下一站、从门外走进房间、楼一路长上去）。剪完会量每一刀顺不顺、有没有踩到鼓、空屋那一幕走得够不够快、字读不读得到。也做坐着讲的 AI 数字人 podcast，也拆参考片、排拍摄表、剪走拍和航拍、只做大字或转场 | 「帮我做这个盘，素材在这个文件夹」「开头第 5 种，字用留白，歌用酷」「字不够高级，帮我换优雅一点」「楼还没建好，做起楼的画面」「运镜不够顺，帮我重剪」「字用细反，开头弹指掉到空地」「用光字，主持人要闪现，空屋变装修」「做一支华语的，字用拼字，空屋那一幕镜头要一直走」 |
| `floorplan-tour` | 一张户型图变成走得进去的屋：3D 户型图、像 Matterport 那样一站一站走的网页、第一人称一镜到底的带看片，右上角有会跟着走的小地图。先搭 3D 对准，再用 Studio 把每个站位变成真照片（2–3 房约 3 点），合成一套画面，用真的 3D 相机去拍，走路时东西不会突然有、突然没有。可以放到 `页名.aigoal.ai` | 「用这张户型图做一个走进去看」「layout 变 3D 影片」 |
| `drama-edit` | 把 AI 生成的片段剪成一支：逐格找下刀的位置、检查接点、对声音、铺音乐，出成片或剪映草稿 | 「接起来看看」「粗剪」 |
| `read-data` | 看数据：贴上你的片或广告的数字，算出哪一支有用、哪一支该停、下一支拍什么 | 「帮我看数据」「这支广告要不要停」 |
| `ip-check` | 安装检查：skills、工具、studio 钥匙一样一样查 | 「帮我检查装好了没有」 |

适合所有行业：卖产品、本地服务（美容、养生、汽车）、专业服务（房产、保险、融资）、课程教练都能用。`aigoal-landing` 和 `aigoal-whatsapp` 里有各行业怎么用的对照表；`video-reverse` 换的是你自己的人物、产品、场景，本来就不限行业；`thai-ad` 有 13 个行业例子；`lead-magnet` 有 10 个行业各自可以送什么；`hook` 问的是你自己生意的真细节，哪一行都能写。

`video-craft`（口播剪出网感：花字、换画面、补停顿、配音效）现在也在这个包里，不用另外装。版式图鉴的预览影片没有放进来，要看动的到 <https://reagansaw.github.io/jingjian/>。

## 安装

在 Claude Code 里打这两行：

```
/plugin marketplace add reagansaw/aigoal-skills
/plugin install aigoal-skills@aigoal-skills
```

装好后**新开一个对话**再用。

### 手动安装

把 `skills/` 里面的文件夹（每个里面都有 `SKILL.md`）整个复制到：

- Mac：`~/.claude/skills/`（你的个人文件夹里的 `.claude/skills`，Finder 按 Command + Shift + 句号 显示隐藏文件夹）
- Windows：`C:\Users\你的名字\.claude\skills\`

然后重开 Claude。

## 要先装的工具

只写剧本、做角色卡、写讯息，什么都不用装。下面是搭画布、看片、剪辑才要的。Windows 上指令打 `py -3`，不是 `python3`（直接打 `python` 常会撞到微软商店的空壳）。

| 工具 | 哪个 skill 要 | Mac | Windows |
|---|---|---|---|
| Git for Windows（只有 Windows 要） | 全部：有了它 Claude 在 Windows 跑指令才跟 Mac 一样 | 不用 | `winget install Git.Git` |
| ffmpeg | video-reverse、drama-edit、real-estate-edit、floorplan-tour | `brew install ffmpeg` | `winget install Gyan.FFmpeg` |
| Python 3 | video-reverse、thai-ad（搭画布）、drama-edit、real-estate-edit、floorplan-tour | `brew install python` | `winget install Python.Python.3.12` |
| Pillow（Python 画图用的套件） | video-reverse、drama-edit、real-estate-edit、aigoal-social（PNG 转 JPG） | `pip3 install pillow` | `pip install pillow` |
| Node.js 18 或以上 | video-craft | `brew install node` | `winget install OpenJS.NodeJS.LTS` |
| 剪映专业版（要自己细修才要） | drama-edit、video-craft | 到 capcut.cn 下载 | 到 capcut.cn 下载 |
| whisper（可选，听写台词、出片后对稿） | video-reverse | `uv tool install openai-whisper` | `uv tool install openai-whisper` |
| yt-dlp（可选，下载链接） | video-reverse | `brew install yt-dlp` | `winget install yt-dlp.yt-dlp` |

`car-edit` 需要 Studio API Key、生成点数、Python 3.11+、FFmpeg 与 ffprobe。首次由助手按[自动执行说明](skills/car-edit/references/auto.md)准备环境并确认预算。之后提供车照就可以开工。

`floorplan-tour` 第一次用会先问过你，再下载一套 3D 工具（约 500 MB），之后不用再装。只要 3D 户型图不用点数，约 25 分钟；要走动版和 60 秒影片，要 Studio 钥匙、约 3 点、约 2.5 小时，多数时间是电脑自己跑，第一次做最好预留半天。电脑要 8 GB 内存或以上。

`real-estate-edit` 只排拍摄表时不用装工具。做整支片要 ffmpeg 和 Python 的 `numpy`、`opencv-python-headless`、`pillow`，Claude 会在你的项目里自己装。大字用的字体已经附带。要生成画面或配乐才需要 Studio 钥匙和点数，动手前会先报点数。请准备自己的楼盘资料、现状画面和获准使用的效果图。

动手前先挑两样：[十二种开头](skills/real-estate-edit/assets/openings.jpg)和[十二款字](skills/real-estate-edit/assets/type-styles.jpg)。讲华语的片，再看[拼字的七种排法](skills/real-estate-edit/assets/zh-type.jpg)。不会挑就说「你帮我挑」。

要用 V2 剪法，可以说「用 real-estate-edit 做快节奏带看，彩色大字跟着背景变，脚步接航拍，户型图推入房间」。[V2 合成说明](skills/real-estate-edit/references/v2.md)里有配色和转场参数。只有使用这套 Python 合成函数时才需要 NumPy 和 OpenCV。

`hook`、`aigoal-landing`、`aigoal-whatsapp`、`aigoal-social` 不用装工具（`aigoal-social` 要 Python 3）。

`lead-magnet` 出 PDF 要 Python 3，和电脑上有 Chrome、Edge 或 Brave 其中一个（没有也可以，改成自己用浏览器打印存 PDF）。

不用装剪辑软件：剪辑和后期会直接交一支带字幕的 mp4。想自己在剪映里改的人才要装剪映。

## 更新

照安装时的做法再做一次，新的会盖掉旧的，然后新开一个对话。

## studio 钥匙（可选）

`video-reverse` 有 studio.aigoal.ai 的钥匙时，会拿最新的提示词指南，也能直接帮你搭 studio 画布；没有钥匙就用内置的离线版本。`thai-ad` 有钥匙才能直接搭画布，没有就只交分镜。钥匙设成环境变量 `AIGOAL_STUDIO_KEY`（`aigoal-studio` 读 `AIGOAL_API_KEY`，两个设同一把就好），**不要贴进任何档案**。`aigoal-studio` 也接受你直接贴在对话里。

## 版本

0.26.0 · 2026-12-26
