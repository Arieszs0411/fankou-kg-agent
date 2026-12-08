import pandas as pd
from openai import OpenAI
from tqdm import tqdm
import time

# ======================配置区======================
API_KEY = "sk-YOUR_DEEPSEEK_API_KEY"
API_BASE_URL = "https://api.deepseek.com/v1"
MODEL = "deepseek-v4-pro"

INPUT_FILE = r"D:/桌面/抽取/清洗样本.xlsx"
# OUTPUT_FILE = r"D:/桌面/抽取/triple_normalized_batch.xlsx"
OUTPUT_FILE = r"D:/桌面/抽取/清洗.xlsx"

REQUIRED_COLS = ["实体A", "实例A", "关系", "实体B", "实例B"]
BATCH_SIZE = 10   # 每一批处理多少条，不要超过30，防止上下文溢出
# =================================================

client = OpenAI(
    api_key=API_KEY,
    base_url=API_BASE_URL
)


def batch_normalize_triple(batch_list: list[dict]) -> list[dict]:
    """
    批量处理一批三元组，一次api调用处理BATCH_SIZE条
    输入：[{id,ea,ia,rel,eb,ib},...]
    输出：同样顺序标准化后的列表
    """
    input_text = ""
    for idx, item in enumerate(batch_list):
        input_text += f"""{idx}:实体A:{item['ea']}||实例A:{item['ia']}||关系:{item['rel']}||实体B:{item['eb']}||实例B:{item['ib']}\n"""

    prompt = f"""
你是地质选矿知识图谱专家，批量标准化下面一批三元组。
规则：
1.被动关系全部转为正向主动；
2.同一实例不同简称、别名统一为行业通用标准名称；
3.不能篡改原始事实，只做归一精简；
4.输出格式严格：行号:实体A||实例A||关系||实体B||实例B，一行一条，只输出结果，不要任何解释。

待处理：
{input_text}
"""
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.05
    )
    out_lines = resp.choices[0].message.content.strip().splitlines()

    result_map = {}
    for line in out_lines:
        line = line.strip()
        if not line:
            continue
        #解析行号:xxx||xxx
        if ":" in line:
            num_part, content = line.split(":",1)
            try:
                num = int(num_part.strip())
                parts = content.split("||")
                if len(parts)==5:
                    ea,ia,rel,eb,ib = [x.strip() for x in parts]
                    result_map[num] = {"ea":ea,"ia":ia,"rel":rel,"eb":eb,"ib":ib}
            except Exception:
                pass

    #回填，大模型输出失败的，返回原始值
    final_out = []
    for idx,item in enumerate(batch_list):
        if idx in result_map:
            final_out.append(result_map[idx])
        else:
            final_out.append({"ea":item["ea"],"ia":item["ia"],"rel":item["rel"],"eb":item["eb"],"ib":item["ib"]})
    return final_out


def is_row_invalid(row: pd.Series) -> bool:
    for col in REQUIRED_COLS:
        val = str(row[col]).strip()
        if len(val) ==0:
            return True
    return False


def main():
    print(f"读取翻译后文件：{INPUT_FILE}")
    df = pd.read_excel(INPUT_FILE)
    df = df.fillna("")
    print(f"原始总行数：{len(df)}")

    #1.过滤空行
    df["invalid"] = df.apply(is_row_invalid,axis=1)
    df = df[~df["invalid"]].copy()
    df.drop(columns=["invalid"],inplace=True)
    print(f"过滤空行后剩余 {len(df)} 条三元组")

    #构造待处理列表
    raw_list = []
    for _,row in df.iterrows():
        raw_list.append({
            "ea":row["实体A"],
            "ia":row["实例A"],
            "rel":row["关系"],
            "eb":row["实体B"],
            "ib":row["实例B"]
        })

    all_result = []
    total = len(raw_list)
    pbar = tqdm(total=total,desc="批量归一处理")

    #分批循环
    for start in range(0,total,BATCH_SIZE):
        end = start + BATCH_SIZE
        batch = raw_list[start:end]
        batch_res = batch_normalize_triple(batch)
        all_result.extend(batch_res)
        pbar.update(len(batch))
        time.sleep(0.2) #批量请求间隔，比单条sleep小很多

    pbar.close()

    #写回DataFrame
    df["实体A"] = [x["ea"] for x in all_result]
    df["实例A"] = [x["ia"] for x in all_result]
    df["关系"] = [x["rel"] for x in all_result]
    df["实体B"] = [x["eb"] for x in all_result]
    df["实例B"] = [x["ib"] for x in all_result]

    #指纹去重
    df["fingerprint"] = df["实体A"]+"||"+df["实例A"]+"||"+df["关系"]+"||"+df["实体B"]+"||"+df["实例B"]
    df = df.drop_duplicates(subset=["fingerprint"])
    df.drop(columns=["fingerprint"],inplace=True)

    print(f"\n归一+去重完成，剩余 {len(df)} 条三元组")
    df.to_excel(OUTPUT_FILE,index=False)
    print(f"✅输出完成：{OUTPUT_FILE}")


if __name__ == "__main__":
    main()
