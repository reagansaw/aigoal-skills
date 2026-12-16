# 接线和运行

## 建图

1. 使用 Studio 官方 MCP 或现有授权的 AIGOAL Studio API。后者为 POST https://lqcgpujpfdnrxtpuvyfq.supabase.co/functions/v1/aigoal-api ，请求 JSON 带 action，Authorization 使用 Bearer 和已配置的 Studio 密钥。只从受信任配置读密钥，不打印、不写进项目或共享文件。音乐使用同一把 Studio API Key。
2. 开工获取 get_schema、list_builders、get_dictionary 的目录和相关运镜章节。对选定模型取 get_prompt_guide，industry 为 car。若返回没有该模型的专用指南，就用当前 schema 和实测预检，不冒充读过指南。核实费用、图像分辨率和接线。无口播音乐短片可单独搭建。销售口播及转化广告走 Studio 广告工作流，车片作为 B-roll。
3. 每张图先 create_upload，带 filename 和 size_bytes。按 headers 给出的类型 PUT 原文件至 upload_url，finish_upload 传 path 和 file_name。取回 node_config，或复用用户这次明确提供的画布里已核对的 fileUpload 配置。不得把含签名的 URL 放进公开 skill。
4. 生成私有 brief.json。name 取唯一名称。model 选 seedream-5.5 或 nano-banana-3。shots 是数组，每项如下。请换成真实上传配置和针对那张照片的完整指令。一个机位一张主参考，避免拼图被画进场景。

```json
{
  "title": "右前灯",
  "source": {"fileType": "image", "fileName": "front.jpg", "fileUrl": "https://example.invalid/front.jpg"},
  "still": "保持原照片的灯腔、格栅和漆色。空旷停车楼，蓝调天光与暖色顶灯。右前灯近景，格栅在右边缘。单车竖屏 9:16。",
  "motion": "4 秒竖屏，从首帧沿灯罩横移到格栅。车停稳，保持灯腔和漆面，首尾留清晰画面，无字无人无音乐。",
  "edit": "用灯罩的高光掠过柱边接车尾。"
}
```

5. 运行 `python scripts/graph.py brief.json graph.json`，将输出作为 save_workflow 的参数。新项目不带 workflow_id。架构为 fileUpload.output → aiImage.image-0，aiImage.result → aiVideo.first-frame，两段不同的 textInput 各接一个 prompt。首帧模式使用 image-to-video，不连 ref-image，不加 @image1。修改现有项目时先读回全图，追加新分支，保留旧节点、生成结果和历史。
6. validate_workflow 检查 empty_uploads、empty_prompts、broken_edges 和 validation.errors。ready_to_run 为真仍须单独预检下游。首轮先 dry_run 图片。图片未出时依赖它的视频应等待输入，若视频已经能跑，检查是否误接原照。

## 实际生成

- run_nodes 先传 workflow_id、node_ids、dry_run=true。对照标题、模型、次数、输入图、费用和授权。按当前 Studio 规则确认开支，提醒运行期间关闭或不要修改同一画布。无新授权不可扩大数量或超预算。改图费用可能另计参考图。不要把估算当成账单。
- 获批后只运行对应节点，按节点和版本记下已提交的任务。收费请求超时先查 run_status 和历史，勿重复提交。图片约每 20 秒、视频约每 60 秒检查直到完成。still_confirming 继续查，not_on_canvas 先找已存结果。
- 对所有返回图片看全图和局部，标明通过、限用、淘汰。重新 dry_run 合格视频，逐一核对 image_inputs 唯一一张就是通过的 result_url。版本不一致先修线。每批不超过三段视频或当前 schema 更低限制。不要点击整张画布的 Run All。
- 下载真正的结果，核实格式、时长和尺寸。返回链接后缀未必是文件格式。每个动态镜头按动作取样，再逐帧核对切点，特别检查车轮、玻璃、门缝与镜像。完成后让用户刷新已打开的项目。

## Studio AI Music

优先用 [自动执行](auto.md) 的音乐接口。调用 get_schema 并选取 music 确认能力，图片与视频才用 run_nodes。音乐的请求编号和计费记录独立于画布。取回多条时只选一条连续主段。仅需可编辑画布时可以单独搭建 aiMusic 节点，不要再按一次生成键。

### 验证选中的首帧版本

由你逐张审图后，把这次选中的准确 result_url 和图节点名记入项目私有 approved.json。示意结构为 `{"video01":{"image_node":"image01","reviewed_url":"已亲自看过的那张结果地址"}}`。每批最多三镜。保留最新 get_workflow、run_status、本批视频 run_nodes 的 dry_run 响应，按顺序传给 `python scripts/check_inputs.py workflow.json status.json dry.json approved.json`。这个检查只读，验证从原车照到指定新图再到首帧端口的接线及真实结果地址。节点和机位始终按 ID 查找，不能按服务器返回顺序配对。地址变化时先确认内容再登记，不自动接受新版本。检查失败先解决原因，不要在失配的旧版本上扣点。

音乐建图可执行 `python scripts/music.py "原创曲名" style.txt music-graph.json`，将 JSON 用于新建独立画布。核实网页可用的音乐版本，必要时用 --version 覆盖。脚本只准备原创纯音乐设置，不提交生成。
