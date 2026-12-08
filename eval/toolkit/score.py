# -*- coding: utf-8 -*-
"""评分与统计。

用法：
    python score.py --init                     从题库生成 results.csv 空白记录表
    python score.py --init 题库.xlsx           指定题库
    python score.py --score results.csv        读取填写后的结果，输出 评分汇总.xlsx

results.csv 列：编号,组别,题型,问题,判定,得分,证据数,耗时,备注
判定取值：正确 / 基本正确 / 部分 / 未答 / 错误 / 未测
得分留空时按判定自动折算：5 / 4 / 3 / 2 / 1 / 未测不计

判分口径（2026-12-04 修订）：
不强制按图谱链路顺序作答；单题只看事实正确性、用户直接问到的实体/属性/数值是否完整、
证据是否可追溯。链路顺序只用于失分诊断，不单独扣分。
"""
import csv
import sys
import json
import collections

BANK = "凡口矿图谱问答_50题题库.xlsx"
OUT_CSV = "results.csv"
OUT_XLSX = "评分汇总.xlsx"

VERDICT_SCORE = {"正确": 5, "基本正确": 4, "部分": 3, "未答": 2, "错误": 1, "未测": None}

SCORING_RULES = {
    "修订日期": "2026-12-04",
    "不再扣分": "未按图谱链路顺序逐级展开、未复述中间实体或关系（题目明确要求列出者除外）",
    "判据": ["事实正确性", "用户直接问到的实体/属性/数值完整性", "可溯源性"],
    "说明": "图谱链路仅用于失分诊断；图谱召回单独标记，不因网络答对而掩盖 KG 未召回。",
}


def init(bank=BANK):
    from openpyxl import load_workbook
    wb = load_workbook(bank, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = []
    for r in range(2, ws.max_row + 1):
        qid = ws.cell(row=r, column=1).value
        if not qid:
            continue
        rows.append([qid, ws.cell(row=r, column=2).value, ws.cell(row=r, column=3).value,
                     ws.cell(row=r, column=4).value, "", "", "", "", ""])
    with open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["编号", "组别", "题型", "问题", "判定", "得分", "证据数", "耗时", "备注"])
        w.writerows(rows)
    print(f"已生成 {OUT_CSV}（{len(rows)} 题）")


