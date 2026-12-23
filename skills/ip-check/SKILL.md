---
name: ip-check
description: 安装检查：看 AI IP Skills 包有没有装好、缺什么工具、studio 钥匙通不通，一样一样讲怎么补。上课前和第一次用的时候跑。用户说「帮我检查装好了没有」「装好了吗」「用不了」「skill 找不到」「检查安装」「课前检查」时用。
---

# 安装检查：上课前先跑一次

用户多数第一次用 AI，看不懂术语和报错。讲话照 `../ip-0-producer/references/plain-talk.md`。

三条最要紧的：**你自己去查，不要问他有没有装；缺的东西一次只教他补一样；不把英文报错贴给他。**

## 第 0 步：先认电脑

自己查这台是 Mac 还是 Windows（看系统资料，或跑 `uname`；跑不了多半是 Windows）。之后**只讲这一种电脑的做法**，另一种不要提。

## 第 1 步：帮手在不在

在可用的 skill 清单里找：

- 剧组 10 个：`ip-0-producer` 到 `ip-9-post`
- 背后的：`thai-ad`、`drama`、`guide-explainer`、`hook`、`find-viral`、`video-reverse`、`character-sheet`、`aigoal-studio`、`drama-edit`、`video-craft`、`real-estate-edit`、`product-hands`
- 拿客人的：`lead-magnet`、`aigoal-landing`、`aigoal-whatsapp`、`aigoal-social`、`read-data`

缺的话：请他照课前安装页的第 2 步再做一次，然后**开一个新的对话**。

## 第 2 步：工具

| 查什么 | Mac 怎么查 | Windows 怎么查 | 没有的话，请他打 |
|---|---|---|---|
| Python | `python3 --version` | `python --version`；出现微软商店或没有版本号，再试 `py -3 --version`，两个都没有版本号才算没有 | Mac：`brew install python`　Windows：`winget install Python.Python.3.12` |
| ffmpeg 和 ffprobe | `ffmpeg -version`、`ffprobe -version` | 一样 | Mac：`brew install ffmpeg`　Windows：`winget install Gyan.FFmpeg` |
| Pillow | `python3 -c "import PIL"` | `python -c "import PIL"`（Python 是用 `py -3` 才认到的，就打 `py -3 -c "import PIL"`） | Mac：`pip3 install pillow`　Windows：`pip install pillow`（或 `py -3 -m pip install pillow`） |
| Git（只有 Windows 要） | 不用查 | `git --version` | `winget install Git.Git` |
| Node.js（18 或以上） | `node --version` | 一样 | Mac：`brew install node`　Windows：`winget install OpenJS.NodeJS.LTS` |
| 剪映（不用你装，只问一句） | 看「应用程序」里有没有剪映 | 看开始菜单里有没有剪映 | 请他到 capcut.cn 下载剪映专业版，自己装 |

- Mac 打 `brew` 讲找不到：要先装 Homebrew，中间会问电脑的开机密码，打的时候屏幕不会显示，是正常的。带他一步一步做。
- Windows 先查 Git，没有就第一个装它：有了它，你在 Windows 跑指令的方式才跟 Mac 一样，后面搭画布才不会出错。
- Windows 打 `winget` 讲找不到：请他打开 Microsoft Store，搜「应用安装程序」（App Installer）更新一次。还不行就算「上课时老师帮你弄」。
- 公司的电脑不让装东西：不要一直试。讲「这台电脑被公司锁住了，请带一台自己可以装东西的电脑」。
- **Windows 刚用 winget 装完任何一样，不要在同一个对话里重新检查**：这个对话还找不到新装的工具，会一直显示 ❌，学员会以为没装成功。改成只讲下面这段，然后停：

  ```
  装好了。现在要做两件事，我才找得到它：
  1. 把 Claude 整个关掉（右上角的 X），再打开
  2. 开一个新的对话，再贴一次「帮我检查装好了没有」
  ```

  几样都缺的话，先一口气全部装完，再请他关掉重开一次，不要装一样关一次。
- 他在同一个对话里又讲「好了」或又叫你检查，而你刚装过东西：不要再查，把上面那段再讲一次。
- **Windows 的 Python 有两个叫法**：`python` 有时会先撞到微软商店的空壳，重开几次都一样。判断只看有没有印出 `Python 3.x` 这样的版本号（撞到空壳时什么版本号都不印，只有一段英文提示）。`py -3 --version` 有版本号，Python 就算 ✅，不用再叫他关掉重开；这个对话后面要用 Python 都打 `py -3`。
- **他已经关掉重开过一次，同一样还是认不到**：不要再叫他关第二次，会绕圈。这一样写成 ⏳「上课时老师帮你弄」，其他都好就照样讲「可以上课了」。
- 每一行只能是一个结果：✅ 就是用得到，不要写「✅ 装好了，但还没认到」这种。
- 你自己能装的（Pillow），先问一句「我帮你装，可以吗？」，他说好就直接装。
- Python、ffmpeg、Pillow 是搭画布、看片、剪辑才要的。只做角色卡、写剧本用不到。上课当天来不及，就讲「可以先上课，这一样下午才用到」。
- Node.js 是 `video-craft`（口播加花字、换画面）才要的。没有的话照装，装完一样要把 Claude 整个关掉再开。
- 剪映只在最后要自己细修时才用。没有不算 ❌，写成 ⏳「剪映：还没有，要细修时再装」。
- `video-craft` 里的 `tools/personmatte` 是 Mac 才用的，Windows 看到它不用管。
- `video-craft` 第一次剪片还会自己下载一些东西（几百 MB），要等几分钟。这个不在这里查，到剪片那一步才做。

## 第 3 步：studio 钥匙

用白话讲：「钥匙是一串密码，有了它我才可以帮你在 studio 里搭东西。」

- 看环境变量 `AIGOAL_API_KEY` 或 `AIGOAL_STUDIO_KEY` 有没有值。**只讲有或没有，绝对不把钥匙印出来。**
- 有的话，照 `../aigoal-studio/SKILL.md`「连不上的时候」那一节打一次不花点数的请求，看通不通。
- 没有：这不算没装好。讲「上课时才需要，到时候登入 studio.aigoal.ai，在 Billing → API Keys 建一把，贴给我就可以」。

## 第 4 步：要带的东西

问一次：

- 你的照片：正面、侧面、微笑露齿，各一张，原图、没修过
- 产品和店面的照片
- 一段 14 秒左右的语音（安静的地方，用平常讲话的样子）
- 电脑和充电器

## 讲结果

只用下面这个样子，不加别的：

```
你的电脑：Windows

✅ 剧组的帮手：都在
✅ Python
✅ Node.js
❌ ffmpeg：还没有（剪片时要用）
⏳ studio 钥匙：上课时再做

现在只要做一样：
把下面这一行贴给我，按 Enter
winget install Gyan.FFmpeg

做好了跟我讲「好了」，我再检查一次。
```

- 全部打勾：讲「可以上课了 🎉」，再教第一句：**「我要做我的 AI IP」**。
- 有缺的：只讲最要紧的一样。他讲「好了」就重新检查。
- 同一样试了两次还不行：不要再试第三次。讲「这一样上课时老师帮你弄」，把你看到的问题用一句白话写下来，请他截图带去。
- 用户讲「更新帮手」「装新版」：照课前安装页第 2 步那段话再做一次，新的会盖掉旧的，然后开一个新的对话。
- 你跑不了指令的地方（网页版）：照实讲「在这里我查不到你电脑装了什么，只能确认帮手在不在」。
