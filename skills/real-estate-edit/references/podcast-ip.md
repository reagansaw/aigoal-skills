# AI 数字人：坐着讲、像 podcast 那样剪

用户说「像 _k.elsie 那样」「AI IP」「数字人分享」「podcast」就读这份。

那种片好看，八成是剪出来的：**一台机、一面纯色墙、一个人讲话**，全部变化来自推近、换字、停顿。所以 AI 数字人很适合，只要生成一个稳稳坐着讲的人，其他用后期做。

## 先定这个人是谁

- **只用用户自己的角色**：他自己的脸和声音（本人同意），或者他自己设计的虚拟人物。不可以做得像参考片那位真人，名字、脸、声音、台词都不可以。
- 要有三样：角色卡（正面大头加全身）、10–15 秒的参考声音、一套固定的衣服。没有角色卡就先用 `../character-sheet/SKILL.md` 做。
- 每一集同一面墙、同一套衣服、同一款字。观众靠这三样认出是同一个人。
- 发布时打开平台的「AI 生成内容」。

## 生成一段坐着讲的

用 `studio_property.py` 就可以，素材单照这样写。一张图 0.13 点，一段影片 5 秒 3 点、10 秒 5 点、15 秒 8 点（2026-12）。先跑图、看过，才跑影片。

```json
{"name": "AI IP · 第一集",
 "images": [{"id": "坐着讲", "from": ["角色卡.jpg"], "prompt": "Picture 1 is a character sheet of one person: 【长相、头发、衣服写一次】. Keep exactly the same face, hair, make-up and clothes. Make one single photograph of this person as the guest of a podcast. Sitting in front of one plain, completely empty wall painted 【墙的颜色】, evenly lit, nothing on it. Three-quarter view: face and shoulders turned about thirty degrees towards the right side of the picture, eyes looking at a person who sits just outside the right edge, never into the lens. Relaxed, attentive, lips closed. Medium close-up from the chest up, camera at eye level, long portrait lens. The top of the head is at 27 percent of the picture height, so the left third and everything above the head is only empty wall. A matte black podcast microphone on a thin black arm comes in from the lower right corner and stops in front of the collar, well below the chin; it never covers the face. Large soft key light from the right, gentle shadow on the other cheek, a thin warm rim light on the hair. Real photo, natural skin, natural colour. No text, no logo, no borders."}],
 "clips": [{"id": "讲", "move": "talk", "who": ["@坐着讲"], "voice": "参考声音.mp3", "sec": 10, "look": "right",
   "lang": "Mandarin Chinese with a natural Malaysian Chinese accent", "tone": "calm, low, sure of herself, like telling a close colleague something, small pauses between the sentences",
   "shots": [{"cam": "Chest up, exactly like @image1, camera locked, no zoom, the wall behind never changes",
     "say": [[0.2, 2.3, "【第一句】", "small slow shake of the head"], [2.6, 3.8, "【第二句】", "small shrug"]]}]}]}
```

- `look` 写眼睛看哪一边：`right` 就是看镜头右边的人。不写就是看镜头。**看旁边才像 podcast，看镜头就变成广告。**
- 影片的机位锁死，不要叫它推近。推近留给剪辑做，才对得准那个字。
- **墙的颜色决定整支片**：深绿、砖红、奶茶、深蓝，挑一个跟头发、衣服分得开的。全部字和关键词的颜色都从这面墙、这个人身上取。
- 讲的话每一句 5–10 个字，句子之间留 0.3–0.5 秒，后面才切得开。中文一秒 4–5 个字。10 秒刚好 5 句。
- **头上面要空出画面的四分之一以上**，大字全部放那里。生成的图头太靠上，就在 `cam` 写 `"y": [0.05, 0.05]` 把画面往下挪，纯色墙看不出来。

## 剪：两种字轮流来

量了三支（21–31 秒），都是同一个排法：**重点句叠一团大字 1.5–2.5 秒 → 平静的句子只有小字 → 又叠一团**，一半一半。

