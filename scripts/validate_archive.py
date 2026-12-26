#!/usr/bin/env python3
"""家庭健康档案校验脚本（标准库，零依赖）。

用法:
    python3 validate_archive.py <档案文件夹 | 单个 .md/.html 文件> [--today YYYY-MM-DD]

检查（对应 references/踩坑规则库.md 与 质量门禁.md）:
    FAIL 硬门禁: 证件号/手机号泄露、HTML 外部引用（云影像链接除外，须带
                 class="cloud-link"）、随访表残留已完成项、逾期未标注、
                 趋势图无内嵌 SVG、用药缺四要素、评价轻重词、单张内嵌
                 缩略图过大、影像图缺 alt 说明
    WARN 软提示: 跨机构涨跌措辞、异常无参考范围、指标缺来源、HTML 页首带版本号/底部数据来源说明、趋势点缺悬停标签、
                 多人档案无全家总览/成员切换、关注等级无排期声明、
                 云影像链接无隐私提醒、报告索引缺结论摘录/原件位置
退出码: 有 FAIL 为 1，否则 0。
"""
import argparse, re, sys
from datetime import date
from pathlib import Path

FAIL, WARN, PASS = [], [], []
def fail(rule, where, msg): FAIL.append(f"[{rule}] {where}: {msg}")
def warn(rule, where, msg): WARN.append(f"[{rule}] {where}: {msg}")

ID_RE = re.compile(r"\b\d{17}[\dXx]\b")
PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
EXT_RE = re.compile(r"""(?:src|href)\s*=\s*["']https?://|@import|url\(\s*["']?https?://|<link\b|<script\b[^>]*\bsrc""", re.I)
DATE_RE = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月|(\d{4})-(\d{1,2})(?:-\d{1,2})?")
DOSE_RE = re.compile(r"\d+(\.\d+)?\s*(mg|g|ml|ug|μg|片|粒|丸|支|单位)", re.I)
FREQ_RE = re.compile(r"每日|每天|每晚|每晨|每周|次/日|一日|隔日")
START_RE = re.compile(r"(约\s*)?\d{4}(-\d{1,2})?")
EVAL_WORDS = ["轻微异常", "不用担心", "问题不大", "建议停药", "可以减半", "不用吃药"]
TREND_WORDS = ["较去年下降", "较去年上升", "较去年升高", "较去年降低", "同比下降", "同比上升"]

def table_rows(text):
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("|") and line.endswith("|") and "---" not in line:
            yield [c.strip() for c in line.strip("|").split("|")], line

def table_rows_reset(text):
    """逐行产出表格行，非表格行产出 (None, line) 以便重置表状态。"""
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("|") and line.endswith("|") and "---" not in line:
            yield [c.strip() for c in line.strip("|").split("|")], line
        else:
            yield None, line

def parse_ym(cell):
    m = DATE_RE.search(cell)
    if not m: return None
    y = int(m.group(1) or m.group(3)); mo = int(m.group(2) or m.group(4))
    return (y, mo) if 1 <= mo <= 12 else None

