# OmniVoice：在自己电脑配音，不用给钱

OmniVoice 是一个开源的配音模型（k2-fsa）。给它几秒钟的录音，它就用那把声音念你打的字。在自己电脑跑，不上网、不扣 credit。

## 什么时候用

| 情况 | 例子 | 怎样做 |
|---|---|---|
| **真影片的 B-roll 要加旁白** | 拍了店里、工地、产品的片，没有讲话 | 写旁白稿 → 用自己的声音念 → 放上去 |
| **一句念错，只补那一句** | AI 影片把品牌名、地名念错 | 只重配那一句，贴回原来的位置 |
| **改了一句台词** | 价钱改了、日期改了 | 同上，不用整支片重跑 |
| **不是人的角色** | 会讲话的虫、动物、产品 | 出片不给它声音，后制配上去 |

不适合：要对嘴的镜头（脸对着镜头讲话）。嘴形是影片模型出的，后配的声音对不上嘴。那种要重跑那一段影片。

## 哪些电脑跑得到

| 电脑 | 可以吗 |
|---|---|
| Mac，M1 以上 | 可以。2026-12-18 在 MacBook 试过：5 秒的旁白，等 28 秒 |
| Windows，有 NVIDIA 显卡 | 应该可以，**我们没有试过** |
| Windows，没有 NVIDIA 显卡 | 只用 CPU，会慢很多，没有试过 |
| Intel 的旧 Mac | 不建议 |

电脑跑不动、或者不想装：用 studio.aigoal.ai 的 AI Avatar 存声音（免费），AI Voice 出声音（扣 credit）。照 `../../aigoal-studio/SKILL.md` 拿指南。

## 第一次装（一次就好，要下载约 2.3G）

```bash
uv venv --python 3.11 .venv
uv pip install torch==2.8.0 torchaudio==2.8.0 omnivoice soundfile
```

- 下载模型报 `receiver dropped`：前面加 `HF_HUB_DISABLE_XET=1` 再跑。
- Windows 有 NVIDIA 显卡的，torch 要装有 CUDA 的版本，`device_map` 写 `"cuda"`（没试过，跑不动就照实讲）。

## 怎样跑

```python
import torch, soundfile as sf, numpy as np
from omnivoice import OmniVoice
m = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="mps", dtype=torch.float32)  # Windows NVIDIA: "cuda"
a = m.generate(text="要念的那一句", ref_audio="参考声音.wav", ref_text="参考声音里讲的原话", num_step=32, speed=0.9)
a = a[0] if isinstance(a, (list, tuple)) else a
sf.write("出来.wav", np.asarray(a).squeeze(), 24000)
```

## 参考声音

- **4 到 10 秒**，一句完整的话，安静、没有音乐。
- `ref_text` 要打参考声音里**真的讲的那一句**，一个字都不要差。
- 只用自己的声音，或者对方讲明可以的声音。

## 要补同一支片里的一句

- 参考声音**从那支片本身剪**一句干净的，出来才接得上。
- 补的那一句，前后各带半句一起念，再剪中间那一段，语气才顺。
- 贴回去以后，听接口那两下有没有跳。

## 试过知道的毛病

- **句子开头的轻音会被吞**（「你下课才回」变「下课才回」）。开头垫一个字：「可是」「其实」。
- **句子中间夹英文常念怪**。旁白写成大马人会讲的中文，英文留在画面的字上。
- 原速常常太快，`speed` 先用 0.9，还是快就 0.82。
- 一次念一句。一句出来先听，再念下一句。

## B-roll 加旁白，一步一步

1. 看 B-roll 有多长。旁白一秒大约 4 到 5 个字，30 秒就是 120 到 150 个字。
2. 照 SKILL.md「配音稿」那 5 条把稿改成念得顺的。
3. 一句一句出声音，存进 `6-声音/`。
4. 把 B-roll 原来的声音关小，旁白放上去；画面照句子换。
5. 交给剪辑（`../../ip-8-editor/SKILL.md`）加字幕。
