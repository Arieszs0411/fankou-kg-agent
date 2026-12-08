import os
import pandas as pd
from openai import OpenAI
from tqdm import tqdm
import time


# =====================================================
# 配置
# =====================================================

API_KEY = "sk-YOUR_DEEPSEEK_API_KEY"

API_BASE_URL = (
    "https://api.deepseek.com/v1"
)

MODEL = "deepseek-v4-pro"


INPUT_DIR = (
    r"D:/桌面/抽取/normalized_parts"
)


OUTPUT_FILE = (
    r"D:/桌面/抽取/"
    "triples_final_normalized.xlsx"
)


ENTITY_MAPPING_FILE = (
    r"D:/桌面/抽取/"
    "entity_mapping.xlsx"
)


# 一次处理多少实体
ENTITY_BATCH_SIZE = 100


client = OpenAI(
    api_key=API_KEY,
    base_url=API_BASE_URL
)


# =====================================================
# 读取所有分段
# =====================================================

def load_all_parts():

    files = []

    for f in os.listdir(INPUT_DIR):

        if (
            f.startswith(
                "triples_normalized_part_"
            )
            and f.endswith(".xlsx")
        ):

            files.append(
                os.path.join(
                    INPUT_DIR,
                    f
                )
            )


    files.sort()


    if not files:

        raise RuntimeError(
            "没有找到第一阶段结果文件"
        )


    dfs = []


    for file in files:

        print(
            "读取:",
            file
        )

        dfs.append(
            pd.read_excel(file)
        )


    df = pd.concat(
        dfs,
        ignore_index=True
    )


    print(
        "\n合并后:",
        len(df),
        "条"
    )


    return df



# =====================================================
# 提取实体
# =====================================================

def extract_entities(df):

    entities = set()


    for col in [
        "实体A",
        "实例A",
        "实体B",
        "实例B"
    ]:

        values = (
            df[col]
            .astype(str)
            .tolist()
        )

        for v in values:

            v = v.strip()

            if v:

                entities.add(v)


    print(
        "唯一实体数量:",
        len(entities)
    )


    return sorted(
        list(entities)
    )



# =====================================================
# 调用模型建立实体映射
# =====================================================

def normalize_entity_batch(
    entity_list
):


    text = ""

    for i,e in enumerate(entity_list):

        text += (
            f"{i}:{e}\n"
        )


    prompt = f"""

你是地质学、矿物学、
选矿知识图谱专家。

请对下面实体名称进行归一化。

目标：

1. 找出同一个真实对象的不同名称。

例如：

Pyrite
FeS2
二硫化铁

应该统一为：

黄铁矿


2. 中文名称优先作为标准名称。

3. 化学式、英文名、缩写、
别名全部映射到标准名称。

4. 不同矿物、不同岩石不能合并。

5. 不确定是否相同，保持原名称。

输出格式：

编号:原名称||标准名称


只输出结果。


实体列表：

{text}

"""


    response = client.chat.completions.create(

        model=MODEL,

        messages=[
            {
                "role":"user",
                "content":prompt
            }
        ],

        temperature=0.05
    )


    content = (
        response
        .choices[0]
        .message
        .content
    )


    mapping = {}


    for line in content.splitlines():

        if ":" not in line:

            continue


        try:

            idx,data = (
                line.split(
                    ":",
                    1
                )
            )


            idx = int(
                idx.strip()
            )


            parts = (
                data
                .split("||")
            )


            if len(parts)==2:

                old,new = [
                    x.strip()
                    for x in parts
                ]

                mapping[old]=new


        except:

            continue



    return mapping



# =====================================================
# 构建完整实体映射
# =====================================================

def build_entity_mapping(
    entities
):


    final_mapping = {}


    total = len(entities)


    for start in tqdm(
        range(
            0,
            total,
            ENTITY_BATCH_SIZE
        ),
        desc="实体归一化"
    ):


        batch = entities[
            start:
            start+ENTITY_BATCH_SIZE
        ]


        result = (
            normalize_entity_batch(
                batch
            )
        )


        final_mapping.update(
            result
        )


        time.sleep(
            0.3
        )



    return final_mapping



# =====================================================
# 应用实体映射
# =====================================================

def apply_mapping(
    df,
    mapping
):


    cols = [
        "实体A",
        "实例A",
        "实体B",
        "实例B"
    ]


    for col in cols:


        df[col] = (
            df[col]
            .astype(str)
            .apply(
                lambda x:
                mapping.get(
                    x,
                    x
                )
            )
        )


    return df



# =====================================================
# 最终去重
# =====================================================

def final_deduplicate(df):


    df["fingerprint"] = (

        df["实体A"]
        +"||"+
        df["实例A"]
        +"||"+
        df["关系"]
        +"||"+
        df["实体B"]
        +"||"+
        df["实例B"]

    )


    before = len(df)


    df = (
        df
        .drop_duplicates(
            "fingerprint"
        )
    )


    after = len(df)


    print(
        f"最终去重:"
        f"{before}->{after}"
    )


    df.drop(
        columns=[
            "fingerprint"
        ],
        inplace=True
    )


    return df



# =====================================================
# 主程序
# =====================================================

def main():


    # 1.读取第一阶段结果

    df = load_all_parts()



    # 2.提取实体

    entities = extract_entities(
        df
    )



    # 3.实体归一

    mapping = (
        build_entity_mapping(
            entities
        )
    )



    # 保存实体字典

    mapping_df = pd.DataFrame(
        {
            "原名称":
            list(mapping.keys()),

            "标准名称":
            list(mapping.values())
        }
    )


    mapping_df.to_excel(
        ENTITY_MAPPING_FILE,
        index=False
    )


    print(
        "实体映射已保存:",
        ENTITY_MAPPING_FILE
    )



    # 4.替换实体

    df = apply_mapping(
        df,
        mapping
    )



    # 5.最终去重

    df = final_deduplicate(
        df
    )



    # 6.输出

    df.to_excel(
        OUTPUT_FILE,
        index=False
    )


    print(
        "\n完成:"
    )

    print(
        OUTPUT_FILE
    )



if __name__=="__main__":

    main()