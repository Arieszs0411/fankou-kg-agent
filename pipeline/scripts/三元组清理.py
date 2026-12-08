import json
from collections import Counter

with open(r"../../data/graph/result1.json", "r", encoding="utf-8") as f:
    data = json.load(f)

triples = [(item["instance_a"], item["relation"], item["instance_b"]) for item in data]
counter = Counter(triples)

print("===== 重复三元组列表 =====")
for triple, count in counter.items():
    if count > 1:
        print(f"重复 {count} 次: {triple}")