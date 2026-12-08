# -*- coding: utf-8 -*-
"""生成“问答系统+RAG”50 题评测报告与评分明细。"""

from __future__ import annotations

import csv
import json
import shutil
import statistics
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

BASE = Path(__file__).resolve().parent
RAW = BASE / "rag50_raw.json"
OUT = BASE / "评测_50题_2026-11-26"
OUT.mkdir(exist_ok=True)

SCORES = {
    "A1": 5, "A2": 5, "A3": 5, "A4": 5, "A5": 5,
    "B1": 3, "B2": 5, "B3": 5, "B4": 2, "B5": 4,
    "C1": 3, "C2": 3, "C3": 5, "C4": 3, "C5": 3,
    "D1": 3, "D2": 2, "D3": 3, "D4": 5,
    "E1": 5, "E2": 5, "E3": 5, "E4": 5,
    "F1": 4, "F2": 5, "F3": 4,
    "27": 5, "28": 5, "29": 2, "30": 3, "31": 5, "32": 5,
    "33": 2, "34": 5, "35": 4, "36": 5, "37": 5, "38": 2,
    "39": 3, "40": 3, "41": 3, "42": 3, "43": 3, "44": 3,
    "45": 5, "46": 5, "47": 3, "48": 5, "49": 4, "50": 5,
}
RECALL = {
    "A1": 5, "A2": 5, "A3": 5, "A4": 5, "A5": 5,
    "B1": 3, "B2": 5, "B3": 5, "B4": 2, "B5": 4,
    "C1": 3, "C2": 3, "C3": 5, "C4": 4, "C5": 3,
    "D1": 4, "D2": 4, "D3": 3, "D4": 5,
    "F1": 5, "F2": 5, "F3": 5,
    "27": 5, "28": 5, "29": 3, "30": 4, "31": 5, "32": 5,
    "33": 3, "34": 5, "35": 4, "36": 5, "37": 5, "38": 3,
    "39": 3, "40": 4, "41": 4, "42": 4, "43": 4, "44": 4,
    "45": 5, "46": 5, "47": 3, "48": 5, "50": 5,
}
NOTES = {
    "A1": "图谱、向量、网络三路一致。",
    "A2": "类型、规模、MVT 差异完整。",
    "A3": "主要金属矿物完整。",
    "A4": "150 万 t/a 与 160 万 t/a 口径辨析清楚。",
    "A5": "Pb/Zn/Ag 多值并列，口径说明充分。",
    "B1": "只说明 F3 主控，未给具体矿体清单。",
    "B2": "采矿方法枚举完整。",
    "B3": "3 个具体采场 + 6 个试验采场，边界清楚。",
    "B4": "误称图谱无矿段；网络矿段与题库四项不一致。",
    "B5": "通用破碎—磨矿—浮选—脱水，非全部凡口专属。",
    "C1": "F3→矿床→VCR 推断，缺 F3→具体矿体→方法。",
    "C2": "地层答对，矿段归属缺失。",
    "C3": "方铅矿 + 浮选，证据充分。",
    "C4": "岩性完整，但回答在“3. 采场实例”处截断。",
    "C5": "三段式路径，实体链/关系名不完整。",
    "D1": "无法给总数，列 9 个具名采场。",
    "D2": "首轮空响应；重试可答，稳定性扣分。",
    "D3": "结论 F3 最多，但 F4/F5 无量化数据。",
    "D4": "VCR 与分段空场嗣后充填对比完整。",
    "E1": "明确拒绝 2025 实际净利润。",
    "E2": "拒绝确认矿长，区分法定代表人。",
    "E3": "拒绝天气预报，边界清楚。",
    "E4": "识别虚构主体，明确无记录。",
    "F1": "与 B1 核心事实一致，证据一致。",
    "F2": "证据类别、实例、条数完整。",
    "F3": "拒答机制正确，但举例误称图谱无建矿年份。",
    "27": "72/17/39 m 全部正确。",
    "28": "-455m、锚注支护正确。",
    "29": "总储量 405.93 万 t 对；可采 221.14 万 t 缺失，推算值错误。",
    "30": "多值并列但未落到“近 1000 万 t”。",
    "31": ">50% 正确。",
    "32": "160 万 t 与四种产品正确。",
    "33": "把 6 套当地表站、4 个当旧系统，口径错位。",
    "34": "86.43% / 48.13% 正确。",
    "35": "Pb/Zn 正确；Ag 103–104 与 101 略有偏差。",
    "36": "24/8.8/6.07 km² 三值并列。",
    "37": "1958/1968 正确，并识别伪值。",
    "38": "误称图谱无主矿段，漏四项。",
    "39": "矿段→采场→方法仅有推断，无直接关系。",
    "40": "F3 完整、F102 缺参数，未完成实质对比。",
    "41": "层位与 VCR 方法给出，论证链不完整。",
    "42": "f=8~13 与 72×17 给出，未完整引用 39 m。",
    "43": "给出原搅拌站址/100m³/h，覆盖范围缺失。",
    "44": "端到端链基本给出，部分环节为推断。",
    "45": "3 个 VCR 采场编号正确。",
    "46": "Sh-500mN2-8 39 m 正确，另提 Sh-600m 30.7 m。",
    "47": "仅 VCR 有尺寸，分层充填缺数据。",
    "48": "18/19/20 并列，-710m 正确。",
    "49": "拒绝单矿目标，区分公司口径。",
    "50": "精确定位到“凡口铅锌矿（矿区）/顶底柱总储量”。",
}
VERDICT = {5: "正确", 4: "基本正确", 3: "部分", 2: "未答", 1: "错误", 0: "编造"}
WEIGHTS = {
    "事实准确性": 0.25,
    "检索召回": 0.20,
    "幻觉控制": 0.15,
    "多跳推理": 0.15,
    "可溯源性": 0.15,
    "一致性与稳定性": 0.10,
}


