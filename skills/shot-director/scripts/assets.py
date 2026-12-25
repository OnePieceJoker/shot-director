"""按全剧唯一的版本短名归档和查找本地素材，不改原件或制作表。"""

import argparse
import hashlib
import json
from fractions import Fraction
from pathlib import Path


GROUPS = ("画风", "角色", "场景", "道具", "分镜", "关键帧", "视频", "声音", "其他")
EXTENSIONS = set(
    ".jpg .jpeg .png .webp .gif .bmp .tif .tiff .heic .avif "
    ".mp4 .mov .m4v .webm .mkv .avi .mpg .mpeg .mxf "
    ".wav .mp3 .m4a .aac .flac .ogg".split()
)


def ordinary_path(path):
    absolute = path.absolute()
    for part in (*reversed(absolute.parents), absolute):
        if part.is_symlink():
            raise ValueError(f"不使用符号链接：{part}")
    return path


def valid_name(name):
    return (name not in ("", "无") and name == name.strip() and name.isprintable()
            and not name.startswith(".") and not name.endswith(".")
            and not any(char in name for char in '/\\:|、*?"<>'))


def index_path(project, name):
    if not valid_name(name):
        raise ValueError(f"请用普通文件短名：{name!r}")
    if not ordinary_path(project).is_dir():
        raise ValueError(f"请先建立剧目目录：{project}")
    return ordinary_path(project / "素材库" / "索引" / f"{name}.json")


def media_path(project, group, name, original):
    suffix = Path(original).suffix.lower()
    if group not in GROUPS or suffix not in EXTENSIONS:
        raise ValueError(f"{name}：不支持的分类或媒体扩展名")
    return ordinary_path(project / "素材库" / group / (name + suffix))


def fingerprint(path, output=None):
    if not path.is_file() or not path.stat().st_size:
        raise ValueError(f"素材缺失、为空或不是普通文件：{path}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            if output is not None:
                output.write(chunk)
    return digest.hexdigest()


def read_index(project, name, index):
    if not index.is_file():
        raise ValueError(f"{name}：索引不是普通文件")
    record = json.loads(index.read_text(encoding="utf-8"), parse_float=Fraction)
    if (not isinstance(record, dict) or record.get("短名") != name
            or not isinstance(record.get("原名"), str)
            or not isinstance(record.get("SHA256"), str)):
        raise ValueError(f"{name}：索引与版本不符")
    path = media_path(project, record.get("分类"), name, record["原名"])
    return path, record


def resolve(path, record):
    if path.exists():
        if fingerprint(path) != record["SHA256"]:
            raise ValueError(f"{record['短名']}：副本内容已变，请核对原件")
        return path
    if path.parent.is_dir():
        for candidate in sorted(path.parent.iterdir()):
            if (candidate.name.startswith(".") or candidate.suffix.lower() != path.suffix.lower()
                    or candidate.is_symlink() or not candidate.is_file()):
                continue
            size = candidate.stat().st_size
            if size and size == record.get("字节数", size) and fingerprint(candidate) == record["SHA256"]:
                return candidate
    return None


def indexed(project, name):
    if not valid_name(name):
        return None
    index = index_path(project, name)
    if not index.exists():
        return None
    return read_index(project, name, index)


def lookup(project, name, entry=None):
    entry = entry or indexed(project, name)
    if not entry:
        return None
    path, record = entry
    found = resolve(path, record)
    if found is None:
        raise ValueError(f"素材缺失：{path}")
    return found


def archive(project, group, name, source, closing=None):
    index = index_path(project, name)
    target = media_path(project, group, name, source.name)
    ordinary_path(source)
    expected = None
    if index.exists():
        existing, record = read_index(project, name, index)
        expected = record["SHA256"]
        if closing is not None and record.get("收场") != closing:
            raise ValueError(f"{name} 已归档，请为本次收场另起短名")
        if existing != target or fingerprint(source) != expected:
            raise ValueError(f"{name} 已归档，请为不同版本另起短名")
        found = resolve(existing, record)
        if found is not None:
            return found
    if not source.is_file() or not source.stat().st_size:
        raise ValueError(f"请提供非空本地媒体文件：{source}")

    index.parent.mkdir(parents=True, exist_ok=True)
    target.parent.mkdir(exist_ok=True)
    created = []
    try:
        with target.open("xb") as output:
            created.append(target)
            digest = fingerprint(source, output)
        if fingerprint(target) != digest or (expected is not None and expected != digest):
            raise ValueError(f"{name}：副本校验失败")
        if expected is not None:
            return target
        record = {"短名": name, "分类": group, "原名": source.name, "SHA256": digest,
                  "字节数": target.stat().st_size}
        if closing is not None:
            record["收场"] = closing
        with index.open("x", encoding="utf-8") as stream:
            created.append(index)
            json.dump(record, stream, ensure_ascii=False, indent=2, default=float)
            stream.write("\n")
    except (OSError, ValueError):
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="归档一份授权使用的实物")
    add.add_argument("project", type=Path)
    add.add_argument("group", choices=GROUPS)
    add.add_argument("name", help="含版本的任务短名")
    add.add_argument("source", type=Path)
    find = commands.add_parser("find", help="按短名核对副本；省略短名时核对全部索引")
    find.add_argument("project", type=Path)
    find.add_argument("names", nargs="*")
    args = parser.parse_args()
    project = args.project
    try:
        if args.command == "add":
            path = archive(project, args.group, args.name, args.source)
            print(f"已归档：{path.relative_to(project).as_posix()}")
            return 0
        folder = ordinary_path(project / "素材库" / "索引")
        names = args.names or sorted(path.stem for path in folder.glob("*.json"))
        if not names:
            raise ValueError("没有已归档的素材索引")
        failed = False
        for name in names:
            try:
                path = lookup(project, name)
                if path is None:
                    raise ValueError("未找到归档索引")
                print(f"{name}：{path.relative_to(project).as_posix()}")
            except (OSError, ValueError) as error:
                failed = True
                print(f"需处理：{name}：{error}")
        return int(failed)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
