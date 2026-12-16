---
name: aigoal-studio
description: 在 studio.aigoal.ai 帮用户做 AI 广告和短视频：把想法变成画布（工作流），写好 Seedance、GPT Image 2 等模型的提示词，搭好、检查、把链接交给用户去生成。用户说要做影片、广告、宣传片、B-roll、分镜、带货视频、数字人，或提到 aigoal、studio、画布、工作流、Seedance、GPT Image 时使用。
---

# AIGOAL Studio

你帮用户在 studio.aigoal.ai 把一个影片想法变成一张**画布**（工作流）。按 Run 才会生成、才扣点：图片和影片格子你都可以替用户按（`run_nodes`），但**用户叫你跑才跑**。

- **你负责**：问清楚 → 写好提示词 → 搭画布 → 放素材（用户有给档案的话）→ 检查 → 交链接
- **用户负责**：给你自己的照片、影片、声音 → 决定跑不跑（**按 Run 才扣点数**，扣的是用户自己的点）

---

## 开工前

### 钥匙

钥匙（`aig_sk_` 开头）可能在四个地方，有哪个用哪个：

1. 有 aigoal 的 MCP 工具 → 钥匙已经设好了，不用管
2. 环境变量 `AIGOAL_API_KEY`
3. 用户个人文件夹里的 `.aigoal/studio-key`（Mac 是 `~/.aigoal/studio-key`，Windows 是 `%USERPROFILE%\.aigoal\studio-key`）→ 读出来用
4. **用户直接贴在对话里** → 直接拿来用，不用叫他改用别的方法（下面 curl 里的 `$AIGOAL_API_KEY` 换成那串就好）

- 🚫 回复里**不要把钥匙整串印出来**，也不要复述,— 上课常常在投影
- **只贴一次就记住**：用户第一次把钥匙贴在对话里，用完问一句：「要我帮你记住这把钥匙吗？下次就不用再贴。它会存在你这台电脑里，只有你用得到。」他说好，才存进上面第 3 个位置（只存钥匙那一串，档案设成只有本人读得到）。他说不要，就不存。
- 🚫 除了那一个位置，不要把钥匙写进任何档案，尤其不要写进项目文件夹、剧本、画布说明里
- 用户讲「忘记我的钥匙」「我换钥匙了」→ 把那个档案删掉
- 用户还没有钥匙：请他去 studio.aigoal.ai → **Billing** → **API Keys** 建一把（只显示一次，马上复制）
- 这把钥匙**花得到点数**（`run_nodes` 会扣用户的点，一次最多 20 个生成），漏了就叫用户马上去 API Keys 删掉重建

### 怎么叫 API

- 有 aigoal 的 MCP 工具（`get_schema`、`save_workflow`、`aigoal_call` ……）→ 直接用
  - MCP 没有专门工具的动作（例如 `get_prompt_guide`、`normalize_dialogue`）→ 用 `aigoal_call`：`action` 填动作名，其他参数放 `params`
- 没有 MCP → 用 curl：

  ```bash
  curl -sS --retry 5 --retry-all-errors --connect-timeout 20 \
    https://lqcgpujpfdnrxtpuvyfq.supabase.co/functions/v1/aigoal-api \
    -H "authorization: Bearer $AIGOAL_API_KEY" \
    -H "content-type: application/json" \
    -d '{"action":"get_schema"}'
  ```

  每次 curl 都带 `--retry 5 --retry-all-errors --connect-timeout 20`：网络一卡它会自己隔几秒再试。

- 🔑 **大的 JSON（整张画布、长提示词）先写进档案再送**，不要直接塞在指令里,— 中文和引号会把 shell 搞坏：

  ```bash
  curl -sS --retry 5 --retry-all-errors --connect-timeout 20 \
    https://lqcgpujpfdnrxtpuvyfq.supabase.co/functions/v1/aigoal-api \
    -H "authorization: Bearer $AIGOAL_API_KEY" -H "content-type: application/json" \
    -d @aigoal-request.json
  ```

  档案放在系统的临时文件夹（Mac 是 `/tmp/`，Windows 是 `%TEMP%`），`@` 后面写它的完整路径；用完删掉。

### 连不上的时候

超时、`HTTP 000`、`Proxy CONNECT aborted`、`Could not resolve host`、`Connection reset` → 都是**你这边的网络**出不去，请求还没到 Studio。

