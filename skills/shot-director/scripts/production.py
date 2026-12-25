"""单表和剧目目录共用的制作记录读取器。"""

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional


SECONDS = re.compile(r"[0-9]{1,9}(?:\.[0-9]{1,3})?")


@dataclass
class Task:
    name: str
    kind: str
    sources: str
    status: str
    count: str
    detail: str

    @property
    def inputs(self):
        return [] if self.sources == "无" else [name.strip() for name in self.sources.split("、")]


@dataclass
class Shot:
    episode: str
    number: str
    start: Decimal
    end: Decimal
    source: str
    action: str = ""
    sound: str = ""


@dataclass
class Caption:
    episode: str
    start: Decimal
    end: Decimal
    text: str


def caption_parts(episode, start, end, text, tail="", reveal=""):
    if not tail and not reveal:
        return [Caption(episode, start, end, text)]
    if not tail or not reveal:
        raise ValueError("后段原文和揭晓秒须同时填写或同时留空")
    if not text.endswith(tail) or text == tail:
        raise ValueError("后段原文须与字幕末尾逐字一致（含标点），并保留非空前段")
    if not SECONDS.fullmatch(reveal) or not start < Decimal(reveal) < end:
        raise ValueError("揭晓秒须在本句起止之间，最多三位小数")
    split = Decimal(reveal)
    return [Caption(episode, start, split, text[:-len(tail)]), Caption(episode, split, end, tail)]


@dataclass
class Repair:
    issue: str
    source: str
    conditions: str
    failure: str
    change: str
    evidence: str
    outcome: str
    adoption: str
    location: str


def table(lines, title, columns, errors, extra=""):
    heading = "## " + title
    fields = columns.split()
    if title != "任务" and heading not in lines:
        if any(line.startswith("|") and all(key in line for key in fields) for line in lines):
            errors.append(f"发现表头，缺少「{heading}」标题")
        return
    if lines.count(heading) != 1:
        errors.append(f"需要一个「{heading}」标题")
        return
    start = lines.index(heading) + 1
    rows = []
    for number, line in enumerate(lines[start:], start + 1):
        if line.startswith("#"):
            break
        if not line:
            continue
        cells = [cell.strip() for cell in line[1:-1].split("|")]
        if not rows and cells == fields + extra.split():
            fields = cells
        if not line.startswith("|") or not line.endswith("|") or len(cells) != len(fields):
            errors.append(f"第 {number} 行：{title}应有 {len(fields)} 列，首尾用 |")
            continue
        rows.append((number, cells))
    if len(rows) < 3 or rows[0][1] != fields:
        errors.append(f"{title}缺表头或数据：{' | '.join(fields)}")
        return
    if not all(re.fullmatch(r":?-{3,}:?", cell) for cell in rows[1][1]):
        errors.append(f"{title}表头后缺分隔行")
    yield from rows[2:]


def read_repairs(lines, label, errors):
    columns = "问题 来源任务 适用条件 失败依据 改法 复核依据 结果 采用"
    if not any(line.startswith("|") and "来源任务" in line and "复核依据" in line for line in lines):
        return
    unknown = {"无", "未知", "待核", "未核验", "?", "？", "-"}
    for number, cells in table(lines, "返修复盘", columns, errors):
        repair = Repair(*cells, f"{label}:{number}")
        if not all(cells):
            errors.append(f"第 {number} 行：返修复盘不能留空，未核实的结果记待核")
        elif repair.outcome not in ("有效", "无效", "待核", "演练"):
            errors.append(f"第 {number} 行：返修结果应为有效、无效、待核或演练")
        elif repair.adoption not in ("已剪入", "未剪入", "未知"):
            errors.append(f"第 {number} 行：采用情况应为已剪入、未剪入或未知")
        elif repair.outcome == "演练" and repair.adoption != "未知":
            errors.append(f"第 {number} 行：演练不记实际采用，采用填未知")
        elif repair.outcome in ("有效", "无效") and unknown.intersection(
                (repair.conditions, repair.failure, repair.change, repair.evidence)):
            errors.append(f"第 {number} 行：缺少条件、偏差、改法或复核依据，结果应记待核")
        else:
            yield repair


