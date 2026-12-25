"""核对本地选片与原件，只有明确确认本次顺序和声音方案才另存 MP4 粗剪。"""

import argparse
import json
import tempfile
from fractions import Fraction
from pathlib import Path

from assets import fingerprint, ordinary_path
from cut_record import audio_offsets, make_record, plan_token, record_path
from footage import INPUT, frame_times, media_streams, run
from takes import locate, read_plan, seconds


def dimensions(video):
    ratio = video.get("sample_aspect_ratio", "1:1")
    aspect = Fraction(ratio.replace(":", "/")) if ratio not in ("N/A", "0:1") else 1
    width, height = round(video["width"] * aspect), video["height"]
    rotation = next((item["rotation"] for item in video.get("side_data_list", []) if "rotation" in item), 0)
    if rotation % 90:
        raise ValueError("请先核对非直角旋转画面")
    if rotation % 180:
        width, height = height, width
    return width + width % 2, height + height % 2


def video_filter(index, track, first, last, start, offset, size, canvas):
    width, height = canvas
    scale = min(width / size[0], height / size[1])
    scaled = [max(2, round(value * scale / 2) * 2) for value in size]
    return (f"[{index}:{track}]trim=start_frame={first}:end_frame={last + 1},"
            f"settb=AVTB,setpts='{offset}+max(0,PTS-({start}))',"
            f"scale={scaled[0]}:{scaled[1]},pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
            f"setsar=1,format=yuv420p[v{index}]")


def audio_filter(index, has_audio, start, samples, pad=True):
    if not has_audio:
        source = "anullsrc=r=48000:cl=stereo"
    else:
        source = (f"[{index}:a:0]asetpts=PTS-({start})/1000000/TB,"
                  "aresample=48000:async=1:first_pts=0,aformat=channel_layouts=stereo")
    padding = f",apad=whole_len={samples}" if pad else ""
    return f"{source},atrim=end_sample={samples}{padding},asetpts=N/SR/TB[a{index}]"


def audio_spans(source, origin):
    data = json.loads(run("ffprobe", *INPUT, "-select_streams", "a:0", "-show_entries",
                          "stream=time_base,sample_rate,start_pts,duration_ts:frame=best_effort_timestamp,nb_samples",
                          "-of", "json", source))
    if not data.get("streams"):
        return None
    stream = data["streams"][0]
    if not stream.get("sample_rate") or not stream.get("time_base"):
        raise ValueError(f"{source.name} 无法确认音频采样率或时间基准")
    unit = Fraction(stream["time_base"])
    rate = int(stream["sample_rate"])
    limit = None
    if "start_pts" in stream and "duration_ts" in stream:
        limit = (stream["start_pts"] + stream["duration_ts"]) * unit - origin
    spans = []
    for frame in data.get("frames", []):
        if "best_effort_timestamp" not in frame or not frame.get("nb_samples"):
            raise ValueError(f"{source.name} 无法定位原声，请先核对音轨")
        start = frame["best_effort_timestamp"] * unit - origin
        stop = start + Fraction(frame["nb_samples"], rate)
        if limit is not None:
            stop = min(stop, limit)
        if spans and start <= spans[-1][1] + unit:
            spans[-1] = (spans[-1][0], max(stop, spans[-1][1]))
        else:
            spans.append((start, stop))
    return spans


def check_handles(source, origin, intervals):
    if not intervals:
        return
    spans = audio_spans(source, origin)
    if spans is None:
        raise ValueError(f"{source.name} 没有第一音轨，无法跨切原声")
    for begin, end in intervals:
        if not any(start <= begin and end <= stop for start, stop in spans):
            raise ValueError(f"{source.name} 第一音轨未连续覆盖源 [{seconds(begin)}, {seconds(end)}) 秒，"
                             "请调整声音切点，不能用静音补足跨切")


