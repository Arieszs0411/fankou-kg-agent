# ===================== 【脚本最开头，numpy兼容补丁】 =====================
import numpy as np
if not hasattr(np, "long"):
    np.long = np.int64
if not hasattr(np, "ulong"):
    np.ulong = np.uint64
if not hasattr(np, "longlong"):
    np.longlong = np.int64
if not hasattr(np, "ulonglong"):
    np.ulonglong = np.uint64
if not hasattr(np, "uintc"):
    np.uintc = np.uint32
# ========================================================================

"""
分阶段执行：实体关系三元组语义标准化合并
STAGE = 1   下载基座模型（联网）
STAGE = 2   微调模型（离线）
STAGE = 31  业务：字段分别标准化
STAGE = 32  业务：完整三元组整体语义合并【目标功能】
依赖安装：
 pip install pandas openpyxl sentence-transformers scikit-learn numpy torch
"""
import os
import pandas as pd
from pathlib import Path
from sentence_transformers import SentenceTransformer, InputExample
from sentence_transformers.sentence_transformer import losses
from torch.utils.data import DataLoader
from sklearn.metrics.pairwise import cosine_similarity
from openpyxl import load_workbook
from openpyxl.styles import Font, Border, Side

# --------------------------全局路径配置--------------------------
BASE_MODEL_FOLDER = r"D:\sentence-transformers\base"    # 原始基座模型
FT_MODEL_FOLDER   = r"D:\sentence-transformers\tuned"   # 微调输出模型

# ============ 修改 STAGE 数字切换执行阶段 ============
STAGE = 32
# ====================================================


def is_model_dir_ready(model_dir: str) -> bool:
    """校验sentence‑transformers模型目录完整性，判断modules.json是否存在"""
    p = Path(model_dir)
    if not (p.exists() and p.is_dir()):
        return False
    return (p / "modules.json").exists()


