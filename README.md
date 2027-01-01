# video-study

为 DeepSeek Harness 和 OpenClaw 提供的视频笔记 Skill。把视频链接、本地视频或字幕整理成 Obsidian 可读的 Markdown。每节先展示截图，再用 **语音字幕内容：** 引出连续文字稿。截图默认间隔 5 秒。

## 在 DeepSeek Harness 安装插件

打开 **插件 → 添加插件**，在安装源输入框粘贴以下 Git 地址，确认安装。

```text
git+https://github.com/cengshisuran/video-study.git
```

私有仓库需要运行 DSH 的电脑能通过 Git 访问该仓库。安装后在新会话中输入 `/video-study` 并附上视频或字幕。插件通过 DSH 的技能注册表加载同一份 `SKILL.md`，在用户技能目录已有同名 Skill 时，插件优先于用户目录版本。

也可以在 [Releases](https://github.com/cengshisuran/video-study/releases) 下载 `dsh-video-study-1.2.2.tgz`，把该文件的绝对路径填入「添加插件」。这个包包含插件入口、技能指令、脚本和 yt-dlp。

## 手动安装 Skill

1. 登录 GitHub，到 [Releases](https://github.com/cengshisuran/video-study/releases) 下载 `video-study.zip`。
2. 解压到用户技能目录 `%USERPROFILE%\.dsh\skills\`。解压后应能直接找到 `%USERPROFILE%\.dsh\skills\video-study\SKILL.md`。同一级还应有 `guide.md`、`study.py` 和 `yt_dlp-2026.12.12-py3-none-any.whl`。
3. 在本地工作区打开新会话，输入 `/video-study` 并附上视频或字幕。已有同名目录时，先备份自定义修改，再更新里面的文件。
4. 如果通过 GitHub 的 **Code → Download ZIP** 下载源码，把解压出来的 `video-study-main` 文件夹改名为 `video-study` 后放到同一位置。

此项目使用文件系统 Skill。DeepSeek Harness 的 [技能加载说明](https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/skill) 介绍了按名称调用和目录发现机制。OpenClaw 使用相同的文件，安装目录为 `~/.openclaw/skills/video-study/`。

## 环境检查

建议使用 Python 3.11 或更高版本。随包带有 [yt-dlp 2026.12.12](https://github.com/yt-dlp/yt-dlp) 的 Python wheel，许可文件在 wheel 内。视频处理需要 FFmpeg 和 FFprobe。需要把语音转成文字时，还要安装 whisper.cpp 的 `whisper-cli` 和多语言 GGML 模型。

手动安装 Skill 后，可在 Windows PowerShell 中检查环境。通过插件安装时，使用插件目录中的 `study.py`。

```powershell
python "$env:USERPROFILE\.dsh\skills\video-study\study.py" --check
```

工具默认从 `~/.openclaw/tools/` 查找，找不到可执行文件时再查 PATH。可以将 `VIDEO_STUDY_TOOLS` 设为自己的工具目录，目录结构如下。模型路径也可以通过 `VIDEO_STUDY_MODEL` 单独设置。

```text
tools/
├── ffmpeg/bin/ffmpeg.exe
├── ffmpeg/bin/ffprobe.exe
├── whisper/whisper-cli.exe
└── whisper/ggml-small.bin
```

已有 SRT 或 VTT 时，可以直接整理文字。使用 AI 模式还需要 Agent 能在本地运行命令、读取文件、写入笔记。逐图说明需要模型能看图。

## 使用示例

> /video-study 把这个 B 站链接做成精学笔记，间隔 5 秒，按章节保留截图、画面说明、语音字幕和数据表，最后写分段导读和视频总结。

> /video-study 用纯提取模式处理 D:/课程/第一课.mp4，只用已有字幕，把笔记存到 D:/Obsidian/我的知识库/视频笔记。

| 模式 | 输出 |
|---|---|
| `ai`（默认） | 脚本提取材料，Agent 依据 [写作指南](guide.md) 生成视频信息、视频实录、分段导读和视频总结。 |
| `raw` | 脚本直接写入视频信息和视频实录。每节展示截图及补充基础标点后的文字稿。无字幕时只保留截图。 |

纯提取模式默认跳过语音识别及模型解读。若允许本地 Whisper 补转写，可显式设定 `"transcribe": true`。AI 模式下，使用云端模型的 Agent 可能把读取的截图和文字发送给模型服务。

## 文件保存位置

默认输出目录为 **脚本当前工作目录下的 `video-notes`**。按技能说明运行时，通常是 Agent 当前工作区。每次执行新建一个 `study-<12位随机字符>` 子目录。脚本返回的 `manifest` 是清单的绝对路径，纯提取模式还会直接返回 `note` 路径。

默认的 `note.md` 使用相对图片路径。需要单独移动笔记时，开启 **内联图片**。脚本用标准 Markdown 图片语法 `![说明](data:image/jpeg;base64,…)` 保存 JPEG 截图。WPS 和 Obsidian 可在渲染视图中查看，源码视图会显示编码。内联图片约占原图体积的 4/3，长视频的笔记可能很大。

> /video-study 把这个视频做成单文件笔记，图片内联，保存到 D:/Obsidian/我的知识库/视频笔记。

请求中设置 `"inline_images": true`，可用 `inline_output` 指定单文件目录。这样工作素材仍在默认工作区，知识库只收到一份以标题和任务编号命名的 Markdown。未指定目录时，单文件保存在任务目录下的 `note-inline.md`。纯提取模式自动生成。AI 模式在 Agent 完成 `note.md` 后导出。

已有任务也可以直接导出。将下方路径替换为实际脚本和任务清单位置。

```powershell
python .\study.py --inline "D:/视频任务/manifest.json" --destination "D:/Obsidian/我的知识库/视频笔记"
```

| 文件 | 用途 |
|---|---|
| `note.md` | 最终笔记。AI 模式下由 Agent 写入。 |
| `manifest.json` | 来源、时长、字幕轨道、时间点、截图文件名及警告。 |
| `frame-*.jpg`、`detail-*.jpg` | 定时截图和指定时间补帧。 |
| `transcript.srt`、`voice.srt` | 可用的字幕或转写。额外语音转写单独保存。 |
| `part-*.md` | AI 模式供 Agent 阅读的分段材料。 |
| `media.*` | 链接下载的媒体文件。处理本地视频时直接读取原文件。 |

下载的媒体、截图、字幕和分段材料会保留在任务目录中。临时转写音频 `speech.wav` 在转写结束后清理。中途失败时可能留下部分文件。指定 Obsidian 目录时，这些文件也可能随知识库同步。

## 直接运行脚本

将以下内容保存为 UTF-8 的 `request.json`。Windows 路径可使用正斜杠。

```json
{
  "source": "D:/课程/第一课.mp4",
  "mode": "raw",
  "interval": 5,
  "scene_frames": true,
  "output": "D:/Obsidian/我的知识库/视频笔记"
}
```

```powershell
python "$env:USERPROFILE\.dsh\skills\video-study\study.py" --request ".\request.json"
```

| 参数 | 说明 |
|---|---|
| `source` | 必填。视频链接、本地媒体路径或 SRT/VTT 文件。 |
| `mode` | `ai` 或 `raw`。单独执行 AI 模式脚本时，输出供 Agent 使用的素材和清单。 |
| `subtitle` | 指定已有 SRT/VTT。也会查找本地同名字幕、可用平台字幕或内嵌文本字幕。 |
| `interval` | 截图间隔，默认 5 秒，最小 1 秒。设为 0 关闭定时截图。 |
| `scene_frames` | 默认 `false`。设为 `true` 时保留定时截图，额外捕捉明显的画面变化。适合录屏和课件。要求 `interval` 大于 0。 |
| `start`、`end` | 选取原片时间段，例如 `"02:15"` 到 `"08:30"`。 |
| `frames` | 额外截图时间，如 `["03:04", "05:12"]`。 |
| `language` | 转写语言，默认 `auto`，可设 `zh` 或 `en`。 |
| `transcribe` | 是否允许本地语音识别。AI 模式默认开启，纯提取默认关闭。 |
| `combine_audio` | AI 模式下已有字幕时，额外转写语音供校对。 |
| `punctuate` | 两种模式默认 `true`。纯提取模式按本地规则补充基础中文标点，AI 模式由 Agent 按语义补全。设为 `false` 时保留原稿标点。 |
| `output` | 输出根目录。建议用绝对路径。 |
| `inline_images` | 默认 `false`。设为 `true` 时另外生成包含所有截图的独立 Markdown。 |
| `inline_output` | 单文件笔记的目标目录，配合 `inline_images: true` 使用。 |

## 支持范围

B 站链接和本地视频已做过实际提取测试。B 站多 P 视频请指定 `?p=2` 等分集参数。微信视频号使用本地原视频、录屏或字幕。YouTube、抖音等链接由 yt-dlp 解析，能否获取取决于平台访问条件和字幕可用性。

若字幕直接烧录在画面里，纯提取模式会保留画面。AI 模式可让具备视觉能力的 Agent 读取截图中的文字。场景补帧按画面变化幅度取样，细小变化可用 `frames` 补拍。跨越多个画面或章节的字幕按时间重叠最多的区间归组，每句只保留一次。
