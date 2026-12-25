"""另存离线试听页：回听切口两侧原声，或对照同一选片的两个粗剪版本。"""

import argparse
import base64
import io
import math
import struct
import wave
from fractions import Fraction
from html import escape
from pathlib import Path

from assets import fingerprint, ordinary_path
from cut_record import audio_offsets, verify
from footage import INPUT, frame_times, probe, run, seconds as parse_seconds
from roughcut import audio_filter, audio_spans
from takes import locate, read_plan, seconds


STYLE = """
body { margin: 2rem auto; width: min(960px, 92%); background: #f5f3ed; color: #183d39;
       font: 16px/1.6 system-ui, sans-serif; overflow-wrap: anywhere; }
header, section { padding: 1.2rem; margin-bottom: 1rem; border-radius: 14px; background: white; }
header { background: #183d39; color: #fffaf0; }
h1, h2, p { margin: 0 0 .4rem; }
h1 { font-size: 1.5rem; } h2 { font-size: 1.1rem; }
strong { color: #ffd497; }
article { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr)); gap: 1rem; }
audio { display: block; margin-top: .5rem; width: 100%; }
summary { cursor: pointer; font-weight: bold; }
"""


def page_head(title):
    return (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; media-src data:; style-src 'unsafe-inline'">"""
        f"<title>{title}</title><style>{STYLE}</style><body>"
    )


def decode(source, origin, begin, count):
    graph = audio_filter(0, True, round((origin + begin) * 1000000), count, pad=False)
    audio = run("ffmpeg", "-nostdin", "-xerror", "-copyts", *INPUT, "-i", source,
                "-filter_complex", graph, "-map", "[a0]", "-f", "s16le", "pipe:1")
    if len(audio) != count * 4:
        raise ValueError(f"{source.name} 试听长度异常")
    return audio


def player(pcm, label):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setparams((2, 2, 48000, 0, "NONE", "NONE"))
        output.writeframes(pcm)
    data = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f'<audio controls aria-label="{escape(label)}" preload="none" src="data:audio/wav;base64,{data}"></audio>'


def signal(pcm, begin):
    peak = zeros = longest = last = 0
    for index, (left, right) in enumerate(struct.iter_unpack("<hh", pcm)):
        peak = max(peak, abs(left), abs(right))
        zeros = 0 if left or right else zeros + 1
        if zeros > longest:
            longest, last = zeros, index + 1
    if not peak:
        return "数字静音（16 位采样全零）"
    status = f"有信号，峰值 {20 * math.log10(peak / 32768):.1f} dBFS，待听"
    if longest >= 480:
        start = begin + Fraction(last - longest, 48000)
        stop = begin + Fraction(last, 48000)
        status += f"；最长连续全零 [{seconds(start)}, {seconds(stop)}) 秒"
    return status


def excerpt(source, origin, title, start, stop, focus_start, focus_stop):
    spans = audio_spans(source, origin)
    parts = [f"<section><h2>{title} · {escape(source.name)}</h2>"]
    if spans is None:
        print(f"{title}：无音轨")
        return parts[0] + "<p>无音轨</p></section>"
    intervals = [("切口上下文", start, stop), ("重点复听", focus_start, focus_stop)]
    audio = None
    parts.append("<article>")
    for label, begin, end in intervals:
        left = round((begin - start) * 48000)
        right = round((end - start) * 48000)
        stamp = f"{label} [{seconds(begin)}, {seconds(end)}) 秒 · {round((end - begin) * 1000)} ms"
        control = ""
        if not any(low < end and high > begin for low, high in spans):
            status = "该段无音频采样"
        elif not any(low <= begin and end <= high for low, high in spans):
            status = "采样未连续覆盖，请回原片核对"
        elif left == right:
            status = "不足一个采样"
        else:
            if audio is None:
                audio = decode(source, origin, begin, right - left)
                pcm = audio
            else:
                pcm = audio[left * 4:right * 4]
            status = signal(pcm, begin)
            control = player(pcm, f"{title} · {label}")
        print(f"{title} · {stamp}：{status}")
        parts.append(f"<div>{stamp}<br>{status}{control}</div>")
    return "".join(parts) + "</article></section>"


