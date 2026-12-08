# -*- coding: utf-8 -*-
"""逐条缺陷标记 + 保守修复。

用法：
    python kg_audit_repair.py [result1.json] [输出前缀]

输出：
    <前缀>_audit.csv      866 行逐条标记
    <前缀>_repaired.json  候选修复版
    <前缀>_log.csv        修复日志
    <前缀>_summary.json   汇总
"""
import csv
import json
import re
import sys
import copy
import collections

DEFAULT = r"C:\\Users\\<user>\Desktop\图谱问答系统\原始数据\result1.json"

SAFE_REL = {
    "contain": "含有", "包含": "含有", "has": "含有",
    "has_Property": "具有属性", "具有_属性": "具有属性",
    "应用": "应用于", "applies_to": "应用于",
    "belongs to ": "属于", "part_of": "属于",
    "located_in": "位于", "exists_in": "位于",
    "hosted_in": "赋存于",
    "produces": "产出",
    "indicates": "指示",
}
SPLIT_CLASSES = {"断裂", "元素", "矿物", "地层", "褶皱", "矿床"}


def split_name(name, cls):
    if any(ch in name for ch in "()（）"):
        return None
    parts = [p.strip() for p in re.split(r"[\n、,，]", name) if p.strip()]
    if not (2 <= len(parts) <= 15) or any(len(p) < 2 for p in parts):
        return None
    if cls == "断裂" and not all(re.search(r"F\d+|断层|断裂", p) for p in parts):
        return None
    if cls == "地层" and not all(re.search(r"组|系|统|群", p) for p in parts):
        return None
    return parts


def flags(r, name_cnt):
    f = []
    if not any((r["entity_a"], r["instance_a"], r["relation"], r["entity_b"], r["instance_b"])):
        f.append("空记录")
    if not r["relation"].strip():
        f.append("空关系")
    if r["relation"] != r["relation"].strip():
        f.append("关系名带空格")
    if r["instance_a"] == r["instance_b"] and r["entity_a"] == r["entity_b"]:
        f.append("自环")
    if r["instance_a"] in ("{}", "") or r["instance_b"] in ("{}", ""):
        f.append("占位实体")
    if "示例" in r["instance_a"] or "示例" in r["instance_b"]:
        f.append("示例数据")
    if len(r["attributes_a"]) % 2 or len(r["attributes_b"]) % 2:
        f.append("属性键值不配对")
    for side in ("a", "b"):
        a = r[f"attributes_{side}"]
        ks = [a[i] for i in range(0, len(a) - 1, 2)]
        if len(ks) != len(set(ks)):
            f.append("属性键重复")
            break
    if re.search(r"[\n,，、~～]", r["instance_a"] + r["instance_b"]) and len(r["instance_a"] + r["instance_b"]) > 6:
        f.append("复合实体名")
    if name_cnt.get(r["instance_a"], 0) > 1 or name_cnt.get(r["instance_b"], 0) > 1:
        f.append("实例跨类")
    if r["relation"] in SAFE_REL:
        f.append("关系可归一")
    return f


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    path = args[0] if args else DEFAULT
    prefix = args[1] if len(args) > 1 else "result1"

    data = json.loads(open(path, "rb").read().decode("utf-8"))
    name2cls = collections.defaultdict(set)
    for r in data:
        name2cls[r["instance_a"]].add(r["entity_a"])
        name2cls[r["instance_b"]].add(r["entity_b"])
    name_cnt = {k: len(v) for k, v in name2cls.items()}

    audit, fixed, log = [], [], []
    seen = set()
    for idx, r in enumerate(data, start=1):
        key = json.dumps(r, ensure_ascii=False, sort_keys=True)
        dup = key in seen
        seen.add(key)
        f = flags(r, name_cnt)
        audit.append({"行号": idx, "A类别": r["entity_a"], "A实例": r["instance_a"],
                      "关系": r["relation"], "B类别": r["entity_b"], "B实例": r["instance_b"],
                      "缺陷标记": "、".join(f), "重复": "是" if dup else ""})

        if "空记录" in f or "空关系" in f:
            log.append({"行号": idx, "动作": "删除", "原因": "空记录/空关系"})
            continue
        if dup:
            log.append({"行号": idx, "动作": "删除", "原因": "完全重复"})
            continue
        if "自环" in f:
            log.append({"行号": idx, "动作": "删除", "原因": "自环"})
            continue
        if "示例数据" in f:
            log.append({"行号": idx, "动作": "删除", "原因": "示例数据"})
            continue

        r2 = copy.deepcopy(r)
        for k in ("entity_a", "instance_a", "relation", "entity_b", "instance_b"):
            r2[k] = r2[k].strip()
        if r2["relation"] in SAFE_REL:
            log.append({"行号": idx, "动作": "关系归一", "原因": f'{r2["relation"]} → {SAFE_REL[r2["relation"]]}'})
            r2["relation"] = SAFE_REL[r2["relation"]]

        split = None
        for side in ("a", "b"):
            cls, name = r2[f"entity_{side}"], r2[f"instance_{side}"]
            if cls in SPLIT_CLASSES and not r2[f"attributes_{side}"]:
                parts = split_name(name, cls)
                if parts:
                    split = (side, parts)
                    break
        if split:
            side, parts = split
            for p in parts:
                r3 = copy.deepcopy(r2)
                r3[f"instance_{side}"] = p
                fixed.append(r3)
            log.append({"行号": idx, "动作": "拆分", "原因": f"{len(parts)} 条：{' | '.join(parts)}"})
        else:
            fixed.append(r2)

    uniq, seen2 = [], set()
    for r in fixed:
        k = json.dumps(r, ensure_ascii=False, sort_keys=True)
        if k not in seen2:
            seen2.add(k)
            uniq.append(r)

    with open(f"{prefix}_audit.csv", "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(audit[0].keys()))
        wr.writeheader()
        wr.writerows(audit)
    with open(f"{prefix}_repaired.json", "w", encoding="utf-8") as f:
        json.dump(uniq, f, ensure_ascii=False, indent=2)
    with open(f"{prefix}_log.csv", "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=["行号", "动作", "原因"])
        wr.writeheader()
        wr.writerows(log)

    summary = {
        "原始记录": len(data),
        "修复后记录": len(uniq),
        "删除": sum(1 for x in log if x["动作"] == "删除"),
        "拆分": sum(1 for x in log if x["动作"] == "拆分"),
        "关系归一": sum(1 for x in log if x["动作"] == "关系归一"),
    }
    json.dump(summary, open(f"{prefix}_summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