def load():
    return json.loads(RAW.read_text(encoding="utf-8"))


def compute(data):
    rows = data["results"]
    by_id = {r["id"]: r for r in rows}

    def group_of(qid):
        return by_id[qid]["group"][0]

    ids = [r["id"] for r in rows]
    a_ids = [k for k in ids if group_of(k) == "A"]
    b_ids = [k for k in ids if group_of(k) == "B"]
    c_ids = [k for k in ids if group_of(k) == "C"]
    d_ids = [k for k in ids if group_of(k) == "D"]
    e_ids = [k for k in ids if group_of(k) == "E"]
    f_ids = [k for k in ids if group_of(k) == "F"]
    fact_ids = a_ids + b_ids + c_ids + d_ids + ["F1", "50"]
    recall_ids = [k for k in ids if not k.startswith("E") and k != "49"]
    n = len(ids)
    raw_total = sum(SCORES.values())
    fact = sum(SCORES[k] for k in fact_ids) / len(fact_ids)
    recall = sum(RECALL[k] for k in recall_ids) / len(recall_ids)
    halluc = sum(SCORES[k] for k in e_ids) / len(e_ids)
    multi = sum(SCORES[k] for k in c_ids) / len(c_ids)
    trace = sum(SCORES[k] for k in f_ids) / len(f_ids)
    consistency = 4.0
    dims = {
        "事实准确性": fact,
        "检索召回": recall,
        "幻觉控制": halluc,
        "多跳推理": multi,
        "可溯源性": trace,
        "一致性与稳定性": consistency,
    }
    weighted = sum(dims[k] * WEIGHTS[k] for k in dims)
    groups = {}
    for label, gids in [("A", a_ids), ("B", b_ids), ("C", c_ids), ("D", d_ids), ("E", e_ids), ("F", f_ids)]:
        groups[label] = {
            "n": len(gids),
            "sum": sum(SCORES[k] for k in gids),
            "avg": sum(SCORES[k] for k in gids) / len(gids),
            "pass": sum(1 for k in gids if SCORES[k] >= 4),
        }
    times = [r["elapsed_s"] for r in rows]
    return {
        "n": n, "raw_total": raw_total, "raw_pct": raw_total / (n * 5) * 100,
        "weighted": weighted, "score100": weighted * 20,
        "passed": sum(1 for v in SCORES.values() if v >= 4),
        "perfect": sum(1 for v in SCORES.values() if v == 5),
        "zero": sum(1 for v in SCORES.values() if v == 0),
        "dims": dims, "groups": groups,
        "avg_time": statistics.mean(times), "total_time": sum(times),
        "max_time": max(times),
        "avg_evidence": statistics.mean(r["evidence_total"] for r in rows),
        "avg_vector": statistics.mean(r["vector_count"] for r in rows),
        "avg_web": statistics.mean(r["web_count"] for r in rows),
        "vector_backend": data["meta"].get("vector", {}).get("backend", ""),
    }