def check_text(path, text, today):
    name = path.name
    if ID_RE.search(text): fail("R22", name, "疑似身份证号，档案默认不录证件号")
    if PHONE_RE.search(text): fail("R22", name, "疑似手机号，分享前必须脱敏")
    for w in EVAL_WORDS:
        if w in text: fail("R04/R13", name, f"出现评价/用药建议词「{w}」，只记录不评价")
    if "报告影像索引" in name or "结论摘录" in text:
        for cells, line in table_rows(text):
            joined = " ".join(cells)
            if "编号" in joined and "结论摘录" in joined:
                if "原件" not in joined:
                    warn("R24", name, "报告索引表头缺原件位置列，原件要找得到")
                continue
            if re.match(r"^[A-Za-z]-\d{4}-\d+", cells[0]) and len(cells) >= 6:
                if not cells[5]:
                    warn("R24", name, f"报告 {cells[0]} 缺结论摘录（须照抄原文）")
    is_followup_file = "随访" in name
    is_med_file = "用药" in name
    in_followup_table = in_med_table = False
    institutions = set(re.findall(r"([\u4e00-\u9fa5A-Za-z0-9]{2,12}(?:医院|体检中心|机构|门诊部))", text))
    if len(institutions) >= 2:
        for w in TREND_WORDS:
            if w in text:
                warn("R01", name, f"多机构并存却出现「{w}」，确认是同机构同方法对比")
    for cells, line in table_rows_reset(text):
        if cells is None:
            if line.startswith("#"):
                in_followup_table = in_med_table = False
            continue
        joined = " ".join(cells)
        if "建议复查时间" in joined or "截止日期" in joined or ("事项" in joined and "状态" in joined) or ("项目" in joined and "状态" in joined):
            in_followup_table = True; continue
        if "药名" in joined and "剂量" in joined:
            in_med_table = True; continue
        is_followup = is_followup_file or in_followup_table
        is_med = is_med_file or in_med_table
        if is_followup and ("已完成" in joined or "已复查" in joined) and "移入" not in joined and "只留" not in joined:
            # 表头/说明行豁免：含状态列名
            if "状态" not in joined:
                fail("R08", name, f"随访表残留完成项，应移入事件时间线: {line[:60]}")
        if is_followup and re.search(r"待约|待复查|待检查|待治疗|待就诊|待决策|进行中|未完成", joined):
            ym = None
            for c in cells:
                ym = parse_ym(c)
                if ym: break
            if ym and ym < (today.year, today.month) and "逾期" not in joined:
                fail("R07", name, f"随访已过建议时间 {ym[0]}-{ym[1]:02d} 未标逾期: {line[:60]}")
            if not ym and re.search(r"半年后|定期|择期", joined):
                fail("R06", name, f"随访时间未换算具体年月: {line[:60]}")
        if is_med and len(cells) >= 4 and "药名" not in joined and "成员" not in cells[0]:
            if not DOSE_RE.search(joined):
                fail("R11", name, f"用药行缺剂量: {line[:60]}")
            if not FREQ_RE.search(joined):
                fail("R11", name, f"用药行缺频次: {line[:60]}")
            if not START_RE.search(joined):
                fail("R11", name, f"用药行缺开始日期: {line[:60]}")
        if re.search(r"[↑↓]|异常", joined) and not re.search(r"\d+(\.\d+)?\s*[-–~]\s*\d|参考|≤|≥|<|>", joined):
            if "异常标记" not in joined and "异常项" not in joined:
                warn("R02", name, f"异常行未见参考范围: {line[:60]}")

CLOUD_RE = re.compile(r"<a\b[^>]*class\s*=\s*[\"'][^\"']*cloud-link[^\"']*[\"'][^>]*>", re.I)
IMG_RE = re.compile(r"<img\b[^>]*>", re.I)
DATA_IMG_RE = re.compile(r"data:image/[^;]+;base64,([A-Za-z0-9+/=]+)")

