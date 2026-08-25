"""生成测试用商品信息 Excel（含合并单元格、多行表头、多规格商品），验证分块质量。

用法：.venv/Scripts/python scripts/seed_sample_data.py  ->  data/sample_products.xlsx
"""
import sys
from pathlib import Path

# Windows GBK 控制台兼容
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import openpyxl
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sample_products.xlsx"


def build() -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "商品信息表"

    # 标题行（合并单元格）
    ws.merge_cells("A1:H1")
    ws["A1"] = "云商电商平台 商品信息总表（2026 版）"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A1"].fill = PatternFill("solid", fgColor="D9E1F2")

    # 二级说明行（合并单元格）
    ws.merge_cells("A2:H2")
    ws["A2"] = "本表为客服知识库数据源，价格、库存、售后条款如有变动请更新本表后重新上传"

    # 表头行（第3行，双行表头：第4行是子表头）
    headers = ["商品名称", "SKU", "分类", "规格", "价格(元)", "库存", "售后服务", "商品卖点"]
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=3, column=col, value=h)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="FFF2CC")

    products = [
        # 同商品多规格行（聚合测试）
        ("小米手环9 标准版", "XM9-STD", "智能穿戴", "曜石黑 / 50m防水 / 1.62英寸AMOLED屏", 249, 500,
         "7天无理由退货，1年保修", "心率监测、睡眠监测、60Hz高刷、最长21天续航、NFC公交卡(标准版无NFC)"),
        ("小米手环9 NFC版", "XM9-NFC", "智能穿戴", "云峰白 / 50m防水 / 1.62英寸AMOLED屏", 289, 300,
         "7天无理由退货，1年保修", "支持NFC公交卡/门禁卡、心率监测、睡眠监测、60Hz高刷、最长21天续航"),
        ("小米手环9 陶瓷特别版", "XM9-CER", "智能穿戴", "陶瓷机身 / 50m防水", 349, 100,
         "7天无理由退货，1年保修", "陶瓷机身质感、心率监测、NFC功能、21天续航"),
        # 普通单行商品
        ("绿联65W氮化镓充电器", "UGREEN-65W-GAN", "3C配件", "白色 / 三口输出(2C1A) / 折叠插脚", 89, 1200,
         "30天退换，2年质保", "氮化镓体积小、支持PD3.0/QC4+、可同时充手机+笔记本"),
        ("绿联100W氮化镓充电器", "UGREEN-100W-GAN", "3C配件", "黑色 / 四口输出(3C1A) / 桌面款", 169, 800,
         "30天退换，2年质保", "100W大功率、支持手机+笔记本同时快充"),
        ("华为FreeBuds Pro 3", "HW-FB3-PRO", "智能穿戴", "雅川青 / 主动降噪 / 无线充", 1399, 260,
         "7天无理由退货，1年保修", "48dB深度降噪、星闪连接、36小时总续航、双设备连接"),
        ("罗技MX Master 3S 无线鼠标", "LOGI-MX3S", "电脑外设", "石墨灰 / 8000DPI / 蓝牙+接收器", 699, 350,
         "15天无理由退货，2年质保", "静音微动、MagSpeed电磁滚轮、多设备Flow跨屏"),
        ("小米智能摄像机3 云台版", "XM-CAM3-PT", "智能家居", "白色 / 2.5K画质 / 360°云台", 199, 1500,
         "7天无理由退货，1年保修", "AI人形侦测、双向语音、红外夜视、支持NAS存储"),
        ("公牛插座6位总控", "BULL-6-PORT", "家居电工", "白色 / 1.8米线 / 总控开关", 49.9, 3000,
         "15天无理由退货，质保10年", "新国标安全门、一体铜条、阻燃材料"),
        ("京东京造乳胶枕", "JJZ-LATEX-PILLOW", "家居床品", "S码(矮枕) / 天然乳胶 / 可水洗枕套", 129, 900,
         "30天无理由退货", "泰国进口乳胶、93%乳胶含量、蜂窝透气孔"),
    ]
    for i, p in enumerate(products):
        r = 4 + i
        for col, v in enumerate(p, start=1):
            ws.cell(row=r, column=col, value=v)
        # 合并卖点列（长文本跨行显示不加高）
    # 列宽
    widths = [24, 14, 10, 30, 12, 8, 22, 55]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # 第二个 sheet：售后政策
    ws2 = wb.create_sheet("售后政策")
    ws2.append(["售后条款", "内容"])
    policies = [
        ["退换货规则", "自签收之日起7日内商品未拆封、不影响二次销售，支持无理由退换货；已拆封商品除质量问题外不支持退货"],
        ["质量问题", "商品存在性能故障时，签收后15日内可换货，1年内保修"],
        ["退款时效", "退货退款申请通过后，1-3个工作日内原路退回"],
        ["运费说明", "7天无理由退货由买家承担寄回运费；质量问题退换货由平台承担"],
        ["发票说明", "支持电子发票，下单后可在订单详情页自助申请"],
    ]
    for row in policies:
        ws2.append(row)
    ws2.column_dimensions["A"].width = 20
    ws2.column_dimensions["B"].width = 80

    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    print(f"✓ 测试数据已生成: {OUT}")


if __name__ == "__main__":
    build()
