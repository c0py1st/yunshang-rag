"""大样本知识库生成：5000 商品 Excel（多规格/超长卖点/布局边界）+ 15 万字 Markdown。

覆盖 chunkers 全部路径：
- 常规商品行；同商品多规格聚合（~20%）；超长卖点切块（~15%）；合并单元格/目录行
- 文本递归切分（MD 文档）

用法：backend/.venv/Scripts/python.exe scripts/loadtest/gen_kb_seed.py
输出：scripts/loadtest/out/generated/seed_products.xlsx + seed_manual.md
"""
import random
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import openpyxl
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = Path(__file__).resolve().parent / "out" / "generated"

N_PRODUCTS = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
random.seed(42)  # 确定性生成，可复现

CATEGORIES = ["智能穿戴", "3C配件", "电脑外设", "智能家居", "家居电工", "家居床品", "厨房小电", "清洁电器"]
PREFIXES = ["小米", "华为", "绿联", "罗技", "公牛", "京东京造", "飞利浦", "美的"]
PRODUCT_TYPES = ["手环", "充电器", "鼠标", "音箱", "摄像头", "插座", "榨汁机", "扫地机", "台灯", "酸奶机"]
SUFFIX_UPPERS = ["标准版", "NFC版", "Pro", "Pro Max", "青春版", "陶瓷特别版", "无线版", "旗舰版"]
SPECS = ["曜石黑 / 50m防水", "云峰白 / 铝合金外壳", "雾霾蓝 / 磨砂质感", "深空灰 / 防指纹涂层",
         "薄荷绿 / 亲肤材质", "象牙白 / 金属边框", "石墨黑 / 碳纤纹理"]
SELLPOINTS = ["心率监测、睡眠监测", "支持PD3.0/QC4+快充", "AI人形侦测、双向语音", "红外夜视、NAS存储",
              "MagSpeed电磁滚轮", "主动降噪、36小时续航", "新国标安全门、阻燃材料", "蜂窝透气孔、93%乳胶含量",
              "一体铜条、超载保护", "IPX7防水、智能断电"]
POLICY = ["7天无理由退货，1年保修", "30天退换，2年质保", "15天无理由退货，质保10年", "30天无理由退货", "支持国补，以旧换新"]


def render_row(ws, row_idx, product: list[str]) -> None:
    for col, v in enumerate(product, start=1):
        ws.cell(row=row_idx, column=col, value=v)


def build_excel() -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "商品信息总表"

    # 布局：标题合并行 + 说明行 + 表头行（模拟真实上架表）
    ws.merge_cells("A1:H1")
    ws["A1"] = "云商电商平台 商品信息总表（压测数据集）"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A1"].fill = PatternFill("solid", fgColor="D9E1F2")
    ws.merge_cells("A2:H2")
    ws["A2"] = "本表为压测生成数据；价格、库存、售后条款均为模拟值"
    headers = ["商品名称", "SKU", "分类", "规格", "价格(元)", "库存", "售后服务", "商品卖点"]
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=3, column=col, value=h)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="FFF2CC")

    # 用参考上下文词表做拼装；每个商品独立 SKU（唯一值）
    prev_name = None
    j = 0
    while j < N_PRODUCTS:
        name = f"{random.choice(PREFIXES)}{random.choice(PRODUCT_TYPES)}{random.choice(SUFFIX_UPPERS)}"
        base = [name,
                f"SK-{j+1:06d}-{random.randint(10,99)}",
                random.choice(CATEGORIES),
                random.choice(SPECS),
                f"{random.randint(19, 9999)}",
                random.randint(10, 5000),
                random.choice(POLICY),
                random.choice(SELLPOINTS)]
        # 15% 超长卖点（1000-3000 字）→ 覆盖超长切块路径
        if random.random() < 0.15:
            base[7] = "，".join(random.choice(SELLPOINTS) for _ in range(120)) * 3
        # 20% 同商品多规格（2-4 行）→ 覆盖聚合路径
        if random.random() < 0.2:
            na = random.randint(2, 4)
            for k in range(na):
                row_ = list(base)
                row_[1] = f"{base[1]}-S{k+1}"
                row_[3] = f"{base[3]} / 规格变体{k+1}"
                render_row(ws, 4 + j, row_)
                j += 1
        else:
            render_row(ws, 4 + j, base)
            j += 1

    widths = [26, 16, 10, 28, 10, 8, 20, 60]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # 第二个 sheet：售后政策（表格切块路径）
    ws2 = wb.create_sheet("售后政策")
    ws2.append(["条款", "内容说明"])
    for i in range(300):
        ws2.append([f"条款{i+1}", f"{random.choice(POLICY)}；补充说明：{random.choice(SELLPOINTS)}" * 10])
    ws2.column_dimensions["A"].width = 16
    ws2.column_dimensions["B"].width = 100

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / "seed_products.xlsx"
    wb.save(path)
    return path


def build_md() -> Path:
    """15 万字 Markdown（商品选购指南）→ 覆盖文本递归切分。"""
    sections = []
    topic = ["价格区间怎么选", "保修政策说明", "常见问题清单", "旗舰与标准版差异", "多设备联动玩法"]
    for s_i, t in enumerate(topic):
        paras = []
        for _ in range(180):
            paras.append(
                f"## {t} 第{_}节\n"
                + "".join(random.choice(SELLPOINTS) + "；" for _ in range(20))
                + "具体到商品，请以商品详情页与知识库商品表为准。"
            )
        sections.append("\n\n".join(paras))
    path = OUT_DIR / "seed_manual.md"
    path.write_text("\n\n".join(sections), encoding="utf-8")
    return path


if __name__ == "__main__":
    xlsx = build_excel()
    md = build_md()
    print(f"✓ 大样本库生成完成:\n  {xlsx} ({xlsx.stat().st_size/1024/1024:.1f} MB)\n  {md} ({md.stat().st_size/1024/1024:.1f} MB)")
