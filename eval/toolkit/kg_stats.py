# -*- coding: utf-8 -*-
"""图谱规模与结构统计。

用法：
    python kg_stats.py [result1.json] [-o kg_stats.txt]
"""
import json
import re
import sys
import collections

DEFAULT = r"C:\\Users\\<user>\Desktop\图谱问答系统\原始数据\result1.json"


def load(path):
    raw = open(path, "rb").read()
    try:
        return json.loads(raw.decode("utf-8"))
    except UnicodeDecodeError:
        return json.loads(raw.decode("gbk"))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    path = args[0] if args else DEFAULT
    data = load(path)

    out = []
    w = out.append

    inst_a = {r["instance_a"] for r in data}
    inst_b = {r["instance_b"] for r in data}
    classes = {r["entity_a"] for r in data} | {r["entity_b"] for r in data}
    rel = collections.Counter(r["relation"] for r in data)

    pairs = {(r["entity_a"], r["instance_a"]) for r in data} | {(r["entity_b"], r["instance_b"]) for r in data}
    edges = {(r["instance_a"], r["relation"], r["instance_b"]) for r in data}

    w("=== 规模 ===")
    w(f"三元组记录      {len(data)}")
    w(f"去重实体实例    {len(inst_a | inst_b)}")
    w(f"实体类别        {len(classes)}")
    w(f"(类别,实例) 对  {len(pairs)}")
    w(f"去重边          {len(edges)}")
    w(f"关系类型        {len(rel)}")
    w("")

    w("=== 关系分布（Top 20）===")
    for k, v in rel.most_common(20):
        w(f"{v:>5}  {k!r}")
    w("")

    w("=== 类别分布（Top 15）===")
    cls_cnt = collections.Counter(r["entity_a"] for r in data)
    for k, v in cls_cnt.most_common(15):
        w(f"{v:>5}  {k}")
    w("")

    w("=== 结构缺陷 ===")
    empty = sum(1 for r in data if not any(r.values()))
    nor = sum(1 for r in data if not r["relation"].strip())
    dup = len(data) - len({json.dumps(r, ensure_ascii=False, sort_keys=True) for r in data})
    selfloop = sum(1 for r in data if r["instance_a"] == r["instance_b"] and r["entity_a"] == r["entity_b"])
    odd = sum(1 for r in data if len(r["attributes_a"]) % 2 or len(r["attributes_b"]) % 2)
    comp = sum(1 for r in data if re.search(r"[\n,，、~～]", r["instance_a"] + r["instance_b"]) and len(r["instance_a"] + r["instance_b"]) > 6)
    empty_attr_b = sum(1 for r in data if not r["attributes_b"])
    w(f"空记录            {empty}")
    w(f"空关系            {nor}")
    w(f"完全重复          {dup}")
    w(f"自环              {selfloop}")
    w(f"属性键值不配对    {odd}")
    w(f"复合实体名        {comp}")
    w(f"attributes_b 为空 {empty_attr_b}")
    w("")

    name2cls = collections.defaultdict(set)
    for r in data:
        name2cls[r["instance_a"]].add(r["entity_a"])
        name2cls[r["instance_b"]].add(r["entity_b"])
    multi = {k: v for k, v in name2cls.items() if len(v) > 1}
    w(f"跨类实例          {len(multi)}")
    for k, v in sorted(multi.items(), key=lambda x: -len(x[1]))[:5]:
        w(f"   {k} -> {len(v)} 类")
    hub = collections.Counter(r["instance_a"] for r in data).most_common(3)
    w("")
    w("=== 中心节点 ===")
    for k, v in hub:
        w(f"{k}: {v} 条（{v/len(data)*100:.1f}%）")

    text = "\n".join(out)
    print(text)
    with open("kg_stats.txt", "w", encoding="utf-8") as f:
        f.write(text)
    print("\n[已写入 kg_stats.txt]")


if __name__ == "__main__":
    main()