def prepare(sources, segments, mute, offsets):
    filters, audio_filters, times = [], [], []
    duration = Fraction(0)
    sound = False
    for index, (source, segment) in enumerate(zip(sources, segments)):
        video, audio, ticks, origin, first, last = locate(source, segment)
        unit = Fraction(video["time_base"])
        start = round((origin * unit + segment.start) * 1000000)
        offset = round(duration * 1000000)
        size = dimensions(video)
        if not index:
            canvas = size
        filters.append(video_filter(index, segment.track, first, last, start, offset, size, canvas))
        for tick in ticks[first:last + 1]:
            relative = max(0, tick * unit - segment.start)
            times.append(round((duration + relative) * 1000000))
        stop = duration + segment.stop - segment.start
        left, right = offsets[index:index + 2]
        audio_in, audio_out = duration + left, stop + right
        samples = round(audio_out * 48000) - round(audio_in * 48000)
        if samples <= 0 and (left or right):
            raise ValueError(f"第 {index + 1} 段声音切点过近，不足一个采样")
        source_in, source_out = segment.start + left, segment.stop + right
        handles = []
        if left < 0:
            handles.append((source_in, segment.start))
        if right > 0:
            handles.append((segment.stop, source_out))
        check_handles(source, origin * unit, handles)
        audio_start = round((origin * unit + source_in) * 1000000)
        audio_filters.append(audio_filter(index, audio, audio_start, samples))
        sound = sound or bool(audio)
        mode = "静音" if mute else ("第一音轨" if audio else "无原声")
        print(f"{index + 1} · {source.name} 源 [{seconds(segment.start)}, {seconds(segment.stop)}) 秒"
              f" → 粗剪 [{seconds(duration)}, {seconds(stop)}) 秒 · {mode}")
        if left or right:
            origin_label = f"源 [{seconds(source_in)}, {seconds(source_out)}) 秒" if audio else "静音"
            print(f"  声音 {origin_label} → 粗剪 [{seconds(audio_in)}, {seconds(audio_out)}) 秒")
        duration = stop
    times.append(round(duration * 1000000))
    if any(right <= left for left, right in zip(times, times[1:])):
        raise ValueError("切点超出微秒精度，请重新核对选段")
    count = len(segments)
    video_inputs = "".join(f"[v{index}]" for index in range(count))
    filters.append(video_inputs + f"interleave=n={count}:duration=longest[video]")
    if sound and not mute:
        filters.extend(audio_filters)
        audio_inputs = "".join(f"[a{index}]" for index in range(count))
        filters.append(audio_inputs + f"concat=n={count}:v=0:a=1[audio]")
    return ";".join(filters), times, sound and not mute


def render(sources, graph, times, sound, path):
    args = ["-nostdin", "-n", "-xerror", "-copyts"]
    for source in sources:
        args.extend([*INPUT, "-i", source])
    args.extend(["-filter_complex", graph, "-map", "[video]"])
    if sound:
        args.extend(["-map", "[audio]", "-c:a", "aac", "-b:a", "160k"])
    last_duration = times[-1] - times[-2]
    run("ffmpeg", *args, "-map_metadata", "-1", "-map_chapters", "-1", "-c:v", "libx264",
        "-preset", "veryfast", "-crf", "18", "-bf", "0", "-fps_mode", "passthrough",
        "-enc_time_base:v", "1:1000000", "-video_track_timescale", "1000000",
        "-bsf:v", f"setts=duration='if(eq(N,{len(times) - 2}),{last_duration},DURATION)'",
        "-movflags", "+faststart", "-progress", "pipe:1", path)
    streams = media_streams(path)
    videos = [stream for stream in streams if stream["codec_type"] == "video"]
    audio = [stream for stream in streams if stream["codec_type"] == "audio"]
    if len(videos) != 1 or len(audio) != int(sound):
        raise ValueError("粗剪轨道与计划不符，未交付")
    if sound:
        start = Fraction(audio[0].get("start_time", "-1"))
        duration = Fraction(audio[0].get("duration", "-1"))
        if start != 0 or abs(duration - Fraction(times[-1], 1000000)) > Fraction(1024, 48000):
            raise ValueError("粗剪音轨起点或时长与计划不符，未交付")
    video = videos[0]
    ticks, end, origin = frame_times(path, video)
    if end is None or origin != 0 or len(ticks) + 1 != len(times):
        raise ValueError("粗剪起点或帧数不符，未交付")
    unit = Fraction(video["time_base"]) * 1000000
    if any(abs(actual * unit - expected) > 2 for actual, expected in zip(ticks + [end], times)):
        raise ValueError("粗剪帧时间或片长与选段不符，未交付")


