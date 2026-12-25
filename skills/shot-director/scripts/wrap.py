"""按实际采用的源区间归档收场帧，异机只读核对或补回缺失的同版画面。"""

import argparse
import tempfile
from fractions import Fraction
from pathlib import Path

from assets import archive, fingerprint, index_path, indexed, resolve, valid_name
from footage import extract
from takes import locate, parse_segment, read_plan, seconds


def original(project, segment):
    name = segment.name
    entry = indexed(project, name)
    if not entry:
        raise ValueError(f"未带原片索引：{name}")
    path, record = entry
    if record["分类"] != "视频" or record["SHA256"] != segment.digest:
        raise ValueError(f"原片「{name}」与采用区间版本不符")
    found = resolve(path, record)
    if found is None:
        raise ValueError(f"缺少原片「{name}」")
    return found.absolute()


def store_frame(project, name, source, segment, located, closing):
    video, _audio, ticks, _origin, _first, last = located
    stamp = seconds(ticks[last] * Fraction(video["time_base"]))
    if (last, stamp) != (closing["帧号"], closing["帧起秒"]):
        raise ValueError("剪出帧与收场记录不符，请核对原片和切点")
    image = extract(source, video, [last], False)
    if fingerprint(source) != segment.digest:
        raise ValueError("取帧期间原片已变化")
    with tempfile.TemporaryDirectory(dir=project) as folder:
        still = Path(folder) / "剪出帧.png"
        still.write_bytes(image)
        return archive(project, "关键帧", name, still, closing)


def save(project, name, shot, plan, sources):
    index_path(project, name)
    if not shot.strip() or not shot.isprintable():
        raise ValueError("请指定实际收场的集场镜号")
    segments, _data = read_plan(plan, sources)
    for segment, short in zip(segments, sources):
        segment.name = short
        segment.reason = ""
        source = original(project, segment)
        located = locate(source, segment)
    video, _audio, ticks, _origin, _first, last = located
    closing = {"状态": "已采用", "镜号": shot, "按采用顺序": [item.record() for item in segments],
               "帧号": last, "帧起秒": seconds(ticks[last] * Fraction(video["time_base"]))}
    return store_frame(project, name, source, segments[-1], located, closing)


def read_closing(project, name, entry):
    index = index_path(project, name)
    if not entry:
        raise ValueError(f"未找到「{name}」收场索引，请核对实际采用版本")
    path, record = entry
    closing = record.get("收场")
    if (record["分类"] != "关键帧" or not isinstance(closing, dict)
            or closing.get("状态") != "已采用" or not isinstance(closing.get("镜号"), str)
            or not closing["镜号"].strip() or type(closing.get("帧号")) is not int
            or closing["帧号"] < 0 or not isinstance(closing.get("帧起秒"), str)
            or not isinstance(closing.get("按采用顺序"), list) or not closing["按采用顺序"]):
        raise ValueError(f"「{name}」没有有效的已采用记录，不能从候选推断收场")
    segments = [parse_segment(row, index) for row in closing["按采用顺序"]]
    if not all(valid_name(item.name) for item in segments):
        raise ValueError("收场记录含无效素材短名")
    return path, record, segments


def resume(project, name, notes, task=None, restore=False, entry=None):
    path, record, segments = read_closing(project, name, entry or indexed(project, name))
    closing = record["收场"]
    final = segments[-1]
    if task and (task.kind != "处理" or task.inputs != [final.name]):
        raise ValueError(f"收场帧「{name}」应只依赖实际剪出原片「{final.name}」，请核对制作表")
    notes.append(f"{closing['镜号']} 已采用：{' → '.join(item.label() for item in segments)}；"
                 f"剪出帧号 {closing['帧号']}，该帧始于原片 {closing['帧起秒']} 秒")
    frame = resolve(path, record)
    if frame is None:
        try:
            source = original(project, final)
        except ValueError as error:
            raise ValueError(f"只需找回已采用的收场帧「{name}」（{error}）") from error
        if not restore:
            raise ValueError(f"缺少收场帧「{name}」，可从本地「{final.name}」按记录恢复，不必重拍")
        frame = store_frame(project, name, source, final, locate(source, final), closing)
    notes.append(f"本镜输入「{name}」：{frame.relative_to(project).as_posix()}")
    if task is None:
        for segment in segments:
            try:
                source = original(project, segment)
                notes.append(f"原片「{segment.name}」：{source.relative_to(project.absolute()).as_posix()}")
            except (OSError, ValueError) as error:
                notes.append(f"仅接帧不需补片；重剪前复核：{error}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command, title in (("save", "保存实际采用的收场"), ("show", "只读核对收场"),
                           ("restore", "从已归档原片恢复缺失的同版帧")):
        sub = commands.add_parser(command, help=title)
        sub.add_argument("project", type=Path)
        sub.add_argument("name", help="收场帧版本短名")
        if command == "save":
            sub.add_argument("plan", type=Path, help="实际采用的选片.json 或选段.json")
            sub.add_argument("sources", nargs="+", help="依次指定每段已归档视频短名")
            sub.add_argument("--shot", required=True, help="实际收场的集场镜号")
            sub.add_argument("--adopted", action="store_true", required=True, help="用户已确认这版实际剪入")
    args = parser.parse_args()
    notes = []
    try:
        if args.command == "save":
            save(args.project, args.name, args.shot, args.plan, args.sources)
        resume(args.project, args.name, notes, restore=args.command == "restore")
    except (OSError, ValueError, ArithmeticError) as error:
        for note in notes:
            print(note)
        parser.error(str(error))
    for note in notes:
        print(note)


if __name__ == "__main__":
    main()
