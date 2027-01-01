"""Video-study for local agents. Python 3.10+, no cloud transcription."""
import argparse
import base64
from bisect import bisect_right
from datetime import date
import html
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from uuid import uuid4
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

BASE = Path(__file__).resolve().parent
TOOLS = Path(os.getenv("VIDEO_STUDY_TOOLS", Path.home() / ".openclaw" / "tools"))
MODEL = Path(os.getenv("VIDEO_STUDY_MODEL", TOOLS / "whisper" / "ggml-small.bin"))
wheel = BASE / "yt_dlp-2026.12.12-py3-none-any.whl"
if wheel.is_file():
    sys.path.insert(0, str(wheel))


def executable(name, folder):
    local = TOOLS / folder / (name + (".exe" if os.name == "nt" else ""))
    return str(local) if local.is_file() else shutil.which(name)


FF = executable("ffmpeg", "ffmpeg/bin")
PROBE = executable("ffprobe", "ffmpeg/bin")
WHISPER = executable("whisper-cli", "whisper")
YTDLP = importlib.util.find_spec("yt_dlp") is not None


def run(*args, stderr=False):
    if not args[0]:
        raise ValueError("缺少本地工具，请运行 --check")
    result = subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise ValueError(Path(args[0]).name + " 失败：" + result.stderr[-450:])
    return result.stderr if stderr else result.stdout


