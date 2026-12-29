"""把一场共用的布景、人物轨迹和各镜机位对齐到制作表。"""

import json

from production import read_file


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f"调度中有重名字段：{key}")
        fields[key] = value
    return fields


def numbers(row, bounds, label):
    if not isinstance(row, list) or len(row) != len(bounds):
        raise ValueError(f"{label}：需要 {len(bounds)} 个数")
    for value, (low, high) in zip(row, bounds):
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError(f"{label}：{value} 不在 {low} 到 {high} 之间")


def track(keys, start, end, space, label, camera=False):
    if not isinstance(keys, list) or not keys:
        raise ValueError(f"{label}：缺少定位点")
    bounds = [(float(start), float(end)), *space, (0, 360)]
    if camera:
        bounds.append((5, 150))
    previous = -1
    for row in keys:
        numbers(row, bounds, label)
        millis = round(row[0] * 1000)
        if millis / 1000 != row[0] or millis <= previous:
            raise ValueError(f"{label}：秒数须严格递增，最多三位小数")
        previous = millis


def load_blocking(path, shots):
    scenes = json.loads(read_file(path), object_pairs_hook=unique_fields)
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("调度文件应为非空场景数组")
    episodes = {}
    for shot in shots:
        episodes.setdefault(shot.episode, {})[shot.number] = shot
    result = {}
    used = set()
    for index, scene in enumerate(scenes, 1):
        label = f"调度第 {index} 场"
        if not isinstance(scene, dict) or set(scene) != {"集", "场景", "场地", "墙", "人物", "机位"}:
            raise ValueError(f"{label}：请填写集、场景、场地、墙、人物、机位")
        episode = scene["集"]
        if not isinstance(episode, str) or episode not in episodes:
            raise ValueError(f"{label}：集号不在时间线中")
        if not isinstance(scene["场景"], str) or not scene["场景"].strip():
            raise ValueError(f"{label}：场景名不能为空")
        numbers(scene["场地"], [(0.1, 1000)] * 2, label + "场地")
        space = [(0, length) for length in scene["场地"]]
        if not isinstance(scene["墙"], list):
            raise ValueError(f"{label}：墙应为线段数组")
        for wall in scene["墙"]:
            numbers(wall, space * 2, label + "墙")
            if wall[:2] == wall[2:]:
                raise ValueError(f"{label}：墙的两端不能重合")
        cameras = scene["机位"]
        if not isinstance(cameras, dict) or not cameras or not isinstance(scene["人物"], dict):
            raise ValueError(f"{label}：按镜号列机位，按人名列人物")
        timeline = episodes[episode]
        for number, keys in cameras.items():
            if number not in timeline or (episode, number) in used:
                raise ValueError(f"{label}：镜号 {number} 不存在或重复排入")
            used.add((episode, number))
            shot = timeline[number]
            track(keys, shot.start, shot.end, space, f"{label} 镜 {number}", camera=True)
        ordered = [shot for number, shot in timeline.items() if number in cameras]
        if any(before.end != after.start for before, after in zip(ordered, ordered[1:])):
            raise ValueError(f"{label}：同场镜头须连续，跳时或换场请分开写")
        for name, keys in scene["人物"].items():
            if not name.strip():
                raise ValueError(f"{label}：人物名不能为空")
            track(keys, ordered[0].start, ordered[-1].end, space, f"{label} {name}")
        result.setdefault(episode, []).append(scene)
    return result
