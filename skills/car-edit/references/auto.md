# 从车照到有声 MP4

以下操作都由助手执行。命令从 skill 根目录运行，job 是本项目独立的私有工作目录，不能混用其他学员或其他车辆的任务。生成前确认配置了本人的 AIGOAL_STUDIO_KEY、AIGOAL_API_KEY 或个人目录下的 .aigoal/studio-key。不得打印密钥。预备 Python 3.11+、ffmpeg、ffprobe。在独立虚拟环境安装 numpy scipy opencv-python-headless Pillow certifi。

## 1. 准备与预算

- 先用 get_schema 查询 music，若未启用则走下方音乐画布路径。先核对车照，按 [分镜](direction.md) 和 [接线](studio.md) 编写 job/brief.json。每镜用 photo 指定相对 job 的本地原照路径，替代 source。助手填写 name、shots、title、still、motion、edit。默认选 4–6 个真实可见的角度，少图时用同一张原照做不同景别。用同一套光向和一个有几何关系的接点。
- 执行以下命令。仅在直连音乐接口可用时执行 score.py。由助手按照车型创造曲名和 style.txt。音乐参数和时长在正式提交时保持相同。没有预算批准时，以下步骤只上传用户授权的车照、建画布和查询，不开始收费生成。

```sh
python scripts/shoot.py job prepare
python scripts/shoot.py job preflight image01 image02 image03 image04
python scripts/score.py job/music "曲名" job/style.txt --duration 32
```

- 查当前 Studio 模型和参考图费用。图、视频预检不保证返回点数，不能把估算当成硬上限。整批说明数量、预计费用、关闭同一画布自动保存的提醒。用户已授权的项目不重复问。只批准图时不要跑视频或配乐。若预估无法保证硬上限，先缩小范围或取得确切报价。

## 2. 已获授权后自动执行

- 以下编号和额度仅作示意。使用本次批准的节点和单次音乐额度。在同一项目里让配乐和出图并行。接口已启用时使用 music_quote、generate_music、music_status。请求 ID 在提交前落盘，服务器按实时报价核对。每次恢复使用原目录和同一条命令。禁止为了恢复任务换 ID 或删除提交记录。

```sh
python scripts/score.py job/music "曲名" job/style.txt --duration 32 --max-credits 本次获批音乐额度
python scripts/shoot.py job run image01 image02 image03 image04
```

- 助手逐张查看下载结果，淘汰或避开瑕疵。以 imageNN.result.json 的 result_url 填写 approved.json，格式见 [接线](studio.md)。每批视频最多三镜，只选合格首帧。首次预检后核对主照片、提示词、生成模式、版本及预算。保持同一批次运行。第二批按同样流程处理。

```sh
python scripts/shoot.py job preflight video01 video02 video03
python scripts/shoot.py job run video01 video02 video03
```

- 超时后重新运行原命令，只查询已经登记的节点。遇到失败、结果未写回或状态不明，先核对历史，不能重复提交。音乐遇到 unknown action 先检查 get_schema 的 music 段和部署状态。不得改用其他账号、替代歌曲或借用网页凭据。音乐生成独立记录在账户历史，不会自动改动旧音乐画布。

### 音乐画布后备路径

只有确认直连未提交、没有在途音乐任务时才切换。优先沿用当前项目的独立音乐画布。需要新建时，用 scripts/music.py 生成规格并通过 save_workflow 保存。核实网页已登录正确账户，纯音乐开关、实际风格输入、单次价格及返回版本数均符合授权。用已登录的 Studio 页面运行该音乐节点一次。一个任务返回两版时都保留。已完成则直接取回，遇到状态不明先查原任务。无法登录或核价就暂停收费部分。

```sh
python scripts/canvas_music.py WORKFLOW_ID hype job/canvas-takes
python scripts/autocut.py job/motion.json job/canvas-takes/tracks.json job/final.mp4 --plan-only
```

把 hype 换成实际节点 ID。取回脚本只读已完成的纯音乐节点，要求新目录，校验来源主机并生成带摘要的清单。已输出剪辑表后直接用 edit.py 渲染，勿再提交音乐。

## 3. 配乐、卡点与交付

- 助手逐镜看视频首中尾与接缝，记录实际可用范围。按 [剪辑表](edit.md) 写 job/motion.json，省略 music。每个 cut 用 beat 替换 end，填累计拍数。标题用 beats 替换 time。示例六镜累计拍为 6、9、12、15、19、24。整车推进、车标转方向盘、右舵全景、门板、灯角、车尾。按实际素材调整，禁止凭空添加内饰。新素材时从 result.json 取本地文件摘要和节点名，只有核实的镜头才设 approved。
- 运行下方命令。脚本用音频实际节拍和重音给不同候选段打分，选一段连续音乐，微调每刀，输出 job/final-edit.json 与成片。用 --plan-only 可先看切点。若音乐稀疏或存在倍拍误判，由助手检查波形和实际重音，改好剪辑表再调用 edit.py。禁止为改善节奏自行重扣音乐费。

```sh
python scripts/autocut.py job/motion.json job/music/tracks.json job/final.mp4
```

- 默认 60 fps，使用原始运动镜头插值。逐个看转场前后、核对原车细节与方向盘。听开头、落点和尾音，确认双轨时长。交付 MP4、原曲、剪辑表和画布链接。私有日志和密钥不进交付包。