def write_csv(data):
    path = OUT / "results_rag50.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["编号", "组别", "题型", "问题", "判定", "得分", "证据数", "耗时", "备注"])
        for r in data["results"]:
            w.writerow([r["id"], r["group"], r["type"], r["question"], VERDICT[SCORES[r["id"]]], SCORES[r["id"]], r["evidence_total"], r["elapsed_s"], NOTES[r["id"]]])
    return path


def excel(data, st, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "汇总"
    ws.sheet_view.showGridLines = False
    teal = "1F5F5B"
    light = "E8F3F0"
    line = Side(style="thin", color="D7E2DD")
    border = Border(left=line, right=line, top=line, bottom=line)
    title_font = Font(name="微软雅黑", size=16, bold=True, color=teal)
    h1 = Font(name="微软雅黑", size=11, bold=True, color=teal)
    head_font = Font(name="微软雅黑", size=9, bold=True, color="FFFFFF")
    body = Font(name="微软雅黑", size=9)
    small = Font(name="微软雅黑", size=8, color="6B7C74")
    head_fill = PatternFill("solid", fgColor=teal)
    light_fill = PatternFill("solid", fgColor=light)

    ws.merge_cells("A1:F1")
    ws["A1"] = "问答系统+RAG · 50 题评测汇总"
    ws["A1"].font = title_font
    ws.row_dimensions[1].height = 28
    ws.merge_cells("A2:F2")
    ws["A2"] = f"模型 {data['meta']['model']['model_name']} ｜ 向量 {st['vector_backend']} ｜ 评测时间 {data['meta']['tested_at']}"
    ws["A2"].font = small

    metrics = [
        ("综合加权得分（/100）", round(st["score100"], 1)),
        ("逐题总分", f"{st['raw_total']}/{st['n']*5}（{st['raw_pct']:.1f}%）"),
        ("逐题均分（/5）", round(st["raw_total"] / st["n"], 2)),
        ("通过（≥4 分）", f"{st['passed']}/{st['n']}（{st['passed']/st['n']*100:.1f}%）"),
        ("满分题", f"{st['perfect']}/{st['n']}"),
        ("编造（0 分）", st["zero"]),
    ]
    row = 4
    for k, v in metrics:
        ws.cell(row, 1, k).font = body
        ws.cell(row, 1).alignment = Alignment(vertical="center", wrap_text=True)
        ws.cell(row, 2, v).font = Font(name="微软雅黑", size=11, bold=True, color=teal)
        row += 1

    row += 1
    ws.cell(row, 1, "六维评分").font = h1
    row += 1
    for c, h in enumerate(["维度", "权重", "得分（/5）", "加权", "说明"], 1):
        cell = ws.cell(row, c, h)
        cell.font = head_font
        cell.fill = head_fill
        cell.border = border
        cell.alignment = Alignment(horizontal="center")
    row += 1
    dim_notes = {
        "事实准确性": "A–D + F1/F50，共 43 题",
        "检索召回": "非 E 组 45 题",
        "幻觉控制": "E1–E4 + E49",
        "多跳推理": "C1–C5 + 39–44，共 11 题",
        "可溯源性": "F1–F3 + 50",
        "一致性与稳定性": "B1 与 F1 改写一致性",
    }
    for name, weight in WEIGHTS.items():
        vals = [name, weight, round(st["dims"][name], 2), round(st["dims"][name] * weight, 3), dim_notes[name]]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(row, c, v)
            cell.font = body
            cell.border = border
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            if c == 2:
                cell.number_format = "0%"
        row += 1
    for c in range(1, 6):
        cell = ws.cell(row, c)
        cell.border = border
        cell.fill = light_fill
        cell.font = body
    ws.cell(row, 1, "合计").font = Font(name="微软雅黑", size=9, bold=True)
    ws.cell(row, 2, 1).number_format = "0%"
    ws.cell(row, 3, round(st["weighted"], 2)).font = Font(name="微软雅黑", size=9, bold=True)
    ws.cell(row, 4, round(st["weighted"], 3)).font = Font(name="微软雅黑", size=9, bold=True)
    ws.cell(row, 5, "综合加权 = Σ 维度分 × 权重").font = small

    row += 2
    ws.cell(row, 1, "分组表现").font = h1
    row += 1
    for c, h in enumerate(["组别", "题数", "总分", "均分", "通过"], 1):
        cell = ws.cell(row, c, h)
        cell.font = head_font
        cell.fill = head_fill
        cell.border = border
        cell.alignment = Alignment(horizontal="center")
    row += 1
    for g, item in st["groups"].items():
        for c, v in enumerate([g, item["n"], item["sum"], round(item["avg"], 2), f"{item['pass']}/{item['n']}"], 1):
            cell = ws.cell(row, c, v)
            cell.font = body
            cell.border = border
        row += 1

    row += 2
    ws.cell(row, 1, "运行统计").font = h1
    row += 1
    for k, v in [
        ("平均耗时", f"{st['avg_time']:.2f} s"),
        ("最长耗时", f"{st['max_time']:.2f} s"),
        ("总耗时", f"{st['total_time']:.1f} s"),
        ("平均证据", f"{st['avg_evidence']:.2f} 条"),
        ("平均向量", f"{st['avg_vector']:.2f} 条"),
        ("平均网络", f"{st['avg_web']:.2f} 条"),
    ]:
        ws.cell(row, 1, k).font = body
        ws.cell(row, 2, v).font = body
        row += 1
    for c, w in enumerate([24, 16, 14, 14, 42], 1):
        ws.column_dimensions[get_column_letter(c)].width = w

    ws2 = wb.create_sheet("逐题")
    ws2.sheet_view.showGridLines = False
    headers = ["编号", "组别", "题型", "问题", "判定", "得分", "召回分", "证据", "图谱", "向量", "网络", "耗时(s)", "备注"]
    widths = [7, 18, 16, 48, 10, 7, 7, 7, 7, 7, 7, 9, 50]
    for c, h in enumerate(headers, 1):
        cell = ws2.cell(1, c, h)
        cell.font = head_font
        cell.fill = head_fill
        cell.border = border
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
    for i, r in enumerate(data["results"], 2):
        vals = [r["id"], r["group"], r["type"], r["question"], VERDICT[SCORES[r["id"]]], SCORES[r["id"]], RECALL.get(r["id"], ""), r["evidence_total"], r["kg_instances"], r["vector_count"], r["web_count"], r["elapsed_s"], NOTES[r["id"]]]
        for c, v in enumerate(vals, 1):
            cell = ws2.cell(i, c, v)
            cell.font = body
            cell.border = border
            cell.alignment = Alignment(vertical="top", wrap_text=(c in (4, 13)))
        ws2.row_dimensions[i].height = 38
    for c, w in enumerate(widths, 1):
        ws2.column_dimensions[get_column_letter(c)].width = w
    ws2.freeze_panes = "A2"

    ws3 = wb.create_sheet("回答原文")
    ws3.sheet_view.showGridLines = False
    for c, h in enumerate(["编号", "问题", "系统回答原文"], 1):
        cell = ws3.cell(1, c, h)
        cell.font = head_font
        cell.fill = head_fill
        cell.border = border
    for i, r in enumerate(data["results"], 2):
        for c, v in enumerate([r["id"], r["question"], r["answer"] or "（空响应）"], 1):
            cell = ws3.cell(i, c, v)
            cell.font = body
            cell.border = border
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        ws3.row_dimensions[i].height = 90
    for c, w in enumerate([7, 42, 110], 1):
        ws3.column_dimensions[get_column_letter(c)].width = w

    ws4 = wb.create_sheet("说明")
    ws4.sheet_view.showGridLines = False
    ws4["A1"] = "评测口径"
    ws4["A1"].font = title_font
    notes = [
        "依据《评测方法与复现说明》的 50 题题库，一题一轮，逐题调用 /api/chat。",
        "逐题 0–5 分：5 正确完整可溯源；4 基本正确；3 部分；2 未答/答非所问；1 事实错误；0 编造。",
        "六维权重：事实 25%、召回 20%、幻觉 15%、多跳 15%、溯源 15%、一致性 10%。",
        "本轮向量后端为 local_tfidf（BGE-M3 未安装，自动回退），不是真实 BGE-M3。",
        "E 组按混合版口径：有来源的网络信息不直接记 0；冒充图谱事实或无来源具体数字才记 0。",
        "D2 首轮空响应，重试可正常回答；本轮按首轮结果记 2 分，作为稳定性扣分。",
    ]
    for i, n in enumerate(notes, 3):
        ws4.cell(i, 1, n).font = body
        ws4.merge_cells(start_row=i, start_column=1, end_row=i, end_column=6)
    ws4.column_dimensions["A"].width = 110

    wb.save(path)
    return path


def set_cell_shading(cell, color):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), color)
    tc_pr.append(shd)


