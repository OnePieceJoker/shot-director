"""只读检查制作表或整部剧，追踪引用、预算和续拍进度。"""

import argparse
import re
from pathlib import Path

from assets import indexed, lookup
from production import Production, load
from wrap import resume as resume_closing


def check_tasks(book, errors, notes, affected):
    seen = set()
    for name, task in book.tasks.items():
        label = f"{book.origins[name]} · {name}"
        if task.kind not in ("图", "视频", "处理", "已有", "实拍"):
            errors.append(f"{label}：类型无效「{task.kind}」")
        if task.status not in ("待做", "已发卡", "未核验", "可用", "待修", "停用"):
            errors.append(f"{label}：状态无效「{task.status}」")
        if task.status in ("未核验", "待修"):
            notes.append(f"{label}：{task.status}")
        if task.kind == "处理" and not task.inputs:
            errors.append(f"{label}：处理需要来源")
        for source in task.inputs:
            if source not in seen:
                errors.append(f"{label}：依赖「{source}」不存在或排在它之后")
            elif book.tasks[source].status == "停用" and task.status != "停用":
                errors.append(f"{label}：依赖「{source}」已停用")
            if source in affected and task.status != "停用":
                affected.add(name)
        seen.add(name)
        if task.kind in ("图", "视频"):
            if task.count != "?" and not re.fullmatch(r"[0-9]{1,9}", task.count):
                errors.append(f"{label}：已用应为非负整数或 ?")
            elif task.status == "可用" and task.count != "?" and not int(task.count):
                errors.append(f"{label}：生成结果已可用但已用为 0，未知填 ?，现成素材用已有")
        elif task.count != "0":
            errors.append(f"{label}：已有、实拍和处理的已用应为 0")


def budget(tasks, label, limit, errors, notes):
    used = sum(int(task.count) for task in tasks if re.fullmatch(r"[0-9]{1,9}", task.count))
    pending = sum(task.status in ("待做", "已发卡") for task in tasks)
    unknown = any(task.count == "?" for task in tasks)
    extra = "，另有次数未知" if unknown else ""
    notes.append(f"{label}：已知使用 {used} 次{extra}，待做或已发卡 {pending} 项")
    if limit is None:
        return False
    if used > limit:
        errors.append(f"{label}：已知使用次数超出上限 {limit}")
    elif used + pending > limit:
        errors.append(f"{label}：按待做和已发卡各一次计算，计划会超出上限 {limit}")
    if unknown:
        notes.append(f"{label}：余量未知，先核实或改用不消耗次数的拍法")
    elif used + pending <= limit:
        notes.append(f"{label}：上限 {limit}，按表内计划还可机动 {limit - used - pending} 次")
    return unknown or used >= limit


def check_budget(book, errors, notes):
    images = []
    videos = []
    groups = {label: [] for label in book.limits}
    for task in book.tasks.values():
        if task.kind == "图":
            images.append(task)
        if task.kind == "视频":
            videos.append(task)
            groups[book.origins[task.name]].append(task)
    budget(images, "图", None, errors, notes)
    blocked = set()
    if len(groups) > 1 or book.limit is not None:
        if budget(videos, "全剧视频", book.limit, errors, notes):
            blocked.update(groups)
    for label, tasks in groups.items():
        if book.limits[label] is not None or (len(groups) == 1 and book.limit is None):
            if budget(tasks, label + " · 视频", book.limits[label], errors, notes):
                blocked.add(label)
    return blocked


def check_timeline(book, errors, notes, affected):
    ends = {}
    shots = set()
    review = []
    for shot in book.shots:
        label = f"{shot.episode} 集 {shot.number} 镜"
        key = (shot.episode, shot.number)
        if not all(key) or key in shots:
            errors.append(f"{label}：集或镜号为空，或同集镜号重复")
        shots.add(key)
        if shot.source not in book.tasks or book.tasks[shot.source].status == "停用":
            errors.append(f"{label}：画面「{shot.source}」不存在或已停用")
        if shot.source in affected:
            review.append(f"{shot.episode}/{shot.number}")
        previous = ends.get(shot.episode, 0)
        if shot.start != previous:
            errors.append(f"{label}：时间不连续，应从 {previous} 秒开始")
        if shot.end <= shot.start:
            errors.append(f"{label}：止秒须大于起秒")
        ends[shot.episode] = shot.end
    for episode, end in ends.items():
        notes.append(f"{episode} 集时间线结束于 {end} 秒")
    if affected:
        notes.append("表内关联镜头（集/镜）：" + ("、".join(review) or "未列出"))
    previous = {}
    for caption in book.captions:
        label = f"{caption.episode} 集 {caption.start} 秒字幕"
        if caption.episode not in ends or caption.end > ends[caption.episode]:
            errors.append(f"{label}：没有对应集的时间线或超出片长")
        if not caption.text or caption.end <= caption.start:
            errors.append(f"{label}：字幕为空或止秒不晚于起秒")
        if caption.start < previous.get(caption.episode, 0):
            errors.append(f"{label}：字幕重叠或倒序")
        previous[caption.episode] = caption.end


