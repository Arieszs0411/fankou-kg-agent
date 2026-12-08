import pandas as pd
from openai import OpenAI
from tqdm import tqdm
import time

# ====================== 配置区，修改这里 ======================
API_KEY = "sk-YOUR_DEEPSEEK_API_KEY"
API_BASE_URL = "https://api.deepseek.com/v1"
MODEL = "deepseek-v4-pro"

INPUT_FILE = r"D:/桌面/抽取/机器抽取 - 副本.xlsx"
OUTPUT_FILE = r"D:/桌面/抽取/triple_translated.xlsx"

# 需要翻译的全部列
TRANSLATE_COLS = ["实体A", "实例A", "属性A", "关系", "实体B", "实例B", "属性B"]
# ============================================================

client = OpenAI(
    api_key=API_KEY,
    base_url=API_BASE_URL
)


def translate_field(text: str) -> str:
    """
    单字段翻译函数
    输入单元格文本，识别英文，翻译为地质矿业领域标准中文；纯中文原样返回
    """
    if pd.isna(text):
        return ""
    text = str(text).strip()
    if len(text) == 0:
        return text

    prompt = f"""
你是地质选矿领域文献术语翻译专家。
任务：将文本中的英文、英文缩写全部翻译为专业中文术语；如果文本本身就是中文，则原样输出。
规则：
1. 只返回翻译/处理后的结果，禁止解释、禁止额外说明，不要输出任何多余文字
2. 保持原有语义，使用行业通用学术词汇
3. 不要改写原有中文内容

待处理文本：{text}
"""

    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1
    )
    result = resp.choices[0].message.content.strip()
    # time.sleep(0.3)  # 限速，防止接口报错429
    return result


def main():
    print(f"正在读取 {INPUT_FILE}")
    # ✅读取excel文件
    df = pd.read_excel(INPUT_FILE)
    df = df.fillna("")
    print(f"总数据行数：{len(df)}")

    tqdm.pandas(desc="正在翻译字段")

    for col in TRANSLATE_COLS:
        if col not in df.columns:
            print(f"⚠️警告：表格不存在列【{col}】，跳过")
            continue
        print(f"\n处理列：{col}")
        df[col] = df[col].progress_apply(translate_field)

    # ✅输出excel，而不是csv
    df.to_excel(OUTPUT_FILE, index=False)
    print(f"\n✅翻译完成，输出文件：{OUTPUT_FILE}")


if __name__ == "__main__":
    main()