| | 重点句 | 平静的句子 |
|---|---|---|
| 写法 | `hero`，`style: 口播` | `talk` |
| 样子 | 2–5 行叠在一起，一大一小，一个词上色 | 一次一两个词，白色，很小，正中间 |
| 位置 | `"place": "head"`：头上面，头发挡住一点点。头上面没有位，就换去旁边空的那一边 | 永远同一个位置，写死 `"y": 0.20` |
| 出来 | 从旁边冲进来，0.17 秒停稳，之后慢慢再放大一点 | 直接换，没有动作 |
| 走 | 整团往右甩掉，下一团从左边进来 | 直接没有 |
| 声音 | 每个词一声很轻的 whoosh，底下慢慢涌上来一层低音，字收掉它也收掉 | 只有人声，干干净净 |

低音和 whoosh 脚本会自己放，不用写。**没有一直铺着的歌**，这是它听起来贵的原因。

一段 10 秒的素材剪成 5 刀，整份可以改的范例在 [plan-example-podcast.json](../assets/plan-example-podcast.json)。头两刀长这样：

```json
{"style": "口播", "tint": "#eaa36c", "bpm": 60, "shots": [
  {"id": "没人看", "src": "讲.mp4", "in": 0, "span": 2.56, "sec": 2.56, "ramp": "flat", "mute": true, "person": true,
   "cam": {"z": [1.0, 1.03], "at": [0.5, 0.27]},
   "text": [{"type": "hero", "lines": ["你拍的", "property 片", "*没有人看*"], "ats": [0.38, 0.84, 1.54], "place": "head"}]},
  {"id": "不是", "src": "讲.mp4", "in": 2.56, "span": 1.48, "sec": 1.48, "ramp": "flat", "mute": true, "person": true, "cut": "cut",
   "cam": {"z": [1.17, 1.19], "at": [0.5, 0.27]},
   "text": [{"type": "talk", "y": 0.20, "words": [[0.24, "不是"], [0.5, "屋子不美"]]}]}]}
```

- **推近当换镜头用**：同一段影片，第一句 1.0、第二句 1.17、重点句 1.34、再退回 1.1、最后 1.24。刀切在句子跟句子中间那段没有声音的地方。每一段里面再慢慢推 2–5%，画面才不会死。
- **推近的中心 `at` 写头顶那一点**（上面是 0.27）。这样脸变大，头上面的空位不会变小，字才放得下。写脸中间的话，推两次头就顶到画面上边了。
- `ats` 每个词写他讲到那个词的那一秒，用转写拿：`../video-craft/tools/audio/transcribe.py`。早一格可以，迟就不行。
- 声音只放一条，从头到尾不切，画面自己切。这样换画面的时候声音不会断。
- **上面不动、下面一直换**最好记：头上面固定三个字，胸前那行换三次答案。
- 同一个句子骨架重复三次（「不是…是…」「最…的人」），观众会等第三次。
- 每一团只有一个词上色，全片同一种颜色。最后一句那个词要最值得记。
- 手画的圈、箭头、打勾可以有，一支最多一次。

## 讲什么

一支只讲一件事，20–30 秒，照这个次序：

1. **第一句戳到他**（2 秒，叠字）：他正在做、但没有用的那件事。
2. **不是你想的那个原因**（小字）。
3. **真的原因**（叠字，全片最大那个词）。
4. **换一个做法**，讲到画面出来（小字，慢下来）。
5. **最后一句收掉**，不要讲「记得 follow 我」。笑一下，停半秒。

不要编数字、不要编客人的故事。没有真的案例就讲道理，讲得很具体就好。

## 两个人对谈的版本（更优雅）

- 三个景别轮流：两个人全景、各自半身。灯暗一点，颜色淡一点。
- 大字用 `换体` 或 `海报` 的细斜体衬线，放头后面；胸前接下去的词用同一款、纯白。
- 讲话的小字跟人走颜色：一个人浅黄，一个人白。
- 底下的音乐很小（比人声小 25 dB 以上），只有片尾名字出来那一下大声。
- 片尾：一个深色底，一行衬线大写名字，没有别的。

## 出片前看

- 脸是不是同一个人？拿第一格、中间、最后一格跟角色卡摆在一起看。
- 嘴型对得上吗？大字、小字的词，跟他真的讲出来的一样吗？转写一次对一次。
- 把声音关掉，只看叠字那几团，讲得出这支片在讲什么吗？
- 麦克风、手、耳环，有没有哪一格忽然变形？有就把刀移去别的地方，或者用推近裁掉。