def check_inputs(project, book, task, errors, notes):
    for name in task.inputs:
        required = book.tasks[name].detail.startswith("已归档")
        try:
            entry = indexed(project, name)
            if book.tasks[name].detail.startswith("已归档收场") or (entry and "收场" in entry[1]):
                resume_closing(project, name, notes, task=book.tasks[name], entry=entry)
                continue
            path = lookup(project, name, entry) if entry else None
            if path is not None:
                notes.append(f"本镜输入「{name}」：{path.relative_to(project).as_posix()}")
            elif required:
                errors.append(f"「{name}」标为已归档但缺少索引，请找回原版")
            else:
                notes.append(f"本镜输入「{name}」：未查到归档，请核对持有情况")
        except (OSError, ValueError) as error:
            errors.append(f"本镜输入「{name}」：{error}")


def next_action(book, blocked, project, errors, notes):
    waiting = []
    pending = None
    ready = set()
    for name, task in book.tasks.items():
        missing = [source for source in task.inputs if source not in ready]
        if task.status in ("可用", "停用"):
            if task.status == "可用" and not missing:
                ready.add(name)
            continue
        label = f"{name}（{book.origins[name]}）"
        if pending:
            if task.status == "待做" and task.kind == "处理" and not missing:
                return f"{pending}；另有独立处理候选：{label}，未核实物与接戏"
        elif task.status == "未核验":
            waiting.append(f"{label}：未核验，精确接镜前先确认")
        elif task.status in ("待修", "已发卡"):
            pending = f"待处理：{label}：{task.status}，先核对结果，勿重复提交"
        elif missing:
            waiting.append(f"{label}：等待 {'、'.join(missing)}")
        elif task.kind == "视频" and book.origins[name] in blocked:
            waiting.append(f"{label}：先核对视频余量")
        else:
            if project is not None:
                check_inputs(project, book, task, errors, notes)
            return "下一步：" + label + (f"；另有待处理：{waiting[0]}" if waiting else "")
    if pending:
        return pending
    if waiting:
        return "待处理：" + waiting[0]
    return "没有待做任务，请核对剪辑与收场；不代表成片通过。"


def recall_repairs(book, issue, resume, errors, notes):
    topics = {}
    for repair in book.repairs:
        if repair.source not in book.tasks:
            errors.append(f"{repair.location}：返修来源任务「{repair.source}」不存在")
            continue
        topics.setdefault(repair.issue, []).append(repair)
    if issue is None:
        if resume and topics:
            names = [name + ("（仅演练）" if all(item.outcome == "演练" for item in cases) else "")
                     for name, cases in topics.items()]
            notes.append("本剧返修记录（--recall 问题名）：" + "、".join(names))
        return
    if issue not in topics:
        notes.append(f"本次读取范围内没有「{issue}」的返修记录")
        return
    notes.append(f"返修复盘「{issue}」：先比对本镜条件；剪入不等于有效，演练不作实拍依据。")
    for repair in sorted(topics[issue], key=lambda item: item.outcome == "演练"):
        notes.append(f"{repair.location} · {repair.source} · {repair.outcome} / 采用：{repair.adoption}\n"
                     f"  条件：{repair.conditions}；偏差：{repair.failure}\n"
                     f"  改法：{repair.change}；复核：{repair.evidence}")


def inspect(book, impact=None, resume=False, project=None, recall=None):
    errors, notes = list(book.errors), []
    affected = set() if impact is None else {impact}
    check_tasks(book, errors, notes, affected)
    blocked = check_budget(book, errors, notes)
    if impact is not None:
        if impact not in book.tasks:
            errors.append(f"找不到任务「{impact}」")
        else:
            notes.append("需复核的任务：" + "、".join(name for name in book.tasks if name in affected))
    check_timeline(book, errors, notes, affected)
    recall_repairs(book, recall, resume, errors, notes)
    if resume and not errors:
        action = next_action(book, blocked, project, errors, notes)
        if not errors:
            notes.append(action)
    return errors, notes


def check(text, impact=None):
    book = Production()
    book.add(text)
    return inspect(book, impact)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path, help="制作表.md 或剧目目录")
    parser.add_argument("--impact", metavar="任务名", help="按表内依赖追踪受影响的任务和镜头")
    parser.add_argument("--resume", action="store_true", help="找下一项或待确认结果；传剧目目录时核对下一项的归档输入")
    parser.add_argument("--recall", metavar="问题名", help="按问题名核对本剧历次返修结果和适用条件")
    args = parser.parse_args()
    try:
        project = args.table if args.table.is_dir() else None
        errors, notes = inspect(load(args.table), args.impact, args.resume, project, args.recall)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    for error in errors:
        print("需处理：", error)
    for note in notes:
        print(note)
    if not errors:
        print("表内检查通过，不代表实拍、预算余量或成片已核验。")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
