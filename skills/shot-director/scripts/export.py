"""从已校验的制作表创建离线分镜页、单集观众试看或 SRT，不覆盖已有文件。"""

import argparse
import base64
import hashlib
import json
from collections import Counter
from html import escape
from pathlib import Path

from check import inspect
from blocking import load_blocking
from production import load


PLAYER = """<dialog aria-label="动态分镜预演">
  <div class="player-head">
    <strong id="episode"></strong><span>静帧预演 · 无声</span>
    <button id="close" aria-label="关闭预演">关闭 ✕</button>
  </div>
  <div class="stage">
    <div id="frame"></div>
    <div id="notes"></div>
  </div>
  <div id="caption"></div>
  <div class="transport">
    <input type="range" min="0" step="1" value="0" aria-label="本集进度">
    <div class="controls">
      <button id="previous">上一镜</button>
      <button id="play">暂停</button>
      <button id="next">下一镜</button>
      <span id="clock"></span>
    </div>
  </div>
</dialog>"""


def timestamp(seconds):
    total, millis = divmod(int(seconds * 1000), 1000)
    minutes, seconds = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"


def subtitles(book, episode):
    blocks = []
    for cue in book.captions:
        if cue.episode == episode:
            times = f"{timestamp(cue.start)} --> {timestamp(cue.end)}"
            blocks.append(f"{len(blocks) + 1}\n{times}\n{cue.text}\n")
    if not blocks:
        raise ValueError(f"没有第 {episode} 集的字幕，核对集号和字幕表")
    return "\n".join(blocks)


def stills(folder, sources):
    images = {}
    if not folder:
        return images
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError("请指定普通的剧照目录")
    formats = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp"}
    size = 0
    for path in folder.iterdir():
        kind = formats.get(path.suffix.lower())
        if not kind or path.stem not in sources:
            continue
        if path.is_symlink() or not path.is_file() or path.stem in images:
            raise ValueError(f"请检查同名剧照、链接或非普通文件：{path.name}")
        size += path.stat().st_size * sources[path.stem]
        if size > 20 * 1024 * 1024:
            raise ValueError("剧照合计超过 20 MiB，请先缩小副本或分批导出")
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        images[path.stem] = f"data:image/{kind};base64,{data}"
    if not images:
        raise ValueError("没有匹配的剧照，请用画面任务名作为图片文件名")
    return images


def page(title, parts, mode, blocking=False):
    styles = Path(__file__).with_name("board.css").read_text(encoding="utf-8")
    script = Path(__file__).with_name("board.js").read_text(encoding="utf-8")
    if blocking:
        styles += Path(__file__).with_name("blocking.css").read_text(encoding="utf-8")
        script += Path(__file__).with_name("blocking.js").read_text(encoding="utf-8")
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode("ascii")
    return "\n".join([
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"""<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'sha256-{digest}'">""",
        f'<title>{escape(title)}</title><style>{styles}</style><body class="{mode}"><main>',
        *parts,
        f'</main>{PLAYER}<script>{script}</script></body></html>',
    ])


def caption_tags(cues):
    for cue in cues:
        yield (f'<span hidden data-start="{int(cue.start * 1000)}" data-end="{int(cue.end * 1000)}">'
               f'{escape(cue.text)}</span>')


def screening(book, episode, folder=None):
    shots = [shot for shot in book.shots if shot.episode == episode]
    if not shots:
        raise ValueError(f"没有第 {episode} 集的时间线，请核对集号")
    images = stills(folder, Counter(shot.source for shot in shots))
    cues = [cue for cue in book.captions if cue.episode == episode]
    if not images and not cues:
        raise ValueError("本集没有剧照或字幕，无法试看；查看动作说明请用 --board")
    parts = [
        '<header><small>SHOT DIRECTOR　/　观众试看</small><h1>无声预演</h1>',
        '<p>请先从头看一遍，不暂停、不回看。</p></header>',
        f'<section data-duration="{int(shots[-1].end * 1000)}">',
        '<h2><b>静帧试看</b><button class="preview" hidden>▶　开始试看</button></h2>',
        '<noscript>请启用 JavaScript 后试看。</noscript>',
    ]
    if not images:
        parts.append('<p>仅有字幕，不能判断画面。</p>')
    elif any(shot.source not in images for shot in shots):
        parts.append('<p>部分画面缺失，空缺不代表剧情留白。</p>')
    parts.append('<div hidden>')
    for shot in shots:
        parts.append(f'<article data-start="{int(shot.start * 1000)}">')
        if shot.source in images:
            parts.append(f'<img alt="" src="{images[shot.source]}">')
        parts.append('</article>')
    parts.extend(caption_tags(cues))
    parts.append('</div></section>')
    return page("观众试看", parts, "screening")


