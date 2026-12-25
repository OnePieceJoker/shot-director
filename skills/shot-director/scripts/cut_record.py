"""只读核对粗剪文件、导出时的选片记录与声音切点。无需原片或 FFmpeg。"""

import argparse
import hashlib
import json
import re
from fractions import Fraction
from pathlib import Path

from assets import fingerprint, ordinary_path
from takes import read_plan, seconds


def audio_offsets(cuts, segments):
    offsets = [Fraction(0)] * (len(segments) + 1)
    for number, delta in cuts:
        if not number.isdecimal() or not 1 <= int(number) < len(segments):
            raise ValueError("声音接点从 1 起算，只能指定相邻两段之间的切口")
        index = int(number)
        if offsets[index]:
            raise ValueError(f"声音接点 {index} 重复指定")
        if not re.fullmatch(r"[+-]?[0-9]{1,9}(?:\.[0-9]{1,3})?", delta) or not Fraction(delta):
            raise ValueError("声音偏移请用非零秒数，最多三位小数，如 +0.2 或 -0.15")
        shift = Fraction(delta)
        left, right = segments[index - 1], segments[index]
        if not left.start - left.stop < shift < right.stop - right.start:
            raise ValueError(f"声音接点 {index} 超出相邻画面范围")
        offsets[index] = shift
    for index, segment in enumerate(segments):
        if segment.start + offsets[index] >= segment.stop + offsets[index + 1]:
            raise ValueError(f"第 {index + 1} 段声音切点相交，请保留正时长")
    return offsets


def plan_token(data, mute, offsets):
    if any(offsets):
        data += (":audio-cuts:" + ",".join(map(str, offsets))).encode()
    return hashlib.sha256(data + (b":mute" if mute else b":sound")).hexdigest()[:12]


def record_path(rough):
    return ordinary_path(rough.with_suffix(".版本.json"))


def make_record(digest, data, mute, offsets, sound):
    return {
        "格式": "shot-director/roughcut/1",
        "粗剪SHA256": digest,
        "选片SHA256": hashlib.sha256(data).hexdigest(),
        "静音": mute,
        "导出有音轨": sound,
        "各接点声音偏移毫秒": [int(offset * 1000) for offset in offsets[1:-1]],
        "核对码": plan_token(data, mute, offsets),
    }


def verify(rough, receipt, segments, data):
    digest = fingerprint(ordinary_path(rough))
    path = ordinary_path(receipt) if receipt else record_path(rough)
    if not receipt and not path.exists():
        return digest, None, None
    if not path.is_file():
        raise ValueError(f"未找到普通版本记录文件：{path}")
    record = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(record, dict) or record.get("格式") != "shot-director/roughcut/1":
        raise ValueError("不是有效的粗剪版本记录")
    if record.get("粗剪SHA256") != digest:
        raise ValueError("粗剪内容与版本记录不符，请找回同版 MP4 和记录")
    if record.get("选片SHA256") != hashlib.sha256(data).hexdigest():
        raise ValueError("选片文件与导出时不符，请找回原版选片记录")
    mute = record.get("静音")
    sound = record.get("导出有音轨")
    shifts = record.get("各接点声音偏移毫秒")
    if (type(mute) is not bool or type(sound) is not bool or (mute and sound)
            or not isinstance(shifts, list) or len(shifts) != len(segments) - 1
            or any(type(value) is not int for value in shifts) or (not sound and any(shifts))):
        raise ValueError("版本记录的声音方案无效")
    cuts = [(str(index), seconds(Fraction(value, 1000)))
            for index, value in enumerate(shifts, 1) if value]
    offsets = audio_offsets(cuts, segments)
    if record.get("核对码") != plan_token(data, mute, offsets):
        raise ValueError("版本记录核对码与声音方案不符")
    return digest, record, offsets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rough", type=Path, help="本地粗剪 MP4")
    parser.add_argument("plan", type=Path, help="导出时使用的选片.json 或选段.json")
    parser.add_argument("--receipt", type=Path, help="另行指定版本记录，默认取同目录同名的 .版本.json")
    args = parser.parse_args()
    try:
        segments, data = read_plan(args.plan)
        _digest, record, offsets = verify(args.rough, args.receipt, segments, data)
        if not record:
            print("版本待核：未找到同名版本记录。请指定原记录，不按片长推断或补签。")
            return 1
        print(f"粗剪与选片记录一致 · 核对码 {record['核对码']} · 仅核对导出版本，不代表已采用")
        mode = "指定静音" if record["静音"] else "原片无音轨"
        if record["导出有音轨"]:
            mode = "原声跨切" if any(offsets) else "原声随画面切换"
        duration = Fraction(0)
        for index, segment in enumerate(segments, 1):
            duration += segment.stop - segment.start
            print(f"第 {index} 段：{segment.label()}")
            if index < len(segments):
                switch = f"{seconds(duration + offsets[index])} 秒换声" if record["导出有音轨"] else mode
                print(f"  接点 {index}：{seconds(duration)} 秒切画面 · {switch}")
        print(f"总长 {seconds(duration)} 秒 · {mode}")
    except (OSError, ValueError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