def stage1_download_base():
    """阶段1：仅下载基座模型，下载完成程序退出"""
    print("=====【阶段1：下载基座模型】=====")
    if is_model_dir_ready(BASE_MODEL_FOLDER):
        print(f"基座模型已存在 {BASE_MODEL_FOLDER}，无需重复下载。")
        print("\n>>>阶段1完成！请将 STAGE 修改为 2，执行微调。")
        return True

    print("开始联网下载 paraphrase‑multilingual‑MiniLM‑L12‑v2 ...")
    os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
    model = SentenceTransformer("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
    model.save(BASE_MODEL_FOLDER)
    del model

    # 离线校验
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    os.environ['HF_HUB_OFFLINE'] = '1'
    test_model = SentenceTransformer(BASE_MODEL_FOLDER, local_files_only=True)
    emb = test_model.encode("测试文本 test")
    print(f"✅基座模型下载&校验完成，向量维度:{emb.shape}")
    print("\n>>>阶段1完成！请将 STAGE 修改为 2，执行微调。")
    return True


def stage2_finetune():
    """阶段2：离线微调，依赖已经下载好的BASE_MODEL_FOLDER"""
    print("=====【阶段2：模型微调】=====")
    if not is_model_dir_ready(BASE_MODEL_FOLDER):
        raise FileNotFoundError(f"基座模型缺失，请先运行 STAGE=1 下载模型：{BASE_MODEL_FOLDER}")

    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ.pop("HF_ENDPOINT", None)

    model = SentenceTransformer(BASE_MODEL_FOLDER, local_files_only=True)
    print(f"✅加载基座模型：{BASE_MODEL_FOLDER}")

    raw_triplets = [
        ("hosted_in", "赋存于", 0.75),
        ("采用", "uses", 0.85),
        ("应用", "uses", 0.90),
        ("belongs to", "属于", 0.95),
        ("has_effect", "影响", 0.95),
        ("indicates", "表明", 0.95),
        ("located_in", "位于", 0.95),
        ("has", "contain", 0.95),
        ("used_in", "应用于", 0.95),
    ]
    train_examples = [InputExample(texts=[s1, s2], label=score) for s1, s2, score in raw_triplets]
    train_dataloader = DataLoader(train_examples, batch_size=4, shuffle=True)
    train_loss = losses.CosineSimilarityLoss(model)

    total_train_steps = len(train_dataloader) * 3
    warmup = int(total_train_steps * 0.1)
    print(f"总训练步数:{total_train_steps}, warmup_steps:{warmup}")

    print("🚀开始微调训练...")
    model.fit(
        train_objectives=[(train_dataloader, train_loss)],
        epochs=3,
        warmup_steps=warmup,
        optimizer_params={'lr': 2e-5},
        output_path=FT_MODEL_FOLDER,
        show_progress_bar=True
    )
    model.save(FT_MODEL_FOLDER)

    # 简单测试微调模型
    emb = model.encode(["hosted_in", "赋存于"])
    print(f"✅微调完成，测试向量维度:{emb.shape}")
    print(f"✅微调模型保存路径：{FT_MODEL_FOLDER}")
    print("\n>>>阶段2完成！如需字段标准化设置STAGE=31；如需三元组合并设置STAGE=32。")
    return True


def batch_match_texts(source_text_list, standard_texts, standard_embeddings, model, threshold, conflict_delta=0.05):
    matched_list = []
    sim_list = []
    conflict_flag_list = []
    valid_idx = []
    valid_texts = []
    for idx, txt in enumerate(source_text_list):
        if pd.isna(txt) or str(txt).strip() == "":
            matched_list.append(txt)
            sim_list.append(0.0)
            conflict_flag_list.append("")
        else:
            valid_idx.append(idx)
            valid_texts.append(str(txt))

    if len(valid_texts) > 0:
        source_embeds = model.encode(valid_texts, convert_to_tensor=False, show_progress_bar=False)
        sim_matrix = cosine_similarity(source_embeds, standard_embeddings)
        for row_i, origin_idx in enumerate(valid_idx):
            sims = sim_matrix[row_i]
            sorted_indices = np.argsort(-sims)
            top1_idx = sorted_indices[0]
            top1_sim = sims[top1_idx]
            top2_sim = sims[sorted_indices[1]] if len(sims)>=2 else 0.0
            conflict_flag = ""
            if (top1_sim - top2_sim) < conflict_delta:
                conflict_flag = "⚠候选接近，建议复核"
            match_text = standard_texts[top1_idx] if top1_sim >= threshold else valid_texts[row_i]
            while len(matched_list) <= origin_idx:
                matched_list.append(None)
                sim_list.append(None)
                conflict_flag_list.append(None)
            matched_list[origin_idx] = match_text
            sim_list[origin_idx] = float(top1_sim)
            conflict_flag_list[origin_idx] = conflict_flag
    return matched_list, sim_list, conflict_flag_list


def set_excel_format(file_path):
    wb = load_workbook(file_path)
    ws = wb.active
    bold_font = Font(bold=True)
    yahei_font = Font(name="微软雅黑", size=11)
    thin_border = Border(left=Side('thin'),right=Side('thin'),top=Side('thin'),bottom=Side('thin'))
    for cell in ws[1]:
        cell.font = bold_font
    for row in ws.iter_rows():
        for cell in row:
            cell.border = thin_border
            cell.font = yahei_font
    for r in range(1, ws.max_row+1):
        ws.row_dimensions[r].height = 22
    for col in ws.columns:
        max_len = max((len(str(cell.value)) if cell.value is not None else 0 for cell in col))
        ws.column_dimensions[col[0].column_letter].width = min(max_len+4,50)
    wb.save(file_path)
    print(f"✅Excel格式美化完成：{file_path}")


def run_field_standardize(model):
    """【阶段31】模式A：字段分别标准化"""
    source_file = r"<WORKSPACE>\抽取\机器抽取.xlsx"
    output_similarity = r"<WORKSPACE>\抽取\字段分别标准化_校验.xlsx"
    output_replaced = r"<WORKSPACE>\抽取\字段分别标准化_已替换.xlsx"
    CONFIGS = [
        {"source_column":"关系","standard_file":r"<WORKSPACE>\抽取\实体关系标准名称表.xlsx","standard_column":"标准文本","threshold":0.85},
        {"source_column":"实例A","standard_file":r"<WORKSPACE>\抽取\实例标准名称.xlsx","standard_column":"实例标准名称","threshold":0.80},
        {"source_column":"实例B","standard_file":r"<WORKSPACE>\抽取\实例标准名称.xlsx","standard_column":"实例标准名称","threshold":0.80},
    ]
    print(f"\n📖读取源文件 {source_file}")
    df_source = pd.read_excel(source_file, engine="openpyxl")
    df_check, df_replaced = df_source.copy(), df_source.copy()
    for cfg in CONFIGS:
        src_col,std_file,std_col,thr = cfg["source_column"],cfg["standard_file"],cfg["standard_column"],cfg["threshold"]
        print("\n"+"="*60)
        print(f"🔍处理字段:{src_col},阈值={thr}")
        if src_col not in df_check.columns: raise ValueError(f"源文件缺失列 {src_col}")
        df_std = pd.read_excel(std_file, engine="openpyxl")
        if std_col not in df_std.columns: raise ValueError(f"标准表缺失列 {std_col}")
        std_texts = df_std[std_col].astype(str).tolist()
        std_emb = model.encode(std_texts, convert_to_tensor=False, show_progress_bar=True)
        src_list = df_check[src_col].tolist()
        matched, sims, flags = batch_match_texts(src_list, std_texts, std_emb, model, thr)
        df_check[f"{src_col}_匹配后文本"] = matched
        df_check[f"{src_col}_最佳相似度"] = np.round(np.array(sims),4)
        df_check[f"{src_col}_复核标记"] = flags
        new_col = []
        for orig,mt,sim in zip(src_list,matched,sims):
            if pd.isna(orig) or str(orig).strip()=="": new_col.append(orig)
            elif sim>=thr: new_col.append(mt)
            else: new_col.append(orig)
        df_replaced[src_col] = new_col
    df_check.to_excel(output_similarity, index=False, engine="openpyxl")
    df_replaced.to_excel(output_replaced, index=False, engine="openpyxl")
    set_excel_format(output_similarity)
    set_excel_format(output_replaced)
    print("\n🎉【阶段31】字段分别标准化全部完成！")


def run_triplet_merge(model):
    """【阶段32】模式B：完整三元组整体语义合并（目标功能）"""
    source_file = r"<WORKSPACE>\抽取\机器抽取.xlsx"
    standard_triplet_file = r"<WORKSPACE>\抽取\标准三元组表.xlsx"
    output_merge_check = r"<WORKSPACE>\抽取\三元组合并_校验结果.xlsx"
    output_merge_result = r"<WORKSPACE>\抽取\三元组合并_最终输出.xlsx"
    triplet_threshold = 0.82
    col_subj,col_pred,col_obj = "实例A","关系","实例B"

    print(f"\n📖读取待处理三元组 {source_file}")
    df_raw = pd.read_excel(source_file, engine="openpyxl")
    def concat_triplet(s,p,o):
        s = "" if pd.isna(s) else str(s).strip()
        p = "" if pd.isna(p) else str(p).strip()
        o = "" if pd.isna(o) else str(o).strip()
        return f"{s} || {p} || {o}"
    df_raw["原始拼接三元组"] = df_raw.apply(lambda row: concat_triplet(row[col_subj],row[col_pred],row[col_obj]),axis=1)

    print(f"\n📖读取标准三元组 {standard_triplet_file}")
    df_std_trip = pd.read_excel(standard_triplet_file, engine="openpyxl")
    req_cols = ["标准实例A","标准关系","标准实例B","标准拼接三元组"]
    for c in req_cols:
        if c not in df_std_trip.columns: raise ValueError(f"标准三元组表缺失列：{c}")

    std_concat = df_std_trip["标准拼接三元组"].astype(str).tolist()
    std_emb = model.encode(std_concat, convert_to_tensor=False, show_progress_bar=True)
    source_concat = df_raw["原始拼接三元组"].tolist()
    matched_concat, sims, flags = batch_match_texts(source_concat, std_concat, std_emb, model, triplet_threshold)

    df_raw["匹配后拼接三元组"] = matched_concat
    df_raw["三元组相似度"] = np.round(np.array(sims),4)
    df_raw["三元组复核标记"] = flags

    std_map = dict(zip(df_std_trip["标准拼接三元组"], zip(df_std_trip["标准实例A"],df_std_trip["标准关系"],df_std_trip["标准实例B"])))
    sa_list,sp_list,so_list = [],[],[]
    for raw_c,match_c,sim in zip(source_concat,matched_concat,sims):
        if sim >= triplet_threshold and match_c in std_map:
            sa,sp,so = std_map[match_c]
            sa_list.append(sa); sp_list.append(sp); so_list.append(so)
        else:
            parts = raw_c.split("||")
            sa_list.append(parts[0].strip() if len(parts)>0 else "")
            sp_list.append(parts[1].strip() if len(parts)>1 else "")
            so_list.append(parts[2].strip() if len(parts)>2 else "")
    df_raw["合并后_实例A"] = sa_list
    df_raw["合并后_关系"] = sp_list
    df_raw["合并后_实例B"] = so_list

    valid_cnt = sum(1 for x in source_concat if str(x).strip()!="")
    merged_cnt = sum(1 for mc,sc,sim in zip(matched_concat,source_concat,sims) if sim>=triplet_threshold and mc!=sc)
    print(f"\n三元组有效:{valid_cnt}，成功合并:{merged_cnt}")

    df_raw.to_excel(output_merge_check, index=False, engine="openpyxl")
    df_out = df_raw[[col_subj,col_pred,col_obj,"合并后_实例A","合并后_关系","合并后_实例B","三元组相似度","三元组复核标记"]].copy()
    df_out.to_excel(output_merge_result, index=False, engine="openpyxl")
    set_excel_format(output_merge_check)
    set_excel_format(output_merge_result)
    print("\n✅【阶段32】完整三元组合并完成！")
    print(f"👉校验文件：{output_merge_check}")
    print(f"👉最终输出：{output_merge_result}")


def load_tuned_model():
    """加载已经微调完成的模型，给31/32调用"""
    if not is_model_dir_ready(FT_MODEL_FOLDER):
        raise FileNotFoundError(f"微调模型不存在，请先运行 STAGE=2 完成微调：{FT_MODEL_FOLDER}")
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    os.environ['HF_HUB_OFFLINE'] = '1'
    model = SentenceTransformer(FT_MODEL_FOLDER, local_files_only=True)
    print(f"✅加载微调完成模型：{FT_MODEL_FOLDER}")
    return model


if __name__ == "__main__":
    if STAGE == 1:
        stage1_download_base()
    elif STAGE == 2:
        stage2_finetune()
    elif STAGE == 31:
        print("=====【阶段31：字段分别标准化】=====")
        model = load_tuned_model()
        run_field_standardize(model)
    elif STAGE == 32:
        print("=====【阶段32：完整三元组整体语义合并】=====")
        model = load_tuned_model()
        run_triplet_merge(model)
    else:
        raise ValueError("STAGE只能填写：1 / 2 / 31 / 32")
