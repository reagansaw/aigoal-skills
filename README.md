# AIGOAL Skills

AIGOAL 学员用的 Claude skills。装好之后，在 Claude 里打 `/` 选，或直接用一句话叫它做。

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

适合所有行业：卖产品、本地服务（美容、养生、汽车）、专业服务（房产、保险、融资）、课程教练都能用。`aigoal-landing` 和 `aigoal-whatsapp` 里有各行业怎么用的对照表；`video-reverse` 换的是你自己的人物、产品、场景，本来就不限行业；`thai-ad` 有 13 个行业例子；`lead-magnet` 有 10 个行业各自可以送什么；`hook` 问的是你自己生意的真细节，哪一行都能写。

剪辑另外装 **video-craft**（口播剪出网感）：<https://github.com/reagansaw/jingjian>

## 安装

在 Claude Code 里打这两行：

```
/plugin marketplace add reagansaw/aigoal-skills
/plugin install aigoal-skills@aigoal-skills
```

装好后**新开一个对话**再用。

剪辑 skill：

```
/plugin marketplace add reagansaw/jingjian
/plugin install video-craft@video-craft
```

### 手动安装

把 `skills/` 里面的文件夹（每个里面都有 `SKILL.md`）整个复制到：

- Mac：`~/.claude/skills/`（你的个人文件夹里的 `.claude/skills`，Finder 按 Command + Shift + 句号 显示隐藏文件夹）
- Windows：`C:\Users\你的名字\.claude\skills\`

然后重开 Claude。

## 要先装的工具

| 工具 | 哪个 skill 要 | Mac | Windows |
|---|---|---|---|
| ffmpeg | video-reverse | `brew install ffmpeg` | `winget install Gyan.FFmpeg` |
| Python 3 | video-reverse、thai-ad（搭画布） | `brew install python` | `winget install Python.Python.3.12` |
| whisper（可选，听写台词、出片后对稿） | video-reverse | `uv tool install openai-whisper` | `uv tool install openai-whisper` |
| yt-dlp（可选，下载链接） | video-reverse | `brew install yt-dlp` | `winget install yt-dlp.yt-dlp` |

`hook`、`aigoal-landing`、`aigoal-whatsapp`、`aigoal-social` 不用装工具（`aigoal-social` 要 Python 3）。

`lead-magnet` 出 PDF 要 Python 3，和电脑上有 Chrome、Edge 或 Brave 其中一个（没有也可以，改成自己用浏览器打印存 PDF）。

## studio 钥匙（可选）

`video-reverse` 有 studio.aigoal.ai 的钥匙时，会拿最新的提示词指南，也能直接帮你搭 studio 画布；没有钥匙就用内置的离线版本。`thai-ad` 有钥匙才能直接搭画布，没有就只交分镜。钥匙设成环境变量 `AIGOAL_STUDIO_KEY`，**不要贴进任何档案**。

## 版本

0.7.0 · 2026-11-22
