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

它会照拍子、照味道，**不一定照秒数**。实测「优雅」叫它前四秒几乎不要有声音，它一开口就有鼓；「高级」叫 60 秒，出来 32 秒和 42 秒。所以每一首都要量过才排镜头。

## 出来以后先量，再排镜头

```bash
python3 "<本技能目录>/scripts/beat.py" 配乐-酷-1.mp3 --bpm 140
```

- 叫 Suno 做几拍，就写 `--bpm` 几拍。慢半拍的歌不写，会认成三分之二的速度（140 认成 93），整支片的刀就全部切歪。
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

**每一个转场、每一组大字都要有一声**，脚本会自己配，照落地那一格放，不用自己算。

- 有剪映的 `lg-` 音效文件夹，写 `"sound": {"sfx_dir": "…"}`；没有就用脚本自己合成的，一样会响。
- 大字一组是两声：前面一口气（很轻的 whoosh），落地那格一下。每一款字配哪一声，看 [type-styles.md](type-styles.md)「每组字都有音效」。
- 飞过去、甩镜头是「呼」一声，最响那一刻对准刀口。重击另外加一声低音和一点 glitch。
- 自己加一声：`"sound": {"sfx": [{"at": ["镜头 id", 1.2], "role": "neon"}]}`，或者 `"src": "自己的音效.mp3"`。可以用的 `role`：whoosh、zoom、boom、hit、pop、tick、ding、scan、shine、glitch、rise、fly、land、punch、deep、neon、swish、tap、air。
- 只有环境声也很贵：水声、鸟、脚步、开门。素材本身有声音就留着，比音乐小很多。
- 太吵就先减小字的声音，不要减重击。`sfx_db` 可以整批加减。

## 交片前

渲完会印出「讲话的时候音乐比人声小多少」，11–16 dB 刚好。`check_film.py` 会量全片响度（−14.5 LUFS 左右）、哪几组字没有音效。

**你听不见，只能量。** 一定跟用户讲清楚：拍子、大小声、有没有对准都量过了，好不好听要他自己听一次。