def rough_origin(source, record, duration):
    video, audio = probe(source)
    if record and bool(audio) != record["导出有音轨"]:
        raise ValueError("粗剪音轨与版本记录不符，请核对原记录")
    _ticks, end, origin = frame_times(source, video)
    unit = Fraction(video["time_base"])
    if end is None or abs(end * unit - duration) > Fraction(1, 1000000):
        raise ValueError("粗剪时长与选片不符，请核对版本和时间线")
    return origin * unit


def compare(plan, pair, receipts, index, interval):
    segments, data = read_plan(plan)
    if not 1 <= index < len(segments):
        raise ValueError("请指定从 1 起算的相邻两段之间的接点")
    cut = sum(item.stop - item.start for item in segments[:index])
    duration = sum(item.stop - item.start for item in segments)
    start, stop = interval
    count = round((stop - start) * 48000)
    if not 0 <= start < cut < stop <= duration or stop - start > 10 or not count:
        raise ValueError("请在粗剪内选取包含画面切点的同一段，最长 10 秒")
    players, details = [], []
    baseline = None
    for label, path, receipt in zip(("A", "B"), pair, receipts):
        source = ordinary_path(path).absolute()
        digest, record, offsets = verify(source, receipt, segments, data)
        if not record or not record["导出有音轨"]:
            raise ValueError(f"{label} 版缺少版本记录或音轨，不能作同源换声对照")
        switch = cut + offsets[index]
        if not start < switch < stop:
            raise ValueError(f"请让共用区间包含 {label} 版的换声点 {seconds(switch)} 秒")
        if baseline is None:
            baseline = offsets
        elif offsets == baseline:
            raise ValueError("两版换声点完全相同，请核对是否选了同一剪法")
        elif any(first != second for pos, (first, second) in enumerate(zip(baseline, offsets)) if pos != index):
            raise ValueError("其他接点也有变化，不能只归因于本接点")
        origin = rough_origin(source, record, duration)
        spans = audio_spans(source, origin)
        if not spans or not any(low <= start and stop <= high for low, high in spans):
            raise ValueError(f"{label} 版采样未连续覆盖所选区间，不能等长试听")
        pcm = decode(source, origin, start, count)
        if fingerprint(source) != digest:
            raise ValueError(f"试听期间 {label} 版已变化")
        players.append(f"<div><h2>{label} 版</h2>{player(pcm, label + ' 版')}</div>")
        details.append(f"<p>{label} · {escape(path.name)} · {seconds(switch)} 秒换声 · 核对码 {record['核对码']}</p>")
    return (
        page_head("同长两剪 · 对照试听")
        + f"<header><h1>同长两剪 · 接点 {index}</h1><strong>粗剪 [{seconds(start)}, {seconds(stop)}) 秒"
        f" · {seconds(cut)} 秒切画面</strong><p>先各听一遍：哪一刻才听懂回答？再回看画面，动作已经开始了吗？</p></header>"
        + "<section><article>" + "".join(players) + "</article></section>"
        + "<section><details><summary>听完再看版本与切点</summary>" + "".join(details)
        + "<p>换声是换音源，不是台词起点。两版可能听起来完全相同。</p></details></section></body></html>"
    )