def score(path=OUT_CSV):
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    detail = []
    for r in rows:
        verdict = (r.get("判定") or "").strip()
        raw = (r.get("得分") or "").strip()
        if raw.isdigit():
            s = int(raw)
        else:
            s = VERDICT_SCORE.get(verdict)
        if verdict == "未测" or (not verdict and not raw):
            s = None
        detail.append({"编号": r["编号"], "组别": r["组别"], "问题": r["问题"],
                       "判定": verdict or ("已评分" if s is not None else "未测"),
                       "得分": s, "证据数": r.get("证据数") or "",
                       "耗时": r.get("耗时") or "", "备注": r.get("备注") or ""})

    valid = [d for d in detail if d["得分"] is not None]
    n = len(valid)
    passed = sum(1 for d in valid if d["得分"] >= 4)
    avg = sum(d["得分"] for d in valid) / n if n else 0
    halluc = sum(1 for d in valid if d["得分"] == 0)

    groups = collections.OrderedDict()
    for d in detail:
        g = d["组别"] or "未分组"
        groups.setdefault(g, []).append(d)
    gstat = []
    for g, items in groups.items():
        v = [x for x in items if x["得分"] is not None]
        gstat.append([g, len(items), len(v),
                      round(sum(x["得分"] for x in v) / len(v), 2) if v else "-",
                      f"{sum(1 for x in v if x['得分'] >= 4)}/{len(v)}"])

    print(f"有效题 {n} ｜ 通过 {passed}（{passed/n*100:.0f}%）｜ 均分 {avg:.2f}/5 ｜ 编造 {halluc}")
    for row in gstat:
        print("  ", " | ".join(str(x) for x in row))

    # 输出 xlsx
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    thin = Side(style="thin", color="D5DEDE")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    head_font = Font(name="微软雅黑", size=9, bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="1F4E5F")
    body = Font(name="微软雅黑", size=9)

    wb = Workbook()
    ws = wb.active
    ws.title = "明细"
    ws.sheet_view.showGridLines = False
    cols = ["编号", "组别", "问题", "判定", "得分", "证据数", "耗时", "备注"]
    for i, h in enumerate(cols, start=1):
        c = ws.cell(row=1, column=i, value=h)
        c.font = head_font
        c.fill = head_fill
        c.border = border
        c.alignment = Alignment(horizontal="center", vertical="center")
    for i, d in enumerate(detail):
        for j, k in enumerate(cols, start=1):
            c = ws.cell(row=2 + i, column=j, value=d[k])
            c.font = body
            c.border = border
            c.alignment = Alignment(vertical="center", wrap_text=(k == "问题"))
    for i, w in enumerate([6, 14, 48, 10, 6, 7, 7, 24], start=1):
        ws.column_dimensions[chr(64 + i)].width = w

    ws2 = wb.create_sheet("汇总")
    ws2.sheet_view.showGridLines = False
    ws2["A1"] = "评测汇总"
    ws2["A1"].font = Font(name="微软雅黑", size=13, bold=True, color="1F4E5F")
    summary = [("有效题数", n), ("通过（≥4 分）", passed),
               ("通过率", f"{passed/n*100:.0f}%" if n else "-"),
               ("逐题均分", round(avg, 2)), ("编造（0 分）", halluc)]
    for i, (k, v) in enumerate(summary):
        ws2.cell(row=3 + i, column=1, value=k).font = body
        ws2.cell(row=3 + i, column=2, value=v).font = body
    ws2["A9"] = "分组"
    ws2["A9"].font = Font(name="微软雅黑", size=10, bold=True, color="1F4E5F")
    for i, h in enumerate(["组别", "题数", "有效", "均分", "通过"], start=1):
        c = ws2.cell(row=10, column=i, value=h)
        c.font = head_font
        c.fill = head_fill
        c.border = border
    for i, row in enumerate(gstat):
        for j, v in enumerate(row, start=1):
            c = ws2.cell(row=11 + i, column=j, value=v)
            c.font = body
            c.border = border

    rule_row = 13 + len(gstat)
    c = ws2.cell(row=rule_row, column=1, value="判分口径（2026-12-04 修订）")
    c.font = Font(name="微软雅黑", size=10, bold=True, color="1F4E5F")
    rule_lines = [
        "不按图谱链路顺序单独扣分；未逐跳复述不扣分。",
        "只看：事实正确 / 用户直接问到的实体、属性、数值完整 / 证据可追溯。",
        "题目明确要求列出实体或关系时（如 C5），遗漏或答错仍扣分。",
        "图谱召回单独标记，网络答对不替代 KG 召回。",
    ]
    for i, line in enumerate(rule_lines):
        r = rule_row + 1 + i
        ws2.merge_cells(start_row=r, start_column=1, end_row=r, end_column=5)
        c = ws2.cell(row=r, column=1, value=line)
        c.font = body
        c.alignment = Alignment(vertical="center", wrap_text=True)

    for i, w in enumerate([16, 10, 10, 10, 10], start=1):
        ws2.column_dimensions[chr(64 + i)].width = w

    wb.save(OUT_XLSX)
    print(f"\n已输出 {OUT_XLSX}")
    metrics = {"有效题": n, "通过": passed, "均分": round(avg, 2), "编造": halluc,
               "分组": gstat, "判分规则": SCORING_RULES}
    json.dump(metrics, open("metrics.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print("判分口径：按事实正确 / 直接问到的实体、属性、数值完整 / 证据可追溯评分；链路顺序不单独扣分。")


if __name__ == "__main__":
    if "--init" in sys.argv:
        args = [a for a in sys.argv[1:] if not a.startswith("--")]
        init(args[0] if args else BANK)
    elif "--score" in sys.argv:
        args = [a for a in sys.argv[1:] if not a.startswith("--")]
        score(args[0] if args else OUT_CSV)
    else:
        print(__doc__)