def read_limit(lines, key, errors):
    limits = [line for line in lines if line.startswith(key)]
    if not limits:
        return None
    match = re.fullmatch(key + r"[：:]\s*([0-9]{1,9})", limits[0])
    if len(limits) != 1 or not match:
        errors.append(f"{key}只能写一行，值为非负整数")
        return None
    return int(match.group(1))


@dataclass
class Production:
    tasks: dict = field(default_factory=dict)
    shots: list = field(default_factory=list)
    captions: list = field(default_factory=list)
    limits: dict = field(default_factory=dict)
    origins: dict = field(default_factory=dict)
    episodes: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)
    limit: Optional[int] = None
    repairs: list = field(default_factory=list)

    def add(self, text, label="制作表", episode=None):
        lines = [line.strip() for line in text.splitlines()]
        errors = []
        self.limits[label] = read_limit(lines, "视频上限", errors)
        for number, cells in table(lines, "任务", "任务名 类型 依赖 状态 已用 说明", errors):
            task = Task(*cells)
            if not task.name or task.name == "无" or "、" in task.name or task.name in self.tasks:
                errors.append(f"第 {number} 行：任务名无效或重复「{task.name}」")
                continue
            self.tasks[task.name] = task
            self.origins[task.name] = label
        self.repairs.extend(read_repairs(lines, label, errors))
        timeline = table(lines, "时间线", "集 镜号 起秒 止秒 画面", errors, "动作 声音与切点")
        captions = table(lines, "字幕", "集 起秒 止秒 字幕", errors, "后段原文 揭晓秒")
        for rows, offset, kind, target in (
            (timeline, 2, Shot, self.shots), (captions, 1, Caption, self.captions)
        ):
            for number, cells in rows:
                if episode is not None and cells[0].lstrip("0") != str(episode):
                    errors.append(f"第 {number} 行：集号与所在目录不一致")
                if kind is Shot:
                    key = cells[0].lstrip("0") if cells[0].isdecimal() else cells[0]
                    owner = self.episodes.setdefault(key, (label, cells[0]))
                    if owner != (label, cells[0]):
                        errors.append(f"第 {number} 行：同集时间线已记为 {owner[0]} 中的 {owner[1]} 集")
                times = cells[offset:offset + 2]
                if not all(SECONDS.fullmatch(value) for value in times):
                    errors.append(f"第 {number} 行：起秒、止秒须为非负数字，最多三位小数")
                    continue
                cells[offset:offset + 2] = map(Decimal, times)
                if kind is Caption:
                    try:
                        target.extend(caption_parts(*cells))
                    except ValueError as error:
                        errors.append(f"第 {number} 行：{error}")
                else:
                    target.append(kind(*cells))
        self.errors.extend(f"{label}：{error}" for error in errors)


def read_file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"请使用普通文件：{path}")
    return path.read_text(encoding="utf-8-sig")


def load(path):
    book = Production()
    if not path.is_dir():
        book.add(read_file(path), path.name)
        return book
    if path.is_symlink():
        raise ValueError("剧目目录不能是符号链接")
    project = path / "项目.md"
    if project.exists():
        lines = [line.strip() for line in read_file(project).splitlines()]
        book.limit = read_limit(lines, "全剧视频上限", book.errors)
    shared = path / "制作表.md"
    if shared.exists():
        book.add(read_file(shared))
    episodes = {}
    for folder in path.iterdir():
        match = re.fullmatch(r"第([0-9]{1,9})集", folder.name)
        if not match:
            continue
        if folder.is_symlink():
            raise ValueError(f"不读取链接目录：{folder}")
        sheet = folder / "制作表.md"
        if not sheet.exists():
            continue
        number = int(match.group(1))
        if not number or number in episodes:
            raise ValueError(f"集号为零或重复：{folder.name}")
        episodes[number] = sheet
    for number, sheet in sorted(episodes.items()):
        book.add(read_file(sheet), str(sheet.relative_to(path)), number)
    if not book.limits:
        raise ValueError("未找到制作表.md 或 第NN集/制作表.md")
    return book
