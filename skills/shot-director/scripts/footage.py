"""只读探测本地短片，按视频首帧起算的时间提取选段样张与剪出帧。"""

import argparse
import json
import re
import subprocess
from bisect import bisect_left, bisect_right
from fractions import Fraction
from pathlib import Path

from assets import fingerprint, ordinary_path


INPUT = ["-v", "error", "-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,avi,mpeg,mxf"]


def run(program, *args, data=None):
    try:
        result = subprocess.run([program, *args], capture_output=True, timeout=120, input=data,
                                stdin=subprocess.DEVNULL if data is None else None)
    except FileNotFoundError:
        raise ValueError(f"未找到 {program}，改用用户提供的截图或已知切点") from None
    except subprocess.TimeoutExpired:
        raise ValueError(f"{program} 超时，请用较短的原片") from None
    if result.returncode or not result.stdout or (program == "ffprobe" and result.stderr.strip()):
        detail = result.stderr.decode(errors="replace").strip()[-400:]
        raise ValueError(f"{program} 无法读取或抽帧：{detail}")
    return result.stdout


def media_streams(source):
    data = json.loads(run("ffprobe", *INPUT, "-show_streams", "-of", "json", source))
    return data.get("streams", [])


def probe(source):
    streams = media_streams(source)
    videos = [stream for stream in streams if stream["codec_type"] == "video"
              and not stream.get("disposition", {}).get("attached_pic")]
    if not videos:
        raise ValueError("未找到视频轨")
    video = videos[0]
    audio = [stream.get("codec_name", "未知编码") for stream in streams if stream["codec_type"] == "audio"]
    return video, audio


def describe(video, audio, duration):
    print(f"视频轨 {video['index']}：{video['width']}×{video['height']}（编码尺寸），"
          f"平均帧率 {video['avg_frame_rate']}，视频时长（秒）{duration}；音轨：{'、'.join(audio) or '无'}")


def frame_times(source, video):
    data = run("ffprobe", *INPUT, "-select_streams", str(video["index"]), "-show_entries",
               "frame=best_effort_timestamp,duration,pkt_duration", "-of", "json", source)
    frames = json.loads(data).get("frames", [])
    if not frames or any("best_effort_timestamp" not in frame for frame in frames):
        raise ValueError("缺少可定位的视频帧时间戳")
    origin = frames[0]["best_effort_timestamp"]
    ticks = [frame["best_effort_timestamp"] - origin for frame in frames]
    if any(left >= right for left, right in zip(ticks, ticks[1:])):
        raise ValueError("帧时间戳不严格递增，不能确认剪出帧")
    tail = frames[-1]
    length = tail.get("duration") or tail.get("pkt_duration")
    end = ticks[-1] + length if length else video.get("duration_ts")
    if end is not None and end <= ticks[-1]:
        end = None
    return ticks, end, origin