def board(book, title, folder=None, blocking=None):
    if not book.shots:
        raise ValueError("分镜预览需要时间线")
    episodes = {}
    for shot in book.shots:
        episodes.setdefault(shot.episode, []).append(shot)
    images = stills(folder, Counter(shot.source for shot in book.shots))
    captions = {}
    for cue in book.captions:
        captions.setdefault(cue.episode, []).append(cue)
    parts = [
        '<header><small>SHOT DIRECTOR　/　分镜预览</small>',
        f'<h1>{escape(title)}</h1><p>{len(episodes)} 集　·　{len(book.shots)} 段画面　·　'
        f'{len(book.tasks)} 项素材</p></header><nav>',
    ]
    for index, episode in enumerate(episodes):
        parts.append(f'<a href="#episode-{index}">第 {escape(episode)} 集</a>')
    parts.append('<a href="#assets">素材索引</a></nav>')
    for index, (episode, shots) in enumerate(episodes.items()):
        scenes = blocking.get(episode) if blocking else None
        parts.append(f'<section id="episode-{index}" data-duration="{int(shots[-1].end * 1000)}">'
                     f'<h2><b>第 {escape(episode)} 集</b>'
                     f'<span>{shots[-1].end} 秒　/　{len(shots)} 镜</span>'
                     '<button class="preview" hidden>▶　播放预演</button>')
        if scenes:
            parts.append('<button class="preview blocking" hidden>▶　调度预演</button>')
        parts.append('</h2>')
        if scenes:
            parts.append(f'<div class="plans" hidden>{escape(json.dumps(scenes, ensure_ascii=False))}</div>')
            parts.append('<p>调度为平视示意，非实拍。选「调度预演」看走位和视野；未排的镜头沿用静帧或文字。</p>')
        parts.append('<div class="track">')
        for shot in shots:
            parts.append(f'<i style="flex:{shot.end - shot.start}"></i>')
        parts.append('</div><div class="grid">')
        for shot in shots:
            task = book.tasks[shot.source]
            state = "ready" if task.status == "可用" else "plan"
            parts.append(f'<article data-start="{int(shot.start * 1000)}" data-number="{escape(shot.number)}">'
                         f'<div class="top"><b>镜 {escape(shot.number)}</b>'
                         f'<time>{shot.start} – {shot.end} 秒</time></div>')
            if shot.source in images:
                parts.append(f'<img alt="{escape(shot.source)}" src="{images[shot.source]}">')
            parts.append(f'<h3>{escape(shot.source)} <em class="{state}">{escape(task.status)}</em></h3>'
                         f'<p>{escape(shot.action or task.detail or "未记动作")}</p>')
            if shot.sound:
                parts.append(f'<aside>{escape(shot.sound)}</aside>')
            parts.append('</article>')
        parts.append('</div>')
        parts.extend(caption_tags(captions.get(episode, [])))
        parts.append('</section>')
    parts.append('<section id="assets"><h2>素材索引</h2>')
    for task in book.tasks.values():
        parts.append(f'<div class="asset"><b>{escape(task.name)}</b>'
                     f'<span>{escape(task.kind)} · {escape(task.status)}</span>'
                     f'<span>来源：{escape(task.sources)}</span><span>{escape(task.detail)}</span></div>')
    parts.append('</section><footer>按制作表预览 · 不是成片验收记录</footer>')
    return page(f"{title} · 分镜预览", parts, "board", bool(blocking))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path, help="制作表文件或剧目目录")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--board", type=Path, metavar="预览.html")
    mode.add_argument("--screening", nargs=2, metavar=("集号", "试看.html"))
    mode.add_argument("--srt", nargs=2, metavar=("集号", "字幕.srt"))
    parser.add_argument("--title", help="分镜页标题")
    parser.add_argument("--blocking", type=Path, help="仅用于 --board：嵌入场景、人物和机位调度 JSON")
    parser.add_argument("--stills", type=Path, help="可选：嵌入指定目录中与画面任务同名的剧照")
    args = parser.parse_args()
    if args.blocking and not args.board:
        parser.error("调度只用于 --board，不带入观众试看或字幕")
    try:
        book = load(args.table)
        errors, _notes = inspect(book)
        if errors:
            raise ValueError("\n".join(errors))
        if args.board:
            output = args.board
            blocking = load_blocking(args.blocking, book.shots) if args.blocking else None
            content = board(book, args.title or args.table.stem, args.stills, blocking)
            suffix = ".html"
        elif args.screening:
            if args.title is not None:
                raise ValueError("观众试看不带剧名，请去掉 --title")
            episode, filename = args.screening
            output = Path(filename)
            content = screening(book, episode, args.stills)
            suffix = ".html"
        else:
            if args.stills or args.title:
                raise ValueError("字幕导出不使用 --stills 或 --title")
            episode, filename = args.srt
            output = Path(filename)
            content = subtitles(book, episode)
            suffix = ".srt"
        if output.suffix.lower() != suffix:
            raise ValueError(f"输出文件应以 {suffix} 结尾")
        with output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
    except FileExistsError:
        parser.error("输出文件已存在，换个文件名以保留旧版")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"已导出：{output}")


if __name__ == "__main__":
    main()