def timestamp(seconds):
    minutes, seconds = divmod(round(seconds * 1000), 60000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds // 1000:02}.{seconds % 1000:03}"


def parse_time(value):
    parts = str(value).replace(",", ".").split(":")
    if len(parts) > 3 or any(not re.fullmatch(r"\d+(?:\.\d+)?", s) for s in parts):
        raise ValueError(f"时间格式错误：{value}")
    result = sum(float(s) * 60**i for i, s in enumerate(reversed(parts)))
    if not math.isfinite(result):
        raise ValueError("时间超出范围")
    return result


def read_subtitles(path):
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    cues = []
    for i, line in enumerate(lines):
        match = re.match(r"^\s*([\d:,.]+)\s*-->\s*([\d:,.]+)", line)
        if not match:
            continue
        start, end = map(parse_time, match.groups())
        words = []
        for row in lines[i + 1:]:
            if not row.strip() or "-->" in row:
                break
            words.append(html.unescape(re.sub(r"<[^>]+>", "", row)).strip())
        text = " ".join(words).strip()
        if text and end > start:
            if cues and cues[-1][2] == text and start <= cues[-1][1]:
                cues[-1] = (cues[-1][0], max(cues[-1][1], end), text)
            else:
                cues.append((start, end, text))
    return sorted(cues)


def write_subtitles(path, cues):
    with path.open("w", encoding="utf-8") as file:
        for i, (start, end, text) in enumerate(cues, 1):
            first = timestamp(start).replace(".", ",")
            last = timestamp(end).replace(".", ",")
            file.write(f"{i}\n{first} --> {last}\n{text}\n\n")


def host_is(host, domain):
    return host == domain or host.endswith("." + domain)


def download(url, folder, language, want_subtitle, metadata, warnings, allow_auto, need_audio):
    parts = urlsplit(url)
    host = parts.hostname or ""
    if host_is(host, "weixin.qq.com") or host_is(host, "wechat.com"):
        raise ValueError("微信视频号请提供原视频、录屏或字幕文件")
    if parts.scheme not in ("http", "https") or parts.username or not any(
        host_is(host, domain) for domain in (
            "bilibili.com", "b23.tv", "youtube.com", "youtu.be", "douyin.com",
            "tiktok.com", "vimeo.com", "kuaishou.com", "xiaohongshu.com", "xhslink.com"
        )
    ):
        raise ValueError("不支持的链接，请提供本地视频或字幕")
    if not YTDLP or not FF:
        raise ValueError("链接处理需要 yt-dlp 和 FFmpeg")
    import yt_dlp

    options = {
        "quiet": True, "noprogress": True, "listsubtitles": want_subtitle,
        "no_warnings": True, "noplaylist": True, "simulate": False,
        "outtmpl": str(folder / "media.%(ext)s"), "ffmpeg_location": str(Path(FF).parent),
        "format": "bv*[height<=1080]+ba/b[height<=1080]/b/bv*+ba",
        "socket_timeout": 25, "retries": 2, "extractor_retries": 1,
    }
    if not need_audio:
        options["format"] = "bv[height<=720]/bv/b[height<=720]/b"
    with yt_dlp.YoutubeDL(options) as downloader:
        info = downloader.extract_info(url, download=False, process=False)
        for _ in range(5):
            if info.get("_type") not in ("url", "url_transparent"):
                break
            info = downloader.extract_info(info["url"], ie_key=info.get("ie_key"),
                                           download=False, process=False)
        if info.get("_type", "video") != "video" or info.get("is_live"):
            raise ValueError("请提供单集回放链接，B站多P请指定 ?p=集数")
        if want_subtitle:
            preferred = ["zh", "en"] if language == "auto" else [language]
            kinds = ("subtitles", "automatic_captions") if allow_auto else ("subtitles",)
            for kind in kinds:
                tracks = info.get(kind) or {}
                for lang in preferred:
                    codes = [k for k in tracks if k.lower().split("-")[0] == lang]
                    if not allow_auto:
                        codes = [k for k in codes if not k.lower().startswith("ai-")]
                    for code in sorted(codes, key=lambda k: k != lang):
                        track = next((t for t in tracks[code] if t.get("ext") in ("srt", "vtt")), None)
                        if not track:
                            continue
                        try:
                            path = folder / ("platform." + track["ext"])
                            if "data" in track:
                                path.write_text(track["data"], encoding="utf-8")
                            else:
                                with downloader.urlopen(track["url"]) as stream:
                                    path.write_bytes(stream.read(20_000_000))
                            if read_subtitles(path):
                                metadata["subtitle"] = path
                                metadata["track"] = kind + "/" + code
                                break
                        except Exception:
                            warnings.append("平台字幕读取失败，尝试其他字幕或本地转写")
                    if metadata.get("subtitle"):
                        break
                if metadata.get("subtitle"):
                    break
        downloader.params["listsubtitles"] = False
        downloader.process_ie_result(info, download=True)
    files = [p for p in folder.glob("media.*") if p.suffix not in (".part", ".ytdl")]
    if len(files) != 1:
        raise ValueError("未能取得单个视频文件")
    metadata["url"] = info.get("webpage_url") or url
    metadata["author"] = info.get("uploader") or info.get("channel")
    metadata["description"] = info.get("description")
    metadata["chapters"] = info.get("chapters") or []
    date = info.get("upload_date") or ""
    if re.fullmatch(r"\d{8}", date):
        metadata["published"] = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    return files[0], info.get("title") or url


def transcribe(media, folder, start, end, language):
    if not WHISPER or not MODEL.is_file():
        raise ValueError("缺少 whisper-cli 或本地模型")
    audio = folder / "speech.wav"
    run(FF, "-v", "error", "-ss", str(start), "-i", str(media), "-t", str(end - start),
        "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(audio))
    try:
        run(WHISPER, "-m", str(MODEL), "-f", str(audio), "-l", language,
            "-osrt", "-of", str(folder / "speech"), "-np")
        cues = read_subtitles(folder / "speech.srt")
        if language in ("zh", "auto") and importlib.util.find_spec("opencc"):
            from opencc import OpenCC
            converter = OpenCC("t2s")
            cues = [(a, b, converter.convert(text)) for a, b, text in cues]
        return [(a + start, b + start, text) for a, b, text in cues]
    finally:
        audio.unlink(missing_ok=True)


def extract_frames(media, folder, start, end, interval, pinned, scene_frames=False):
    frames = {}
    if interval:
        # Use the first available frame at each interval without accumulating drift.
        select = f"isnan(prev_selected_t)+gt(floor(t/{interval}),floor(prev_selected_t/{interval}))"
        if scene_frames:
            # A scene change must not reset the regular sampling clock.
            select += "+gt(scene,0.25)*gte(t-prev_selected_t,0.5)"
        log = run(FF, "-hide_banner", "-loglevel", "info", "-ss", str(start),
                  "-t", str(end - start), "-i", str(media), "-an",
                  "-vf", f"select='{select}',scale=1280:-2,showinfo",
                  "-fps_mode", "vfr", "-q:v", "3", str(folder / "frame-%05d.jpg"), stderr=True)
        times = re.findall(r"showinfo[^\n]*?pts_time:([\d.eE+-]+)", log)
        paths = sorted(folder.glob("frame-*.jpg"))
        if len(paths) != len(times):
            raise ValueError("截图与时间戳数量不匹配")
        for path, offset in zip(paths, times):
            point = round(start + float(offset), 3)
            if point < end:
                frames[point] = path.name
    for i, point in enumerate(pinned, 1):
        if point in frames:
            continue
        path = folder / f"detail-{i:03}.jpg"
        run(FF, "-v", "error", "-ss", str(point), "-i", str(media), "-frames:v", "1",
            "-q:v", "2", str(path))
        if not path.is_file():
            raise ValueError(f"无法提取 {timestamp(point)} 的画面")
        frames[point] = path.name
    return frames


def link(url, point):
    label = timestamp(point)
    if not url:
        return label
    parts = urlsplit(url)
    host = parts.hostname or ""
    if not any(host_is(host, domain) for domain in ("bilibili.com", "youtube.com", "youtu.be")):
        return label
    params = parse_qs(parts.query)
    params["t"] = [str(int(point))]
    return f"[{label}]({urlunsplit(parts._replace(query=urlencode(params, doseq=True), fragment=''))})"


def align_cues(cues, boundaries):
    """Assign each cue once to the interval with the most overlap, earliest on ties."""
    groups = [[] for _ in boundaries[:-1]]
    for a, b, text in cues:
        first = max(0, bisect_right(boundaries, a) - 1)
        last = min(len(groups), max(first + 1, bisect_right(boundaries, b)))
        index = max(range(first, last), key=lambda i: min(b, boundaries[i + 1]) - max(a, boundaries[i]))
        groups[index].append((a, b, text))
    return groups


def make_chunks(folder, cues, frames, url, speech, end):
    rows = []
    points = sorted(frames)
    for track, label in ((cues, ""), (speech, "[语音] ")):
        groups = align_cues(track, points + [end]) if points else [track]
        for i, group in enumerate(groups):
            for a, b, text in group:
                anchor = points[i] if points else a
                row = f"{link(url, a)} → {timestamp(b)}  {label}{text}"
                if points:
                    row += f"  [对应画面]({frames[anchor]})"
                rows.append((anchor, row))
    rows.extend((point, f"{link(url, point)}  [画面]({path})") for point, path in frames.items())
    chunks = []
    batch = []
    size = 0
    for point, row in sorted(rows, key=lambda item: item[0]):
        if batch and (point - batch[0][0] >= 600 or size + len(row) > 9000):
            chunks.append(batch)
            batch, size = [], 0
        batch.append((point, row))
        size += len(row)
    if batch:
        chunks.append(batch)
    names = []
    for i, batch in enumerate(chunks, 1):
        name = f"part-{i:03}.md"
        (folder / name).write_text("\n\n".join(row for _, row in batch), encoding="utf-8")
        names.append(name)
    return names

def punctuate_text(text):
    """Add conservative Chinese punctuation without rewriting the source words."""
    if not re.search(r"[\u4e00-\u9fff]", text):
        return text
    text = re.sub(r"(?<=[\u4e00-\u9fffA-Za-z0-9])(?<!是)(?=第[一二三四五六七八九十]+个)", "。", text)
    text = re.sub(r"(?<=[\u4e00-\u9fffA-Za-z0-9])(?=但是|所以|而且|比如|然后|接下来|最后|不然|那有了它|有了它呢|这个插件|这个可以|它能|它是一个|它适合|适合用|适合经常|让多个|它会|超了的话|这样当|那其中)", "，", text)
    if not re.search(r"[。！？；，、,.!?;…]$", text):
        text += "。"
    return text


def raw_note(folder, manifest, cues, frames, chapters, url):
    """Group frames and existing text by source chapters or fixed 30-second blocks."""
    def quoted(value):
        return json.dumps(str(value or ""), ensure_ascii=False)

    title = manifest["title"]
    author = manifest["author"]
    description = manifest["description"]
    lines = ["---", f'title: {quoted(title)}', f'source: {quoted(manifest["source"])}']
    if author:
        lines.extend(["author:", f'  - {quoted("[[" + author + "]]")}'])
    else:
        lines.append("author: []")
    lines.extend([
        f'published: {manifest["published"] or ""}', f'created: {date.today()}',
        f'duration: {quoted(manifest["duration"])}',
        f'description: {quoted(description if description != "-" else "")}',
        f'frame_interval_seconds: {manifest["frame_interval_seconds"]:g}',
        "tags:", "  - clippings", "  - 视频笔记", "---", "",
        "# " + " ".join(title.split()), "", "## 视频实录",
    ])
    start, end = parse_time(manifest["start"]), parse_time(manifest["end"])
    titles = {float(c["start_time"]): c.get("title") or "" for c in chapters
              if c.get("start_time") is not None and start <= float(c["start_time"]) < end}
    if not titles:
        titles = {start + 30 * i: "" for i in range(math.ceil((end - start) / 30))}
    # A coarse transcript can span several chapters. Keep its entries intact.
    if cues and any(a < point < b and b - a > 10 for point in titles for a, b, _ in cues):
        titles = {a: "" for a, _, _ in cues}
    boundaries = sorted({start, end, *titles})
    groups = align_cues(cues, boundaries)
    for index, (first, last) in enumerate(zip(boundaries, boundaries[1:])):
        images = [(t, name) for t, name in sorted(frames.items()) if first <= t < last]
        words = [text for _, _, text in groups[index]]
        if not images and not words:
            continue
        heading = f"### {link(url, first)}–{timestamp(last)}"
        if titles.get(first):
            heading += "｜" + " ".join(titles[first].split())
        lines.extend(["", heading])
        for point, name in images:
            lines.extend(["", link(url, point), "", f"![{timestamp(point)}]({name})"])
        if words:
            text = " ".join(words)
            if manifest.get("punctuate"):
                text = punctuate_text(text)
            lines.extend(["", "**语音字幕内容：**" + text])
    (folder / "note.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def inline_note(manifest_path, destination=None):
    """Create a portable copy without exposing Base64 data to the agent."""
    folder = manifest_path.resolve().parent
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    note = (folder / "note.md").read_text(encoding="utf-8-sig")
    frames = set(manifest["frames"].values())
    embedded = set()

    def embed(match):
        alt, name = match.groups()
        name = name.removeprefix("./")
        if name not in frames or not re.fullmatch(r"(?:frame|detail)-\d+\.jpg", name):
            raise ValueError(f"图片不在本次任务的截图清单中：{name[:100]}")
        image = folder / name
        if image.is_symlink():
            raise ValueError("截图不能是符号链接")
        data = base64.b64encode(image.read_bytes()).decode("ascii")
        embedded.add(name)
        return f"![{alt}](data:image/jpeg;base64,{data})"

    content = re.sub(r"!\[([^\]\n]*)\]\(([^)\n]+)\)", embed, note)
    if embedded != frames:
        raise ValueError("笔记缺少截图引用，请先核对 note.md 和 manifest.json")
    destination = destination or manifest.get("inline_output")
    if destination:
        directory = Path(destination).expanduser().resolve()
        directory.mkdir(parents=True, exist_ok=True)
        title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", manifest["title"])[:80].strip(" .")
        path = directory / f"{title or '视频笔记'}-{folder.name[-12:]}.md"
    else:
        path = folder / "note-inline.md"
        if path.exists():
            path = folder / f"note-inline-{uuid4().hex[:8]}.md"
    with path.open("x", encoding="utf-8") as file:
        file.write(content)
    return {"note": str(path), "images": len(embedded), "bytes": path.stat().st_size}


def study(request):
    source = request["source"].strip()
    mode = request.get("mode", "ai")
    if mode not in ("ai", "raw"):
        raise ValueError("mode 应为 ai 或 raw")
    punctuate = request.get("punctuate", False)
    if not isinstance(punctuate, bool):
        raise ValueError("punctuate 应为 true 或 false")
    inline_images = request.get("inline_images", False)
    if not isinstance(inline_images, bool):
        raise ValueError("inline_images 应为 true 或 false")
    inline_output = request.get("inline_output")
    if inline_output and not inline_images:
        raise ValueError("指定 inline_output 时请开启 inline_images")
    transcribe_audio = request.get("transcribe", mode == "ai")
    if not isinstance(transcribe_audio, bool):
        raise ValueError("transcribe 应为 true 或 false")
    language = request.get("language", "auto").lower()
    if not re.fullmatch(r"auto|[a-z]{2,3}", language):
        raise ValueError("language 应为 auto、zh、en 等语言代码")
    start = parse_time(request.get("start", 0))
    end = parse_time(request["end"]) if "end" in request else None
    interval = float(request.get("interval", 5))
    if not math.isfinite(interval) or (interval != 0 and interval < 1):
        raise ValueError("interval 应为 0 或至少 1 秒")
    scene_frames = request.get("scene_frames", False)
    if not isinstance(scene_frames, bool):
        raise ValueError("scene_frames 应为 true 或 false")
    if scene_frames and not interval:
        raise ValueError("场景补帧需要设置大于 0 的截图间隔")
    pinned = sorted(set(map(parse_time, request.get("frames", []))))
    visual_only = request.get("visual_only", False)
    url = source if source.lower().startswith(("https://", "http://")) else ""
    media = None if url else Path(source).expanduser().resolve(strict=True)
    subtitle = request.get("subtitle")
    subtitle = Path(subtitle).expanduser().resolve(strict=True) if subtitle else None
    if media and media.suffix.lower() in (".srt", ".vtt"):
        subtitle, media = media, None
    if media and not subtitle and not visual_only:
        subtitle = next((p for p in (media.with_suffix(".srt"), media.with_suffix(".vtt"))
                         if p.is_file()), None)
    cues = read_subtitles(subtitle) if subtitle else []
    if subtitle and not cues:
        raise ValueError("字幕文件中没有有效的时间段，请检查 SRT/VTT 格式")
    output = Path(request.get("output", "video-notes")).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    folder = output / ("study-" + uuid4().hex[:12])
    folder.mkdir()
    warnings = []
    metadata = {}
    track = "local-subtitle" if subtitle else None
    title = (media or subtitle).stem if not url else url
    if url:
        media, title = download(url, folder, language, not subtitle and not visual_only,
                                metadata, warnings, allow_auto=mode == "ai",
                                need_audio=transcribe_audio and not visual_only)
        if metadata.get("subtitle"):
            cues = read_subtitles(metadata["subtitle"])
            track = metadata["track"]
    has_video = has_audio = False
    speech = []
    if media:
        data = json.loads(run(PROBE, "-v", "error", "-show_entries",
                              "stream=index,codec_type,codec_name:format=duration", "-of", "json", str(media)))
        streams = {item["codec_type"] for item in data["streams"]}
        has_audio, has_video = "audio" in streams, "video" in streams
        if not data["format"].get("duration"):
            raise ValueError("无法确定视频时长，请检查文件是否完整")
        duration = float(data["format"]["duration"])
        if not cues and not visual_only:
            for stream in data["streams"]:
                if stream["codec_type"] != "subtitle" or stream.get("codec_name") not in (
                    "subrip", "webvtt", "ass", "ssa", "mov_text"
                ):
                    continue
                path = folder / "embedded.srt"
                run(FF, "-v", "error", "-y", "-i", str(media), "-map", f"0:{stream['index']}", str(path))
                cues = read_subtitles(path)
                if cues:
                    track = "embedded-subtitle"
                    break
    else:
        duration = max(b for _, b, _ in cues)
    end = min(end, duration) if end is not None else duration
    if not start < end or any(not start <= point < end for point in pinned):
        raise ValueError("请检查起止时间和补帧时间是否在原片范围内")
    if pinned and not has_video:
        raise ValueError("补帧需要视频文件")
    cues = [(max(a, start), min(b, end), text) for a, b, text in cues if a < end and b > start]
    combine_audio = mode == "ai" and request.get("combine_audio", False)
    if transcribe_audio and has_audio and not visual_only and (not cues or combine_audio):
        try:
            speech = transcribe(media, folder, start, end, language)
            if not cues:
                cues, speech = speech, []
                track = "whisper.cpp"
            elif speech:
                write_subtitles(folder / "voice.srt", speech)
        except (OSError, ValueError) as error:
            warnings.append(str(error))
    if cues:
        write_subtitles(folder / "transcript.srt", cues)
    else:
        warnings.append("选定片段没有有效字幕或转写")
    frames = extract_frames(media, folder, start, end, interval, pinned, scene_frames) if has_video else {}
    if not cues and not frames:
        raise ValueError("没有可用材料。 " + " ".join(warnings))
    link_url = metadata.get("url", url)
    chunks = make_chunks(folder, cues, frames, link_url, speech, end) if mode == "ai" else []
    manifest = {
        "mode": mode, "note": "note.md" if mode == "raw" else None,
        "inline_images": inline_images, "inline_output": inline_output, "punctuate": punctuate,
        "title": title, "source": source, "media": str(media) if media else None,
        "author": metadata.get("author"), "published": metadata.get("published"),
        "description": metadata.get("description"), "duration": timestamp(duration),
        "frame_interval_seconds": interval, "scene_frames": scene_frames,
        "speech": "voice.srt" if speech else None,
        "start": timestamp(start), "end": timestamp(end), "track": track if cues else None,
        "subtitle": "transcript.srt" if cues else None, "cue_count": len(cues),
        "frames": {timestamp(t): frames[t] for t in sorted(frames)},
        "chunks": chunks, "warnings": warnings,
    }
    if mode == "raw":
        raw_note(folder, manifest, cues, frames, metadata.get("chapters", []), link_url)
    path = folder / "manifest.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    result = {"manifest": str(path), "chunks": len(chunks), "frames": len(frames),
              "note": str(folder / "note.md") if mode == "raw" else None,
              "cues": len(cues), "warnings": warnings}
    if mode == "raw" and inline_images:
        result.update(inline_note(path, inline_output))
    return result


def main():
    parser = argparse.ArgumentParser(description="提取视频学习材料")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--request", type=Path)
    mode.add_argument("--inline", type=Path, help="将已有任务的 note.md 导出成单文件，传入 manifest.json")
    parser.add_argument("--destination", type=Path, help="单文件笔记的目标目录，仅用于 --inline")
    args = parser.parse_args()
    if args.destination and not args.inline:
        parser.error("--destination 仅适用于 --inline")
    if args.inline:
        return inline_note(args.inline, args.destination)
    if args.check:
        return {"ffmpeg": FF, "ffprobe": PROBE, "whisper": WHISPER,
                "model": str(MODEL) if MODEL.is_file() else None, "yt_dlp": YTDLP}
    return study(json.loads(args.request.read_text(encoding="utf-8-sig")))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        result = main()
    except Exception as error:
        print(json.dumps({"error": str(error)[:600]}, ensure_ascii=False))
        sys.exit(1)
    print(json.dumps(result, ensure_ascii=False))
