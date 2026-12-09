# Ori Voice Editor Flow

用于 Codex 的中文原声教程制作 Skill：从录屏精剪、SRT 字幕、黄色重点文字、步骤提示和点击指示，到缩略图、描述文、Tags，以及获准后的 YouTube 上传核验。

## 工作流程

1. 检查录屏，保留完整原声开场与结尾，剪掉明确口误、重复、长停顿和无用等待。
2. 对齐画面、原声、字幕、点击指示与隐私遮罩。手机录屏可采用居中的 16:9 布局、圆角和阴影；默认在录屏左侧留白处显示白字搭配黄色关键词，并用深色圆角提示块和黄色边框突出当前步骤，避开录屏和操作按钮。用户当次要求无字或其他样式时按其要求调整。
3. 交付 MP4 和独立 UTF-8 SRT，等待成片审核。
4. 成片通过后准备 Thumbnail、标题、简短描述文、Hashtags 和 Tags，再交第二轮审核。
5. 获得上传指示后提交，并核对视频最终状态、可见性、获利设置和全部字幕。

Skill 内保留了原作者的发布偏好：私享、开启获利、不包含付费推广。使用时以当前用户的明确要求和真实内容为准；广告适宜性需逐片核对。

## 安装与使用

将本仓库的整个 `ori-voice-editor-flow` 文件夹复制到 Codex 的个人 Skill 目录，例如 Windows 下的 `%USERPROFILE%\.codex\skills\ori-voice-editor-flow`，保持内部目录结构。

在支持本地 Skill 引用的 Codex 环境中，也可以直接引用本仓库的 `ori-voice-editor-flow/` 文件夹。

示例请求：

```text
$ori-voice-editor-flow 请处理这支教程录屏。使用原声，白字搭配黄色重点，并用黄框提示当前操作步骤；先交成片和 SRT 给我检查。
```

Skill 提供工作步骤、审核要求和交付检查脚本。实际剪辑、图像生成、转录和浏览器上传依赖宿主环境可用的工具及相应账号授权；默认保留原声。

## 文件结构

```text
ori-voice-editor-flow/
├── SKILL.md
├── agents/
│   └── openai.yaml
├── references/
│   ├── editing.md
│   └── publishing.md
└── scripts/
    └── check_delivery.py
```

## 交付检查

需要 Python 3 和 PATH 中可用的 FFmpeg / ffprobe。检查脚本使用 Python 标准库，只读取输入素材并写入指定的 JSON 报告。

```text
python ori-voice-editor-flow/scripts/check_delivery.py --video tutorial.mp4 --srt tutorial.srt --expect-size 1920x1080 --expect-fps 30 --decode --report preflight.json
```

发布素材准备好后，可加上：

```text
--thumbnail thumbnail.jpg --metadata metadata.json
```

`metadata.json` 的基本字段为 `title`、`description` 和字符串数组 `tags`。检查会覆盖音视频流、时长差、SRT 顺序与范围、可选缩略图尺寸和文案长度，并记录输入文件的 SHA-256。视觉、听感、用户审核和平台上传状态需要另行核对。

## 仓库范围

此仓库包含 Skill、参考文档和检查脚本。录屏、成片、声音克隆提示、账号凭据及私人项目记录应保存在各自项目中。