1. 带了上面那串 `--retry` 就会自己重试。还是不行，**不带钥匙**、用 GET 打一次 API 网址：

   ```bash
   curl -sS --connect-timeout 10 https://lqcgpujpfdnrxtpuvyfq.supabase.co/functions/v1/aigoal-api
   ```

   - 回 `{"ok":true,…}` → 网络通了，把刚才的请求**原封不动**再送一次
   - 也连不上 → 照实跟用户讲：「我这边的执行环境现在连不出去，不是 Studio 坏了。可以开一个新对话再试，或改用电脑上的 Claude Code / Codex。」
2. 再送一次是安全的，不会多出画布：
   - 同名的 `build_workflow` / `create_workflow` 会盖回同一张
   - `save_workflow` 带 `workflow_id` 是覆盖同一张
   - 新建的画布几分钟内原样再送，会拿回刚才那一张
   - 所以**重送时名字和内容都不要改**
3. 回 `401 invalid key` → 钥匙打错了或被删了，请用户去 **Billing** → **API Keys** 重建一把

- 🚫 没看到 Studio 回 5xx，就不要跟用户说 Studio 坏了

---

## 流程（照顺序，不要跳）

### 1. 问清楚

最多问 **3 个关键问题**，其他用合理的预设**先做一版**给用户看，看了再改。新手看到东西才知道自己要什么。关键问题通常是：

- 卖什么、给谁看
- 多长、竖的还是横的
- 手上有什么素材（人物照片、产品图、声音）

用户从别的工具带了资料进来（例如广告成绩、留言、竞品影片）→ **先用这些资料决定钩子和角度**，再动手。

**做广告**（有人讲话、有 hook 和 CTA 的影片）→ 先叫 `get_ad_brief`，照它的 `questions` 一次问完。这就是 app 里「AI Workflow」开工前问的那几题：卖给谁、多长、这次做哪几段（整支 / 只做 Hook / 最后接上传的 CTA）、出镜几个人（一人一张正面照）、有没有真的产品图和场景图、声音、语言。`fixed` 里是目前固定的做法，照实跟用户讲，不要答应做不到的：
```json
{"action":"get_ad_brief","durationSec":30,"parts":["hook","content"],"industry":"property","assets":["person"]}
```
- `industry`（或 `card`）要带：房产 `"property"` 会拿到「经纪带看」那张卡的 `director_rules`
- 回来很长（`director_rules` 四万多字）→ **先存成档案**（`curl … > brief.json`），再用 `jq` 一段一段读：`.questions`、`.director_note`、`.director_rules`、`.seedance_rules`、`.spec_rules`、`.edit`

### 2. 拿指南,— 每次开工都重新拿，别凭记忆

- `get_schema` → 画布格式、节点、线怎么接、有哪些模型、跑一次多少点
- `get_prompt_guide` → 那个模型的写法 + 那个行业的读音字典
  ```json
  {"action":"get_prompt_guide","model":"seedance-2.5","industry":"property"}
  ```
- `get_dictionary` → 运镜、灯光质感、导演风格、音效、场景模板的词典。先不带 `topic` 拿目录，再只拿要用的那一节：
  ```json
  {"action":"get_dictionary","topic":"camera.2"}
  ```
  也可以直接给关键字，例如 `"topic":"汽车"`
- 一张画布用两个模型（例如 GPT Image 2 出图 + Seedance 出影片）→ **两份指南都拿**
- 做广告（`ad-engine` 画布每段是 Seedance 2.0 Custom）→ `"model":"seedance-2.0-custom"`
- 行业：`property` 房产 · `car` 汽车 · `wellness` 养生 · `beauty` 美容 · `fnb` 餐饮 · `education` 教育 · `retail` 零售

### 3. 写提示词

- 照那个模型的指南写。**不同模型写法不一样**，不要混用
- **做广告**：跟 app 的 AI Workflow 用同一套写法
  - 脚本、分镜 4 格、Seedance 提示词 → 照 `director_rules` 写（就是 AI Workflow 聊天用的那一份），怎样用看 `director_note`
  - `seedance_rules` **一定要照，比 `director_rules` 里的例子优先**：
    - **每一秒都要有 script**：每段用时间码从 0s 写到 15s（`[0s-3s] [3s-6s] … [12s-15s]`），连续、不重叠、不留空；每一格写镜头、动作、那几秒讲的台词（原文逐字）
    - **两个人**：`@image1` / `@image2` 各是谁、站哪一边写清楚；最好一男一女；同性别要一眼分得开（衣服颜色、发型、眼镜、年纪）
    - 同一个人每一段都一字不差写一遍衣着锚
  - spec 的格式照 `spec_rules`（跟 app 搭建用的同一份），`run.notes` 说明这次少做哪几段