def publish(temp, output, data, mute, offsets, sound):
    receipt = record_path(output)
    created = []
    try:
        with output.open("xb") as target:
            created.append(output)
            digest = fingerprint(temp, target)
        if fingerprint(output) != digest:
            raise ValueError("粗剪副本校验失败")
        with receipt.open("x", encoding="utf-8") as stream:
            created.append(receipt)
            json.dump(make_record(digest, data, mute, offsets, sound), stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    except (OSError, ValueError):
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise
    print(f"版本记录：{receipt}，请与粗剪和本次选片文件一起保留。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, help="选片.json 或单段的选段.json")
    parser.add_argument("sources", nargs="+", type=Path, help="依序指定每段原片")
    sound_mode = parser.add_mutually_exclusive_group()
    sound_mode.add_argument("--mute", action="store_true", help="仅输出画面，默认保留第一音轨")
    sound_mode.add_argument("--audio-cut", nargs=2, action="append", default=[], metavar=("接点", "秒差"),
                            help="移动声音切点：正数延续前段，负数提前听到后段；按接点重复指定")
    parser.add_argument("--confirm", help="确认此次选段与声音方案的核对码")
    parser.add_argument("--out", type=Path, help="不存在的 .mp4 文件，省略只核对")
    args = parser.parse_args()
    if bool(args.confirm) != bool(args.out):
        parser.error("另存粗剪需要同时指定 --confirm 和 --out")
    try:
        sources = [ordinary_path(path).absolute() for path in args.sources]
        segments, data = read_plan(args.plan, sources)
        offsets = audio_offsets(args.audio_cut, segments)
        token = plan_token(data, args.mute, offsets)
        output = args.out
        if output:
            if args.confirm != token:
                raise ValueError("核对码不符，请重新确认选段与声音方案")
            if (ordinary_path(output).exists() or output.suffix.lower() != ".mp4"
                    or not output.parent.is_dir()):
                raise ValueError("请在已有工作目录内另取一个未使用的 .mp4 文件名")
            if record_path(output).exists():
                raise ValueError("同名版本记录已存在，请为粗剪另取文件名")
        graph, times, sound = prepare(sources, segments, args.mute, offsets)
        summary = "原声硬切，无声段补静音" if sound else "无音轨"
        if args.audio_cut:
            summary = "原声跨切，不混音；需试听两侧有无截断"
        print(f"共 {len(times) - 1} 帧，{times[-1] / 1000000:.6f} 秒，{summary}")
        if not output:
            print(f"只核对，未剪片。确认顺序、接点与声音后才可另存。核对码：{token}")
            return
        with tempfile.TemporaryDirectory(dir=output.parent) as folder:
            temp = Path(folder).absolute() / "粗剪.mp4"
            render(sources, graph, times, sound, temp)
            for source, segment in zip(sources, segments):
                if fingerprint(source) != segment.digest:
                    raise ValueError(f"粗剪期间原片已改变：{source.name}")
            publish(temp, output, data, args.mute, offsets, sound)
        print(f"已另存粗剪：{output}。需看片核对接戏和节奏，不是定稿。")
    except (OSError, ValueError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