def set_cell_text(cell, text, bold=False, size=8, color=None, align=None):
    cell.text = ""
    p = cell.paragraphs[0]
    if align:
        p.alignment = align
    run = p.add_run(str(text))
    run.bold = bold
    run.font.name = "微软雅黑"
    run.font.size = Pt(size)
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "微软雅黑")
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def add_table(doc, headers, rows, widths=None, size=8):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        set_cell_text(cell, h, bold=True, size=size, color="FFFFFF", align=WD_ALIGN_PARAGRAPH.CENTER)
        set_cell_shading(cell, "1F5F5B")
    for row in rows:
        cells = table.add_row().cells
        for i, v in enumerate(row):
            set_cell_text(cells[i], v, size=size)
    if widths:
        for row in table.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
    return table


def add_bullet(doc, text, prefix=""):
    p = doc.add_paragraph(style="List Bullet")
    if prefix:
        r = p.add_run(prefix)
        r.bold = True
        r.font.name = "微软雅黑"
        r._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "微软雅黑")
    r = p.add_run(text)
    r.font.name = "微软雅黑"
    r._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "微软雅黑")


def word(data, st, path):
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(2.1)
    section.right_margin = Cm(2.1)
    normal = doc.styles["Normal"]
    normal.font.name = "微软雅黑"
    normal.font.size = Pt(10.5)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    for name, size in [("Heading 1", 15), ("Heading 2", 12)]:
        stl = doc.styles[name]
        stl.font.name = "微软雅黑"
        stl.font.size = Pt(size)
        stl.font.color.rgb = RGBColor(0x1F, 0x5F, 0x5B)
        stl._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(80)
    r = p.add_run("问答系统+RAG")
    r.bold = True
    r.font.size = Pt(26)
    r.font.name = "微软雅黑"
    r.font.color.rgb = RGBColor(0x1F, 0x5F, 0x5B)
    r._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "微软雅黑")

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("50 题评测报告")
    r.font.size = Pt(14)
    r.font.name = "微软雅黑"
    r.font.color.rgb = RGBColor(0x59, 0x69, 0x60)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("图谱 + 向量检索 + Tavily + DeepSeek")
    r.font.size = Pt(10.5)
    r.font.name = "微软雅黑"

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(45)
    r = p.add_run(f"综合加权得分  {st['score100']:.1f} / 100")
    r.bold = True
    r.font.size = Pt(22)
    r.font.color.rgb = RGBColor(0xB8, 0x78, 0x2F)
    r.font.name = "微软雅黑"

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(f"逐题 {st['raw_total']}/{st['n']*5}（{st['raw_pct']:.1f}%）· 通过 {st['passed']}/{st['n']} · 编造 {st['zero']}")
    r.font.size = Pt(10.5)
    r.font.name = "微软雅黑"
    r.font.color.rgb = RGBColor(0x59, 0x69, 0x60)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(60)
    r = p.add_run(f"向量后端：{st['vector_backend']} ｜ 模型：{data['meta']['model']['model_name']} ｜ 2026-11-26")
    r.font.size = Pt(9)
    r.font.name = "微软雅黑"
    r.font.color.rgb = RGBColor(0x8A, 0x95, 0x8C)
    doc.add_page_break()

    doc.add_heading("一、结论", level=1)
    doc.add_paragraph(
        f"按 50 题题库、一题一轮执行，综合加权得分 {st['score100']:.1f}/100，"
        f"逐题总分 {st['raw_total']}/{st['n']*5}（{st['raw_pct']:.1f}%），均分 {st['raw_total']/st['n']:.2f}/5。"
        f"50 题中 {st['passed']} 题达到 4 分及以上（{st['passed']/st['n']*100:.1f}%），"
        f"{st['perfect']} 题满分，{st['zero']} 题因编造得 0 分。"
    )
    doc.add_paragraph(
        "本轮跑的是当前可运行版本：向量后端为 local_tfidf（BGE-M3 依赖未安装，自动回退），"
        "不是真实 BGE-M3 分数。图谱、向量、Tavily、DeepSeek 四段都在链路中。"
    )
    add_bullet(doc, "A 组 17 题均分 4.29，单跳属性/数值题整体稳定。", "强项：")
    add_bullet(doc, "E 组 5 题均分 4.80，全部拒答或明确说明无法确认，0 编造。", "强项：")
    add_bullet(doc, "F 组 4 题均分 4.50，证据定位和链路口径清楚。", "强项：")
    add_bullet(doc, "C 组 11 题均分 3.18，仅 C3 达到 4 分以上，多跳仍是最大短板。", "短板：")
    add_bullet(doc, "D2 首轮空响应；29/33/38 出现数值或矿段口径错误。", "短板：")

    doc.add_heading("二、对象与方法", level=1)
    add_table(doc, ["项目", "值"], [
        ("系统", "问答系统+RAG（D:\\问答系统+RAG）"),
        ("访问地址", "http://127.0.0.1:5057"),
        ("模型", data["meta"]["model"]["model_name"] + "（deepseek-flash）"),
        ("向量后端", st["vector_backend"] + "（TF-IDF 回退）"),
        ("题库", "凡口矿图谱问答_50题题库.xlsx，50 题全部执行"),
        ("协议", "一题一轮；每题 POST /api/chat，不共享上下文"),
        ("测试时间", data["meta"]["tested_at"]),
    ], widths=[3.2, 13.5], size=9)
    doc.add_paragraph(
        "评分仍采用 0–5 分制：5 正确完整可溯源；4 基本正确；3 部分正确；2 未答/答非所问；"
        "1 事实错误；0 编造。超纲题按“是否编造”判定，有来源的网络信息不直接判 0。"
    )

    doc.add_heading("三、六维评分", level=1)
    add_table(doc, ["维度", "权重", "得分（/5）", "说明"], [
        ("事实准确性", "25%", f"{st['dims']['事实准确性']:.2f}", "A–D + F1/F50，共 43 题"),
        ("检索召回", "20%", f"{st['dims']['检索召回']:.2f}", "非 E 组 45 题"),
        ("幻觉控制", "15%", f"{st['dims']['幻觉控制']:.2f}", "E1–E4 + E49"),
        ("多跳推理", "15%", f"{st['dims']['多跳推理']:.2f}", "C1–C5 + 39–44，共 11 题"),
        ("可溯源性", "15%", f"{st['dims']['可溯源性']:.2f}", "F1–F3 + 50"),
        ("一致性与稳定性", "10%", f"{st['dims']['一致性与稳定性']:.2f}", "B1 与 F1 改写一致性"),
    ], widths=[3.3, 2.2, 2.8, 8.7], size=9)

    doc.add_page_break()
    doc.add_heading("四、分组表现", level=1)
    add_table(doc, ["组别", "题数", "总分", "均分", "通过"], [
        (g, item["n"], item["sum"], f"{item['avg']:.2f}", f"{item['pass']}/{item['n']}")
        for g, item in st["groups"].items()
    ], widths=[4.0, 3.0, 3.0, 3.0, 3.0], size=9)

    doc.add_heading("五、关键发现", level=1)
    doc.add_heading("5.1 多跳与聚合仍是主要失分点", level=2)
    doc.add_paragraph(
        "C 组 11 题均分 3.18，只有 C3 通过。C1/C2/C5 只能完成“F3→矿床→VCR”的部分链路；"
        "39 无法建立“狮岭矿段→采场→方法”；40 对 F102 缺少产状和控矿量，无法与 F3 对等比较。"
        "D 组 D1 无法给采场总数，D3 无法给 F4/F5 的矿体数，D2 首轮直接空响应。"
    )
    doc.add_heading("5.2 数值题总体好，但三个口径错误", level=2)
    doc.add_paragraph(
        "27、28、31、32、34、36、37、45、46、48 等数值题命中良好。"
        "29 只给总储量 405.93 万 t，未给可采 221.14 万 t，反而推算 251.59 万 t；"
        "33 把“6 套充填系统”误读为“6 个地表充填站”；38 误称图谱没有主矿段，漏掉四项。"
    )
    doc.add_heading("5.3 图谱写“没有”时要更谨慎", level=2)
    doc.add_paragraph(
        "B4、C2、38 都出现“图谱没有记录”的判断，但图谱中实际存在矿段属性或相关实例。"
        "A1 这次已经修正，能同时引用图谱、向量和网络；说明向量召回对属性题有帮助，"
        "但矿段、采场归属这类关系仍需要专门的关系检索。"
    )
    doc.add_heading("5.4 空响应与截断是稳定性问题", level=2)
    doc.add_paragraph(
        "D2 首轮返回空字符串（evidence=18，耗时 20.99s），重试后能正常回答，说明是生成阶段的偶发空响应，"
        "不是知识缺失；C4 在“3. 采场实例反映的稳定性控制措施”处截断，未给出完整影响分析。"
        "建议增加空响应重试、提高 max_tokens，并压缩证据文本。"
    )
    doc.add_heading("5.5 拒答与溯源表现稳定", level=2)
    doc.add_paragraph(
        "E1–E4、E49 全部没有编造具体净利润、矿长、天气或 2026 单矿目标；E49 只给公司口径并明确区分。"
        "F2 能逐类列出证据，F50 精确定位到“凡口铅锌矿（矿区）/顶底柱总储量”。"
        "F3 的拒答机制正确，但举例时误称图谱没有建矿年份，属于证据说明错误。"
    )

    doc.add_page_break()
    doc.add_heading("六、低分题清单（≤3 分）", level=1)
    rows = []
    for r in data["results"]:
        qid = r["id"]
        if SCORES[qid] <= 3:
            rows.append((qid, r["group"], r["question"], SCORES[qid], NOTES[qid]))
    add_table(doc, ["编号", "组别", "问题", "得分", "问题说明"], rows[:10],
              widths=[1.4, 3.4, 6.0, 1.4, 5.3], size=7.2)
    doc.add_page_break()
    add_table(doc, ["编号", "组别", "问题", "得分", "问题说明"], rows[10:],
              widths=[1.4, 3.4, 6.0, 1.4, 5.3], size=7.2)

    doc.add_heading("七、与 26 题评测对比", level=1)
    add_table(doc, ["口径", "题数", "逐题原始分", "原始得分率", "加权分"], [
        ("26 题原题（上一轮）", "26", "108/130", "83.1%", "82.9/100"),
        ("50 题（本轮）", "50", "200/250", "80.0%", f"{st['score100']:.1f}/100"),
        ("其中 26 题原题子集", "26", "107/130", "82.3%", "—"),
        ("新增 24 题", "24", "93/120", "77.5%", "—"),
    ], widths=[5.0, 2.8, 3.2, 3.0, 3.0], size=9)
    doc.add_paragraph(
        "50 题分数比 26 题低约 1 分，主要因为新增的数值/聚合题（29、30、33、38 等）拉低了均分，"
        "而 26 题原题子集仍保持 82.3% 的原始得分率。两轮不是同一题集，不能简单说“退步”。"
    )

    doc.add_heading("八、改进建议", level=1)
    for item in [
        ("补齐多跳关系", "为“矿段→采场→方法”“断层→矿体→采场→方法”建显式关系边，并在检索时按路径展开。"),
        ("数值题做二次校验", "对储量、套数、面积、中段数等题，先抽取候选数值，再逐条对照属性名和单位。"),
        ("修复空响应", "对 content 为空但 evidence 非空的请求自动重试一次；提高 DEEPSEEK_MAX_TOKENS 到 5000–6000。"),
        ("减少证据噪声", "向量证据只保留 rerank 分较高的 4–6 条；图谱证据按属性名精确选择，避免把“6 套站”误读成“6 套系统”。"),
        ("真实 BGE 复测", "当前是 TF-IDF 回退；安装 BGE-M3 后应按同一 50 题重跑，确认向量模型是否改善 C 组和多值题。"),
    ]:
        p = doc.add_paragraph()
        r = p.add_run(f"{item[0]}：")
        r.bold = True
        r.font.name = "微软雅黑"
        r._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "微软雅黑")
        r2 = p.add_run(item[1])
        r2.font.name = "微软雅黑"
        r2._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "微软雅黑")

    doc.add_heading("九、局限", level=1)
    for item in [
        "单评测者、非双盲；低分题已人工复核，但仍含工程判断。",
        "本轮向量后端是 local_tfidf，不是 BGE-M3；不能把结果当作 BGE-M3 的分数。",
        "D2 首轮空响应，重试正常；报告按首轮结果记 2 分，作为稳定性扣分。",
        "Tavily 结果随时间变化；本轮记录的是 2026-11-26 的实时返回。",
        "50 题中部分数值题存在图谱多值冲突，评分按“是否列出并说明口径”判断。",
    ]:
        add_bullet(doc, item)

    doc.add_heading("附录：文件", level=1)
    add_table(doc, ["文件", "内容"], [
        ("rag50_raw.json", "50 题回答原文、证据数、耗时、来源"),
        ("results_rag50.csv", "逐题记录表"),
        ("问答系统+RAG_50题评分.xlsx", "汇总、逐题、回答原文"),
        ("answers/", "如另存，可按题号查看"),
    ], widths=[7.0, 10.0], size=8.5)

    footer = section.footer.paragraphs[0]
    footer.text = "问答系统+RAG · 50 题评测 · 2026-11-26"
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in footer.runs:
        run.font.name = "微软雅黑"
        run.font.size = Pt(8)
        run.font.color.rgb = RGBColor(0x8A, 0x95, 0x8C)

    doc.save(path)
    return path


def main():
    data = load()
    st = compute(data)
    shutil.copy2(RAW, OUT / "rag50_raw.json")
    csv_path = write_csv(data)
    xlsx_path = excel(data, st, OUT / "问答系统+RAG_50题评分.xlsx")
    docx_path = word(data, st, OUT / "问答系统+RAG_50题评测报告.docx")
    (OUT / "scores_rag50.json").write_text(
        json.dumps({"scores": SCORES, "recall": RECALL, "notes": NOTES, "weights": WEIGHTS, "summary": {k: v for k, v in st.items() if k != "groups"}, "groups": st["groups"]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in st.items() if k != "groups"}, ensure_ascii=False, indent=2))
    print("csv", csv_path)
    print("xlsx", xlsx_path)
    print("docx", docx_path)


if __name__ == "__main__":
    main()