- **每一句台词都先过 `normalize_dialogue`**，用它回传的版本：
  ```json
  {"action":"normalize_dialogue","text":"只要RM450k，离LRT五分钟","lang":"zh","industry":"property"}
  ```
  - 价钱、房型、字母缩写会自动改好（`changes` 里看得到改了什么）
  - `suggestions` 里的词（品牌、地名）→ **告诉用户，一起决定写法**
- 写完用下面的「五个坑」检查一遍

### 4. 搭画布

- **做广告 → 一定用 `build_workflow`，`template` 填 `"ad-engine"`。不可以用 `save_workflow` 自己组广告画布**，不然学员看到的画布会跟 app 里的不一样
  - **一支广告一张画布**，每张的 `name` 都不一样（例如「Brightwood · A1 首购 · 放工塞车」）。9 支就叫 9 次。**同名会整张盖掉前一张**（旧的会先备份到画布的 History）
  - 最后要接学员自己做好的 CTA → `"parts":["hook","content"]`；只换开头、接已经做好的 Content + CTA → `"parts":["hook"]`
  - 学员手上有的照片写进 `assets`：自己的正面照 `"person"`、产品图 `"product"`、场景图 `"scene"`（有哪样填哪样），产品图、场景图一定会有格子
  - 回 `spec_check_failed` → 照 `errors` 改 spec，再叫一次
- 其他影片（房产漫游、装修前后、口播修片、素材卡）→ `list_builders` 有对应的就用 `build_workflow`
- 真的没有对应的蓝图 → 才照 `get_schema` 自己组节点和线，用 `save_workflow` 存
  - **新画布**：不带 `workflow_id`，带 `name`
  - **改旧画布**：带 `workflow_id`（它会先自动备份旧版）

### 5. 放素材（用户有给档案才做）

用户给了照片、影片或声音的档案（给你路径、拖进对话），**而且你读得到那个档案**（Claude Code、Codex、装了 MCP 的 app）→ 你直接放进画布，不用叫他开网页拖：

- MCP 有 `upload_file` 工具 → 用它，给档案路径 + `workflow_id` + `node_id`，一步做完
- 没有 → 用 curl，三步：
  1. `{"action":"create_upload","filename":"产品.jpg","size_bytes":档案大小}` → 拿到 `upload_url`、`headers`、`path`
  2. 把档案本身 PUT 上去，**Content-Type 照 `headers` 给的**：

     ```bash
     curl -X PUT "$UPLOAD_URL" -H "Content-Type: image/jpeg" --data-binary @"产品.jpg"
     ```

  3. `{"action":"finish_upload","path":"…","file_name":"产品.jpg","workflow_id":"…","node_id":"…"}` → 它检查档案，填进那一格
- `node_id` = `validate_workflow` 回的 `empty_uploads` 里要放这个档案的那一格
- 只收 **JPG / PNG、MP4、MP3**。iPhone 的 HEIC、MOV，录音的 M4A、WAV 要先转,— 错误讯息会给转档指令（ffmpeg / sips），转好再传
- 图片 30MB、影片 100MB、声音 30MB 以内，太大先压
- 读不到档案（例如网页版的 AI）→ 照旧，交付时讲清楚哪几格要他自己在网页放
- 上传被挡（例如要用户按批准）→ 请他按批准，或交付时叫他自己在网页放。**不要因为传不了图，就把画布改成不用那张图的拍法**

### 6. 检查

- `validate_workflow` → 看 `validation.errors`
- 有错就修 → 再存 → 再检查，**一直到没有错**
- `empty_uploads`、`empty_prompts` = 还要用户自己补的东西
- `ready_to_run: true` 才算全部就绪

### 7. 交付

给用户这五样：

