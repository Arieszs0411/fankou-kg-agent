import pandas as pd
import json
import re
import os


def parse_quoted_words(cell_value):
    """
    从单元格中提取所有双引号内的内容。
    支持格式如：
    "苹果" "香蕉"
    "苹果","香蕉"
    "苹果" , "香蕉"
    """
    if pd.isna(cell_value) or cell_value == "":
        return []

    # 匹配英文双引号之间的内容（非贪婪）
    matches = re.findall(r'"([^"]*)"', str(cell_value))
    return matches


def excel_to_json(excel_file, sheet_name=0, output_json_file="output.json"):
    # 读取 Excel，不使用第一行作为表头
    df = pd.read_excel(
        excel_file,
        sheet_name=sheet_name,
        header=None
    )

    # Excel 一共有 7 列
    df.columns = [
        "entity_a",
        "instance_a",
        "attr_a",
        "relation",
        "entity_b",
        "instance_b",
        "attr_b"
    ]

    records = []

    for _, row in df.iterrows():

        record = {
            # 实体 A
            "entity_a": str(row["entity_a"])
            if pd.notna(row["entity_a"]) else "",

            # 实例 A
            "instance_a": str(row["instance_a"])
            if pd.notna(row["instance_a"]) else "",

            # 属性 A
            "attributes_a": parse_quoted_words(row["attr_a"]),

            # 关系
            "relation": str(row["relation"])
            if pd.notna(row["relation"]) else "",

            # 实体 B
            "entity_b": str(row["entity_b"])
            if pd.notna(row["entity_b"]) else "",

            # 实例 B
            "instance_b": str(row["instance_b"])
            if pd.notna(row["instance_b"]) else "",

            # 属性 B
            "attributes_b": parse_quoted_words(row["attr_b"])
        }

        records.append(record)

    # 写入 JSON 文件
    with open(output_json_file, "w", encoding="utf-8") as f:
        json.dump(
            records,
            f,
            ensure_ascii=False,
            indent=2
        )

    # 获取输出文件绝对路径
    output_path = os.path.abspath(output_json_file)

    print(f"成功转换 {len(records)} 行数据")
    print(f"JSON 文件已保存至：{output_path}")


# 使用示例
if __name__ == "__main__":

    excel_file = r"../../data/machine-extraction/triples_final_normalized.xlsx"

    output_file = "result_final.json"

    excel_to_json(
        excel_file,
        output_json_file=output_file
    )