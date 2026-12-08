import pandas as pd
import re
import time
from typing import Dict, List

# ====================== 配置区 ======================
INPUT_CSV = "triples_translated.xlsx"    # 你的原始三元组csv
OUTPUT_CSV = "triples_cleaned.xlsx" # 清洗输出
# 实例别名词典：扩充这里，把同义不同写法的实例放进来 {原始写法:标准名称}
INSTANCE_SYNONYM_DICT = {
    "Pb‑S mixed roughing": "铅硫混合粗选",
    "铅硫混合粗选I": "铅硫混合粗选",
    # 在这里继续添加你的实例同义映射
}
# 关系主动被动等价映射，被动句式转主动句式
RELATION_PASSIVE_MAP = {
    "被用于": "用于",
    "被应用于": "应用于",
    "被作为": "作为"
}
# 必填字段
REQUIRED_COLS = ["实体A", "实例A", "关系", "实体B", "实例B"]
# ====================================================


def translate_text_en2zh(text: str) -> str:
    """
    英文转中文翻译函数
    【方案1：本地占位，如果你有大模型API，替换里面实现；
    不建议免费公开翻译API跑大批量文献，容易限流】
    param text:原始文本
    return:翻译后中文
    """
    if not text or pd.isna(text):
        return ""
    text = str(text).strip()
    # 如果不含英文字母直接返回
    if not re.search(r"[a-zA-Z]", text):
        return text

    # --------------------------
    # 这里替换成你的翻译接口调用
    # example：调用deepseek：传入prompt"将下面专业文献术语翻译成中文，只输出译文：{text}"
    # --------------------------
    # 占位，演示，实际使用替换为真实API
    return text


def normalize_string(s: str) -> str:
    """基础文本归一：去除空格、特殊符号"""
    if pd.isna(s):
        return ""
    s = str(s).strip()
    # 去除全角半角多余空格、换行
    s = re.sub(r"\s+", "", s)
    return s


def normalize_relation(rel: str) -> str:
    """关系归一：处理被动转主动"""
    rel = normalize_string(rel)
    for passive, active in RELATION_PASSIVE_MAP.items():
        rel = rel.replace(passive, active)
    return rel


def normalize_instance(instance: str) -> str:
    """实例归一：同义词替换"""
    ins = normalize_string(instance)
    if ins in INSTANCE_SYNONYM_DICT:
        ins = INSTANCE_SYNONYM_DICT[ins]
    return ins


def row_is_valid(row: pd.Series) -> bool:
    """校验必填字段全部非空"""
    for col in REQUIRED_COLS:
        val = normalize_string(row[col])
        if len(val) == 0:
            return False
    return True


def generate_triple_signature(row: pd.Series) -> str:
    """
    生成三元组指纹，用于字面重复去重
    注意：只能去除字面完全一样；语义相似但是文字不一样无法识别
    """
    ea = normalize_string(row["实体A"])
    ia = normalize_instance(row["实例A"])
    r = normalize_relation(row["关系"])
    eb = normalize_string(row["实体B"])
    ib = normalize_instance(row["实例B"])
    sig = f"{ea}||{ia}||{r}||{eb}||{ib}"
    return sig


def main():
    print(f"读取原始三元组 {INPUT_CSV}")
    df = pd.read_csv(INPUT_CSV, encoding="utf‑8")
    # 1. 全部字段英文翻译中文
    all_text_cols = ["实体A", "实例A", "属性A", "关系", "实体B", "实例B", "属性B"]
    for col in all_text_cols:
        df[col] = df[col].apply(lambda x: translate_text_en2zh(x))
    print("完成中英翻译")

    # 2. 必填字段校验，删除空行
    df["valid"] = df.apply(row_is_valid, axis=1)
    df = df[df["valid"]].copy()
    df.drop(columns=["valid"], inplace=True)
    print(f"过滤空行后剩余 {len(df)} 条")

    # 3. 字段归一化
    df["实体A"] = df["实体A"].apply(normalize_string)
    df["实例A"] = df["实例A"].apply(normalize_instance)
    df["关系"] = df["关系"].apply(normalize_relation)
    df["实体B"] = df["实体B"].apply(normalize_string)
    df["实例B"] = df["实例B"].apply(normalize_instance)
    df["属性A"] = df["属性A"].apply(normalize_string)
    df["属性B"] = df["属性B"].apply(normalize_string)

    # 4.字面重复三元组去重，根据指纹
    df["triple_sig"] = df.apply(generate_triple_signature, axis=1)
    df = df.drop_duplicates(subset=["triple_sig"])
    df.drop(columns=["triple_sig"], inplace=True)
    print(f"字面去重完成，剩余 {len(df)} 条三元组")

    df.to_csv(OUTPUT_CSV, index=False, encoding="utf‑8‑sig")
    print(f"清洗完成输出至 {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