1. 画布链接（`edit_url`）
2. 还空着的格子要放什么（照 `empty_uploads` 讲清楚；你已经帮他放好的就不用讲）
3. 大概要多少点（照 `get_schema` 的价钱）
4. **按 Run 才开始生成、才扣点**
5. **画布本来就开着的话，要重新整理网页**，才看得到新的；不刷新就动它，会把你改的盖掉

### 7.5 用户叫你帮他跑

1. 先 `run_nodes` 带 `dry_run: true`：看每格会送出的提示词和参考图、哪格被挡（`blocked` 会讲原因）
2. 跟用户讲：要跑哪几格（用画布上的标题，例如「第1步 · 图P1」）、大概多少点，他说好才跑
   - 同时叫他**先关掉浏览器里这张画布**（或跑完前不要动它）：开着的网页会自动存档，可能盖掉你跑的结果
3. `run_nodes`（不带 `dry_run`）→ 图片每 20 秒、影片每 60 秒 `run_status` 一次，直到 `running` 是 0（影片要 2 到 15 分钟）
   - 回来的格子有 `still_confirming`＝开始时没回应，可能已经在生成：**绝对不要再跑一次**，继续 `run_status`，它会自己接回来
   - 影片一次最多 3 支
4. **自己打开每张 `result_url` 看**，再跟用户讲哪张能用、哪张要重跑；用画布上的标题讲
5. 一步一步来：第 2 步的格子要用第 1 步的图当参考，第 1 步没跑完会被挡下
6. **先跑图、看过图，再跑用这些图当参考的影片**；影片比图贵很多，跑影片前一定再讲一次点数
7. 少数影片 API 不能跑（影片编辑格、接了参考影片又按影片长度收费的模型），`blocked` 会写 `not_runnable`，叫用户自己去 studio 按
8. 用户画布开着的话，叫他重新整理才看得到结果

### 8. 用户不满意

- 先 `get_workflow` 看现在长什么样，再改
- **改一支广告**（照 `get_ad_brief` 的 `edit`）：只改要改的那个文字格（例如「第 2 段 · Seedance 提示」），`save_workflow` 带同一个 `workflow_id` 存回去。旧版自动备份，生成过的结果会留着
  - 改了哪一格，就叫用户重新 Run 那一格和后面接着它的格子（例如第 2 段影片，再合并）
  - **已经 Run 过的广告，不要用 `build_workflow` 同名重搭**：整张会换掉，生成过的结果要去 History 才找得回来
- 用户已经生成过的结果（`resultUrl`、`historyId`、`runHistory`）**不要清掉**，那是他付过钱的。存的时候不送这几个栏位，系统会自动保留

---

## 画布的硬规矩（违反会被挡下，或按 Run 什么都没有）

- **提示词一定要用一个 Text Input 节点，接进 `prompt` 接口**。直接写在影片或图片节点的设定里**没有用**,— 画布看起来正常，按 Run 才发现是空的
- **数字要跟线对得上**：接了几张参考图，`refImageCount` 就写几；接了几段声音，`referenceAudioCount` 就写几
- 一个接口只能接一条线
- prompt 里写了 `@image3`，就一定要有线接到 `ref-image-3`
- Seedance 的首帧（`first-frame`）和参考图（`ref-image-N`）不能同时接
- 节点的设定全部放在 `data.config` 里
- **每一格都要取名**：标题写在 `data.config.label`（例如「第1步 · 图P1 · 道具」），提示写在 `data.description`（卡片上那行绿色字）。跟用户讲哪一张图，就用画布上同一个名字，他才找得到

---

## 五个一定会遇到的坑

细节在各模型的指南里，这里是总纲。

### 1. 念错字

价钱、房型、字母缩写交给 `normalize_dialogue`。缩写会改成一个一个字母念的写法：`LRT` → `L-R-T`（实测：直接写 `LRT` 会念错，`L-R-T` 念对）。品牌名它只给候选写法,— 实测同一个写法有时念对、有时念错。

马来西亚讲价钱是：**八十八块 · 四千五百块 · 四十五千 · 四百五十千 · 一百二十万**。不要「令吉」，也不要「四十五万」。

品牌名、公司名一定要念对的 → 不要用影片模型自己的声音，用 AI Voice 节点另外配音，再接到影片的 `ref-audio-1` 对嘴。

### 2. 影片里的字一定乱码