def listen(plan, sources, index, cuts, rough, receipt=None):
    segments, data = read_plan(plan, sources)
    if not 1 <= index < len(segments):
        raise ValueError("请指定从 1 起算的相邻两段之间的接点")
    offsets = audio_offsets(cuts, segments)
    version = "仅对照原片，未提供粗剪。"
    record = None
    if rough:
        digest, record, saved = verify(rough, receipt, segments, data)
        if record:
            if cuts and offsets != saved:
                raise ValueError("指定声音切点与粗剪版本不符，请核对文件或使用记录中的切点")
            offsets = saved
            version = f"粗剪与选片记录一致 · 核对码 {record['核对码']} · 不代表已采用"
        else:
            version = "版本待核：没有对应的版本记录，以下切点为待核对的计划。"
        print(version)
    left, right = segments[index - 1:index + 1]
    cut = sum(item.stop - item.start for item in segments[:index])
    shift = offsets[index]
    switch = cut + shift
    if abs(shift) > 10:
        raise ValueError("跨切超过 10 秒，请在原片和粗剪中分段回听")
    before, after = sorted((cut, switch))
    start = max(before - Fraction(1, 2), cut - (left.stop - left.start) + max(0, offsets[index - 1]))
    stop = min(after + Fraction(1, 2), cut + (right.stop - right.start) + min(0, offsets[index + 1]))
    roles = ("切前", "切后")
    if shift:
        roles = ("延续", "让出") if shift > 0 else ("让出", "提前进入")
    windows = [
        (index - 1, left, f"前段 · {roles[0]}", left.stop - cut, start, after),
        (index, right, f"后段 · {roles[1]}", right.start - cut, before, stop),
    ]
    sound_label = f"{seconds(switch)} 秒换声"
    if record and not record["导出有音轨"]:
        sound_label = "指定静音" if record["静音"] else "原片无音轨"
    parts = [
        page_head(f"接点 {index} · 原声对照"),
        f"<header><h1>接点 {index}　·　原声对照</h1><strong>计划：{seconds(cut)} 秒切画面，"
        f"{sound_label}</strong><p>{version}</p><p>各栏按对应文件计时。先听上下文，再单听切口。"
        "有信号不代表有对白。</p></header>",
    ]
    for position, segment, title, offset, begin, end in windows:
        source = ordinary_path(sources[position]).absolute()
        video, _audio, _ticks, origin, _first, _last = locate(source, segment)
        focus_in = before if shift else max(begin, cut - Fraction(1, 5))
        focus_out = after if shift else min(end, cut + Fraction(1, 5))
        parts.append(excerpt(source, origin * Fraction(video["time_base"]), title,
                             begin + offset, end + offset, focus_in + offset, focus_out + offset))
        if fingerprint(source) != segment.digest:
            raise ValueError(f"试听期间原片已变化：{source.name}")
    if rough:
        source = ordinary_path(rough).absolute()
        duration = sum(item.stop - item.start for item in segments)
        origin = rough_origin(source, record, duration)
        focus_in = before if shift else max(start, cut - Fraction(1, 5))
        focus_out = after if shift else min(stop, cut + Fraction(1, 5))
        parts.append(excerpt(source, origin, "指定粗剪", start, stop, focus_in, focus_out))
        if fingerprint(source) != digest:
            raise ValueError("试听期间粗剪已变化")
    return "\n".join(parts) + "</body></html>"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, help="选片.json")
    parser.add_argument("sources", nargs="*", type=Path, help="按选片顺序指定原片，仅读取接点两侧")
    parser.add_argument("--at", type=int, required=True, help="要回听的接点，从 1 开始")
    parser.add_argument("--audio-cut", nargs=2, action="append", default=[], metavar=("接点", "秒差"))
    parser.add_argument("--rough", type=Path, help="可选：已有本地粗剪")
    parser.add_argument("--pair", type=Path, nargs=2, metavar=("甲.mp4", "乙.mp4"), help="对照同一选片的两版粗剪，不读原片")
    parser.add_argument("--range", type=parse_seconds, nargs=2, metavar=("起秒", "止秒"), help="两版共用的粗剪时间范围")
    parser.add_argument("--receipt", type=Path, action="append", help="另行指定版本记录；对照时依次给两次")
    parser.add_argument("--out", type=Path, required=True, help="新的离线试听页.html")
    args = parser.parse_args()
    if args.pair:
        if not args.range or args.sources or args.rough or args.audio_cut:
            parser.error("--pair 必须配合 --range 使用，不另传原片、--rough 或 --audio-cut")
        if args.receipt and len(args.receipt) != 2:
            parser.error("请按两版顺序分别指定 --receipt，或都用同名记录")
    elif args.range or not args.sources:
        parser.error("请传入原片；仅 --pair 可用 --range 指定同一时段")
    elif args.receipt and (not args.rough or len(args.receipt) != 1):
        parser.error("--receipt 需要同时指定 --rough，且只提供一份记录")
    try:
        output = ordinary_path(args.out)
        if output.suffix.lower() != ".html" or output.exists() or not output.parent.is_dir():
            raise ValueError("请在已有工作目录内使用新的 .html 文件名")
        if args.pair:
            page = compare(args.plan, args.pair, args.receipt or [None, None], args.at, args.range)
        else:
            receipt = args.receipt[0] if args.receipt else None
            page = listen(args.plan, args.sources, args.at, args.audio_cut, args.rough, receipt)
        with output.open("x", encoding="utf-8") as stream:
            stream.write(page)
        notice = "含原声片段，不代表已听清对白" if "<audio " in page else "没有可供试听的连续音频，仅列核对结果"
        print(f"已另存：{output}（{notice}）")
    except (ValueError, OSError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