def check_html(path, text, today):
    name = path.name
    cloud_links = CLOUD_RE.findall(text)
    stripped = CLOUD_RE.sub("", text)
    if EXT_RE.search(stripped):
        fail("R20", name, "HTML 含外部引用（脚本/样式/字体/图片），必须单文件内嵌；云影像链接须带 class=\"cloud-link\"")
    if cloud_links and "云影像" not in text.replace("cloud-link", ""):
        warn("R26", name, "有云影像链接但未标注说明")
    if cloud_links and not re.search(r"云影像链接只存本地|不发公开|分享前.*移除.*链接", text):
        warn("R26", name, "云影像链接缺隐私提醒（只存本地、不发公开平台）")
    for m in DATA_IMG_RE.finditer(text):
        kb = len(m.group(1)) * 3 // 4 // 1024
        if kb > 300:
            fail("R25", name, f"单张内嵌缩略图约 {kb}KB 过大，压缩到 60KB 左右再嵌入")
        elif kb > 120:
            warn("R25", name, f"单张内嵌缩略图约 {kb}KB 偏大，建议 ≤60KB")
    for tag in IMG_RE.findall(text):
        if "alt=" not in tag:
            fail("R25", name, f"影像/报告图片缺 alt 说明: {tag[:60]}")
    if "趋势图" in text and "<svg" not in text:
        fail("R17", name, "有趋势图章节但无内嵌 SVG")
    if "影像与报告" in text and "结论摘录" not in text:
        warn("R24", name, "有影像与报告区但缺结论摘录（须照抄原文）")
    if "影像与报告" in text and "原件编号" not in text and "原件位置" not in text:
        warn("R24", name, "影像与报告区缺原件编号/位置，原件要找得到")
    members = len(re.findall(r"panel-|成员档案|示例父亲|示例母亲", text))
    if ("全家" in text or members >= 2) and "成员" in text:
        if "全家总览" not in text:
            warn("R27", name, "多人档案缺全家总览（打开先看谁的事先办）")
        if not re.search(r"membernav|成员切换|type\s*=\s*[\"']radio", text):
            warn("R27", name, "多人档案缺成员切换（页签或锚点导航）")
    if re.search(r"关注等级|风险等级|高风险|🔴|🟡|🟢", text) and not re.search(r"不代表病情轻重|只看随访紧迫度|排期工具", text):
        warn("R28", name, "有风险/关注等级但缺声明：只看随访紧迫度，不是医学风险评估")
    if re.search(r"v\d+\.\d+", text[:3000]):
        warn("R21", name, "HTML 页首带版本号，应删除只标更新日期")
    if "数据来源：" in text or 'class="foot"' in text:
        warn("R21", name, "HTML 底部有数据来源/说明，应删除")
    if "<svg" in text and "趋势" in text:
        pts = len(re.findall(r'class="pt"', text))
        tips = len(re.findall(r'class="tip"', text))
        if pts == 0 or tips < pts:
            warn("R18", name, "趋势图数据点缺悬停标签（鼠标移到点上应显示日期/数值）")
    if "color-scheme" not in text and "#FFFFFF" not in text.upper():
        warn("R20", name, "未见强制白底设置，深色模式可能看不清")
    if "panel" in text and "@media print" in text and "display:block!important" not in text.replace(" ", ""):
        warn("R29", name, "成员页签打印时未展开全部成员，打印会缺页")

def main():
    ap = argparse.ArgumentParser(description="家庭健康档案校验")
    ap.add_argument("path", help="档案文件夹或单个 .md/.html 文件")
    ap.add_argument("--today", help="逾期判断基准日 YYYY-MM-DD，默认今天")
    a = ap.parse_args()
    today = date.fromisoformat(a.today) if a.today else date.today()
    root = Path(a.path)
    if not root.exists():
        print(f"路径不存在: {root}"); return 2
    files = [root] if root.is_file() else sorted(
        p for p in root.rglob("*") if p.suffix.lower() in (".md", ".html", ".htm", ".txt"))
    if not files:
        print("未找到 .md/.html 文件"); return 2
    for p in files:
        text = p.read_text(encoding="utf-8", errors="replace")
        check_text(p, text, today)
        if p.suffix.lower() in (".html", ".htm"):
            check_html(p, text, today)
    print(f"校验 {len(files)} 个文件（基准日 {today}）")
    for x in FAIL: print("FAIL", x)
    for x in WARN: print("WARN", x)
    if not FAIL and not WARN:
        print("PASS 全部通过")
    elif not FAIL:
        print(f"PASS 硬门禁通过，WARN {len(WARN)} 条待确认")
    else:
        print(f"不通过：FAIL {len(FAIL)} 条（硬门禁，必须修正），WARN {len(WARN)} 条")
    return 1 if FAIL else 0

if __name__ == "__main__":
    sys.exit(main())
