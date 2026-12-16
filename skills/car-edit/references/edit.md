# 用音乐组织动作

## 原创 Hype BGM

用 Studio AI Music API 请求原创纯音乐。写出速度范围、一个能重复的短动机、鼓的音色、第一次落点、抽空和最后收尾。按车的气质重新写主题。例子可用于夜间性能感车片。

> Original instrumental. 128 BPM in F minor. A three-note metallic synth call immediately, then a short inhale into tight UK bass drums. Punchy clipped kick, syncopated gritty bass, short dry rim hits. One beat of silence before a clean second drop. Repeat the three-note hook and end on a hard stop with a short room tail. No vocals, producer tags, engine loops or long intro.

选能在前一秒立住、主拍清晰、留得出停顿的连续片段。不要默认输出符合提示里的 BPM。自动选段和渲染用 autocut.py。单独诊断时运行 `python scripts/beats.py track.mp3 > pulse.json`。输出为候选 BPM、脉冲偏移、集中度和 [秒, 相对强度] 列表。低集中度、有半拍或倍拍歧义、段落变速时用耳朵与波形定点。副歌首拍不一定是第一处尖峰。

## 卡点

先放一个能一眼认车的主镜。按音乐决定长短拍，避免每拍都切。可用的 24 拍结构为整车和头灯 4 拍、格栅接方向盘 4 拍、右舵布局和金属细节 6 拍、车尾和高光 6 拍、整车停稳 4 拍。用真实音乐时间减去选段起点，记下每刀累计秒数。无关的镜头可以删除。整车可留两秒，细节约半秒。结尾要有完整动作和声音落点。

- 圆形匹配用两个接近的中心和直径。先追踪或裁切对位，出镜端加速，入镜端减速。iris 在切点两边各借约 95 毫秒，两镜同时运动。match 只交叠约 90 毫秒，适合两侧纹理也对得上的接点。wipe 用前景暗边擦过接缝。错位改用硬切或遮挡。
- 甩镜用同方向的背景运动接续。让高速度集中在接点两侧约 4–7 帧，速度峰值带方向模糊，车身重新清晰就撤掉。避免车身、徽标和仪表被光流拉弯。需要绕行的镜头要有真实视差。方向相反的素材仅在静止且物理动作可逆时倒放。禁止水平翻转。
- 小车藏进反射时，用下一镜的车身遮罩，跟踪灯罩或车窗边缘，在切点前放大到下一镜同一位置。每支片选一次即可。不要生成两辆车。
- Hero Text 在车顶上方或地面留白处。品牌小字稳定，车型大字依亮度选冷暖色带。不要盖车标、车灯和轮圈。字随出镜退出，清晰展示不必全程打字。指定白字 Difference 时用 difference。必要时只留一个片尾字。
- 原创音乐只铺一次。保留一两个显著动作音效，别给停车镜头配持续加速引擎声。最终校验画面实际左右、音频失真、黑帧、停顿和文件结尾。

## 工具和剪辑表

Python 3.11+、FFmpeg 与 ffprobe。Python 包为 numpy、scipy、opencv-python 和 Pillow。脚本不含字体，使用有权使用且支持目标字符的字体。所有本地路径相对剪辑表。审核后从 Studio 结果登记文件和节点，计算真实 SHA-256。脚本校验文件与记录是否一致，不会自行识别舵位或判定来源真伪。必须先由你看图看片再设 approved。没有音乐或没有视频就不运行成片渲染。仅为核对已生成的运动和接点，可加 --silent-review 输出以 -silent-review.mp4 结尾的无声审片版。这个模式不接任何音轨，不等于完成配乐或成片。拿到正式音乐后重新定切点。

```json
{
  "music": {"file":"music.mp3","origin":"Studio AI Music","track_id":"实际曲目ID","sha256":"文件摘要","start":1.2},
  "assets": {
    "front":{"file":"front.mp4","image_node":"image01","video_node":"video01","approved":true,"sha256":"视频摘要"},
    "wheel":{"file":"steering.mp4","image_node":"image05","video_node":"video05","approved":true,"sha256":"视频摘要"}
  },
  "cuts":[
    {"id":"front","src":[0.4,2.7],"end":1.2,"curve":"out"},
    {"id":"wheel","src":[0.2,2.4],"end":2.8,"curve":"in","join":"iris","center":[0.5,0.5],"radius":0.12}
  ],
  "titles":[{"time":[0.12,1.05],"font":"display.ttf","text":"车型","tone":"ice","width":0.76,"y":0.17}]
}
```

运行 `python scripts/edit.py edit.json final.mp4`。src 为源片秒入和秒出，结束不含；end 是成片该镜结束时间，从全片起点累计。curve 支持 sync、in、out、race，后者两端快中间慢。join 写在入镜，可选 cut、iris、match、wipe、whip、slide、roll、pillar、pull 和 orbit。可选 crop 为 [[起点中心横比,纵比,倍率],[终点中心横比,纵比,倍率]]，不得越界。标题 time 为成片起止秒，y 和 width 为画面比例，tone 选 fire、ice、sun、sea、white 或 difference。检查字形边界。脚本以 720×1280、默认 60 fps 封装，480p 素材只是放大，交付时写明实际源分辨率。输出后用 ffprobe 核对双轨和时长，复听和复看，按需调整落点重新输出新版本。

仅车辆静止、运动可逆且没有行人、水滴、时钟等单向线索时，可以给一刀加 `"reverse": true` 让相机按原路线退回。最多缓存 240 个源帧。它不翻转左右。

每镜最多 240 个连续源帧。镜内按运动幅度分配时间，在相邻真实帧间做双向光流插值。不可跨源片内部的硬切补帧。检查门框、细辐轮圈、格栅和车标，若有拉丝或重影，收窄区间或改用原速 24 fps。转场和字幕用真实秒数计时。不要靠重复编码帧凑帧率。