def select_frames(ticks, end, unit, interval, count):
    if interval:
        start, stop = (value / unit for value in interval)
    else:
        start, stop = 0, end
    if stop is None or (end is None and stop > ticks[-1]):
        raise ValueError("末帧时长未知，请指定截止到最后已知帧起点以内的区间")
    if start < 0 or stop <= start or (end is not None and stop > end):
        raise ValueError(f"请在视频范围内选择正时长区间，视频终点 {float(end * unit):.6f} 秒"
                         if end else "请检查选段起止秒")
    first = bisect_right(ticks, start) - 1
    last = bisect_left(ticks, stop) - 1
    if last - first < count:
        indices = list(range(first, last + 1))
    else:
        step = Fraction(ticks[last] - ticks[first], count - 1)
        indices = sorted({bisect_right(ticks, ticks[first] + step * pos) - 1 for pos in range(count)})
        while len(indices) < count:
            gap = max(range(1, len(indices)), key=lambda pos: indices[pos] - indices[pos - 1])
            indices.insert(gap, (indices[gap - 1] + indices[gap]) // 2)
    return start * unit, stop * unit, indices


def extract(source, video, indices, sheet, columns=None):
    select = "+".join(f"eq(n,{index})" for index in indices)
    filters = f"setpts=PTS-STARTPTS,select='{select}'"
    if sheet:
        columns = columns or min(4, len(indices))
        rows = (len(indices) + columns - 1) // columns
        if video.get("sample_aspect_ratio") in (None, "N/A", "0:1", "1:1"):
            filters += ",scale=320:320:force_original_aspect_ratio=decrease"
        else:
            filters += (",scale='clip(round(320*dar),1,320)':'clip(round(320/dar),1,320)',"
                        "setsar=1")
        filters += ",pad=320:352:(ow-iw)/2:(320-ih)/2"
        labels = r",drawtext=text='%{pts\:hms}':fontsize=20:fontcolor=white:x=8:y=326"
        tile = f",tile={columns}x{rows}:nb_frames={len(indices)}"
    else:
        labels = tile = ""
    args = ["-nostdin", "-xerror", *INPUT, "-i", source, "-map", f"0:{video['index']}", "-vf"]
    output = ["-frames:v", "1", "-c:v", "png", "-f", "image2pipe", "pipe:1"]
    try:
        return run("ffmpeg", *args, filters + labels + tile, *output)
    except ValueError as error:
        if not labels or not any(word in str(error).lower() for word in ("drawtext", "font")):
            raise
        print("无可用字体或 drawtext，按选段记录中的顺序核对时间码")
        return run("ffmpeg", *args, filters + tile, *output)


def write_output(folder, files):
    folder.mkdir()
    created = []
    try:
        for name, content in files.items():
            path = folder / name
            with path.open("xb") as stream:
                created.append(path)
                stream.write(content)
    except OSError:
        for path in created:
            path.unlink(missing_ok=True)
        folder.rmdir()
        raise


def review(source, folder, interval, count, reason):
    if folder and (ordinary_path(folder).exists() or not folder.parent.is_dir()):
        raise ValueError("请在已有工作目录内指定一个不存在的输出目录")
    digest = fingerprint(source) if folder else None
    video, audio = probe(source)
    if not folder and video.get("duration"):
        describe(video, audio, video["duration"])
        return
    unit = Fraction(video["time_base"])
    ticks, end, _origin = frame_times(source, video)
    describe(video, audio, f"{float(end * unit):.6f}" if end else "未知")
    if not folder:
        return
    start, stop, indices = select_frames(ticks, end, unit, interval, count)
    sheet = extract(source, video, indices, True)
    still = extract(source, video, indices[-1:], False)
    if digest != fingerprint(source):
        raise ValueError("抽帧期间原片已改变，请确认版本")
    samples = [{"帧号": index, "起秒": float(ticks[index] * unit)} for index in indices]
    record = {
        "原片": source.name, "SHA256": digest, "视频轨": video["index"],
        "起秒": float(start), "止秒（不含）": float(stop), "选段理由": reason,
        "区间涉及帧数": indices[-1] - indices[0] + 1, "样张": samples, "剪出帧": samples[-1],
    }
    write_output(folder, {"抽帧.png": sheet, "剪出帧.png": still,
                          "选段.json": (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode()})
    print(f"{folder}：[{float(start):.6f}, {float(stop):.6f}) 秒，"
          f"抽取 {len(indices)}/{record['区间涉及帧数']} 帧，剪出帧起于 {samples[-1]['起秒']:.6f} 秒")
    print("样张从左至右、从上至下（秒）：" + "、".join(f"{item['起秒']:.6f}" for item in samples))


def seconds(value):
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,9})?", value):
        raise argparse.ArgumentTypeError("请用非负秒数，最多九位小数")
    return Fraction(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="指定一条本地原片")
    parser.add_argument("--out", type=Path, help="另建抽帧目录；省略时只查媒体信息")
    parser.add_argument("--range", nargs=2, type=seconds, metavar=("起秒", "止秒"), help="含起不含止，默认全片")
    parser.add_argument("--count", type=int, help="最多抽取 2–24 帧，默认 8")
    parser.add_argument("--keep", help="记录已选段的用途与依据；不填即待审")
    args = parser.parse_args()
    if not args.out and any(value is not None for value in (args.range, args.count, args.keep)):
        parser.error("抽帧或选段需要指定 --out")
    if args.count is not None and not 2 <= args.count <= 24:
        parser.error("样张数量应在 2–24 之间")
    try:
        source = ordinary_path(args.source).absolute()
        if not source.is_file():
            raise ValueError("请指定普通本地视频文件")
        review(source, args.out, args.range, args.count or 8, args.keep)
    except (OSError, ValueError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
