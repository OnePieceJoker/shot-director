"""按拟剪顺序核对原片与选段，对照切口两侧，不剪片、不自动判断能否接戏。"""

import argparse
import json
import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from assets import fingerprint, ordinary_path
from footage import extract, frame_times, probe, run, select_frames, write_output


def seconds(value):
    return f"{float(value):.9f}".rstrip("0").rstrip(".")


@dataclass
class Segment:
    name: str
    digest: str
    track: int
    start: Fraction
    stop: Fraction
    reason: str

    def label(self):
        return f"{self.name} [{seconds(self.start)}, {seconds(self.stop)}) 秒"

    def record(self):
        return {"原片": self.name, "SHA256": self.digest, "视频轨": self.track,
                "起秒": self.start, "止秒（不含）": self.stop, "选段理由": self.reason}


def read_segment(path):
    if not ordinary_path(path).is_file():
        raise ValueError(f"找不到选段记录：{path}")
    record = json.loads(path.read_text(encoding="utf-8-sig"), parse_float=Fraction)
    return parse_segment(record, path)


def parse_segment(record, path):
    if not isinstance(record, dict):
        raise ValueError(f"选段记录格式不符：{path}")
    name = record.get("原片")
    digest = record.get("SHA256")
    track = record.get("视频轨")
    start, stop = record.get("起秒"), record.get("止秒（不含）")
    reason = record.get("选段理由")
    if (not isinstance(name, str) or not name or not isinstance(digest, str)
            or not re.fullmatch("[0-9a-f]{64}", digest) or type(track) is not int or track < 0
            or type(start) not in (int, Fraction) or type(stop) not in (int, Fraction)
            or not 0 <= start < stop or (reason is not None and not isinstance(reason, str))):
        raise ValueError(f"请使用回片工具生成的选段记录：{path}")
    return Segment(name, digest, track, Fraction(start), Fraction(stop), reason or "")


def check_protected(segments, required):
    for action in required:
        cursor = action.start
        previous = None
        label = f"「{action.reason or '关键动作'}」{action.label()}"
        for index, segment in enumerate(segments):
            if (segment.digest, segment.track) != (action.digest, action.track):
                continue
            start = max(segment.start, action.start)
            stop = min(segment.stop, action.stop)
            if start >= stop:
                continue
            if start < cursor:
                raise ValueError(f"{label} 有重复或倒序，请去掉重叠动作")
            if start > cursor:
                raise ValueError(f"{label} 漏掉 [{seconds(cursor)}, {seconds(start)}) 秒，先核对剪入点和顺序")
            if previous is not None and index != previous + 1:
                raise ValueError(f"{label} 在 {seconds(cursor)} 秒处被其他画面打断")
            cursor, previous = stop, index
        if cursor < action.stop:
            raise ValueError(f"{label} 缺少 [{seconds(cursor)}, {seconds(action.stop)}) 秒，请先核对已有素材")


def read_plan(path, sources=None):
    if not ordinary_path(path).is_file():
        raise ValueError("请指定本地选片记录")
    data = path.read_bytes()
    record = json.loads(data.decode("utf-8-sig"), parse_float=Fraction)
    if not isinstance(record, dict):
        raise ValueError("无效的选片记录")
    if "按拟剪顺序" in record:
        rows = record["按拟剪顺序"]
        required = record.get("已核对连续区间")
        if not isinstance(rows, list) or len(rows) < 2 or not isinstance(required, list):
            raise ValueError("请重新核对接点并提供完整的选片记录")
    else:
        rows, required = [record], []
    if sources is not None and len(rows) != len(sources):
        raise ValueError(f"请按选段顺序明确指定 {len(rows)} 个原片，重复使用也逐段列出")
    segments = [parse_segment(row, path) for row in rows]
    check_protected(segments, [parse_segment(row, path) for row in required])
    return segments, data


def locate(source, segment):
    if fingerprint(source) != segment.digest:
        raise ValueError(f"{source.name} 与选段记录不是同一版，请核对原件")
    video, audio = probe(source)
    if video["index"] != segment.track:
        raise ValueError(f"{source.name} 视频轨与记录不符")
    ticks, end, origin = frame_times(source, video)
    unit = Fraction(video["time_base"])
    stop = segment.stop
    if end and float(stop) == float(end * unit):
        stop = end * unit
    _, _, bounds = select_frames(ticks, end, unit, (segment.start, stop), 2)
    return video, audio, ticks, origin, bounds[0], bounds[-1]


def edges(source, segment, need_head, need_tail):
    source = ordinary_path(source).absolute()
    video, _audio, ticks, _origin, first, last = locate(source, segment)
    unit = Fraction(video["time_base"])
    frames = {}
    info = segment.record()
    info["原片"] = source.name
    if need_head:
        frames["入"] = list(range(first, min(last + 1, first + 3)))
    if need_tail:
        frames["出"] = list(range(max(first, last - 2), last + 1))
    images = {}
    for side, indices in frames.items():
        images[side] = extract(source, video, indices, True, columns=3)
        info[side] = [{"帧号": index, "起秒": ticks[index] * unit} for index in indices]
    if fingerprint(source) != segment.digest:
        raise ValueError(f"{source.name} 在抽帧期间已改变")
    return info, images


def compare(takes, protected, folder):
    if ordinary_path(folder).exists() or not folder.parent.is_dir():
        raise ValueError("请在已有工作目录内指定一个不存在的输出目录")
    segments = [read_segment(record) for _source, record in takes]
    required = [read_segment(path) for path in protected]
    check_protected(segments, required)
    files, plan = {}, []
    tail = None
    for index, ((source, _record), segment) in enumerate(zip(takes, segments)):
        info, images = edges(source, segment, index > 0, index < len(takes) - 1)
        plan.append(info)
        if index:
            name = f"接点{index:02}.png"
            files[name] = run("ffmpeg", "-v", "error", "-f", "image2pipe", "-c:v", "png",
                              "-i", "pipe:0", "-vf", "tile=1x2", "-frames:v", "1",
                              "-c:v", "png", "-f", "image2pipe", "pipe:1", data=tail + images["入"])
            print(f"{name} 上排：{segments[index - 1].label()} → 下排：{segment.label()}")
        tail = images.get("出")
    report = {"状态": "候选，接点待核", "按拟剪顺序": plan,
              "已核对连续区间": [action.record() for action in required]}
    files["选片.json"] = (json.dumps(report, ensure_ascii=False, indent=2, default=float) + "\n").encode()
    write_output(folder, files)
    print("指定区间连续且只用一次。" if required else "未指定必须保留的动作区间。")
    print("请看图核对动作相位、方向和接触状态；不代表接戏成立或已剪入。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--take", nargs=2, action="append", type=Path, required=True,
                        metavar=("原片", "选段.json"), help="按拟剪顺序列出原片与回片记录")
    parser.add_argument("--protect", action="append", type=Path, default=[],
                        metavar="选段.json", help="必须连续保留一次的原片动作区间，可重复指定")
    parser.add_argument("--out", type=Path, required=True, help="新建接点复核目录")
    args = parser.parse_args()
    if len(args.take) < 2:
        parser.error("请至少提供两段；单段直接用 footage.py 复核")
    try:
        compare(args.take, args.protect, args.out)
    except (OSError, ValueError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