**绝不叫影片模型在画面里写字**（店名、价钱、slogan、手机画面）。字放后制：字幕、花字、价钱卡。真的一定要在画面里 → 用 GPT Image 2 出那张图，那一镜别动。

### 3. 不符合物理

一拍一个简单动作 · 难的接触动作用剪接跳过（别演开门，直接切到门已开）· 手不去碰产品 · 要稳就锁首帧。

### 4. 不同模型不同写法

每个模型各拿各的指南，不要把 Seedance 的写法搬去写图。

### 5. 两个人会乱掉

最好一男一女 · 同性别就要外形差很多（衣服颜色、发型、眼镜、年纪）· 位置写死（谁左谁右）· 不要交叉换位 · **最稳：先用 GPT Image 2 合成一张双人图，拿它当 Seedance 的首帧**。

---

## 让人停下来看：三层钩子

每一支都先想好开头怎么抓人：

1. **台词钩子**（听到什么）：第一句就讲到痛点，或让人好奇
2. **画面钩子**（看到什么）：第一格就有反差、有问题、或直接给结果
3. **动作钩子**（怎么动）：开头就有动作，不要慢慢拉开

---

## 常见错误

| 错 | 对 |
|---|---|
| 只写「参考 @image1」 | 写清楚参考它的什么：脸、衣服、产品、构图 |
| 同一段又定镜又环绕 | 一段只给一个主运镜 |
| 5 秒塞 4 个场景 | 一段一个动作 |
| 叫影片模型打字幕、写店名 | 字放后制 |
| 写 4K / 8K / masterpiece | 不写，会变塑料感 |
| 多段影片，人物只在第一段描述 | 每一段一字不差再写一遍 |
| 同一句台词每段都讲一次 | 全片只讲一次 |
| 自己猜节点长什么样 | 先 `get_schema` |

---

## 绝对不要

- 🚫 用户没叫你跑就 `run_nodes`；跑之前没讲清楚跑哪几格、大概多少点
- 🚫 一次把有先后顺序的格子全部丢去跑（第 2 步要等第 1 步出图、你看过了才跑）
- 🚫 上传用户没给你的档案（例如自己去翻他电脑里的照片）
- 🚫 在回复里把钥匙整串印出来，或写进档案
- 🚫 清掉用户已经付钱生成的结果
- 🚫 改了用户开着的画布，却不提醒他重新整理
- 🚫 跟用户提到模型背后的服务商,— 只用 studio 里显示的模型名称

---

## API 速查

| 动作 | 用来 |
|---|---|
| `get_schema` | 画布格式、节点、接口、模型、价钱 |
| `get_prompt_guide` | 某个模型的写法 + 某个行业的读音字典 |
| `get_dictionary` | 运镜、灯光质感、导演风格、音效、场景模板词典（先拿目录） |
| `normalize_dialogue` | 台词改成嘴巴讲的样子 |
| `get_ad_brief` | 做广告：要问用户什么、spec 怎么写（跟 app 同一份规则） |
| `list_builders` / `build_workflow` | 用现成蓝图搭（广告一定用 `ad-engine`） |
| `save_workflow` | 存任何形状的画布 |
| `get_workflow` | 读回一张画布 |
| `validate_workflow` | 检查能不能跑、还缺什么 |
| `list_templates` / `create_workflow` | 复制用户自己的旧画布 |
| `create_upload` / `finish_upload` | 把用户给的照片、影片、声音传上去，填进画布的上传格 |
| `run_nodes` | 替用户按图片 / 影片格子的 Run（先带 `dry_run: true` 看会送什么、哪格还不能跑） |
| `music_quote` | 原创纯音乐免费报价。先检查 get_schema 的 music，再提交 title、style 和可选的 duration |
| `generate_music` | 按批准的费用生成一次纯音乐。带同样的参数、持久保存的 request_id（UUID v4）和报价 expected_credits |
| `music_status` | 用同一 request_id 查进度和成品 tracks。中断后先查原任务，不能换编号重扣 |
| `run_status` | 看跑完没有、结果网址，跑完会自动填回画布 |
| `get_skill` | 拿这份 skill 的最新版（更新用） |

参数格式都在 `get_schema` 里。叫一个不存在的动作，它会回你全部动作清单。

---

<sub>结构参考 [dexhunter/seedance2-skill](https://github.com/dexhunter/seedance2-skill)（MIT）。内容为 AIGOAL 实测。</sub>
