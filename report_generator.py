from __future__ import annotations

import copy
import io
import math
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP
from pathlib import Path
from typing import Any

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docxtpl import DocxTemplate
from PIL import Image, ImageOps


ROOT = Path(__file__).resolve().parent
TEMPLATES_DIR = ROOT / "report_assets" / "templates"
PRESETS_SEED_DIR = ROOT / "report_assets" / "presets"

REPORT_TEMPLATES: dict[str, dict[str, Any]] = {
    "rent_comparison": {
        "code": "rent_comparison",
        "name": "房地产市场租金评估报告（比较法）",
        "value_type": "市场价值",
        "method_name": "比较法",
        "default_purpose": "为委托方确定房地产出租租金价格提供参考依据。",
        "template_file": "rent_comparison_template.docx",
    }
}

DEFAULT_ORG_CONFIG: dict[str, str] = {
    "org_name": "山东众信土地房地产评估测绘有限公司",
    "org_address": "济南市高新区工业南路59号中铁财智中心3号楼1603室",
    "org_credit_code": "913700007850161678",
    "org_grade": "贰级",
    "org_cert_no": "鲁评012039",
    "org_valid_from": "2025年08月20日",
    "org_valid_to": "2028年08月19日",
    "org_legal_rep": "李俊岭",
    "org_phone": "13518686876",
}

DEFAULT_SEED_APPRAISERS: list[dict[str, str]] = [
    {
        "name": "李俊岭",
        "reg_no": "3720040043",
        "seed_file": "appraiser_3720040043.jpg",
    },
    {
        "name": "刘新颖",
        "reg_no": "3720200164",
        "seed_file": "appraiser_3720200164.jpg",
    },
]

CN_DIGITS = {
    "0": "0",
    "1": "一",
    "2": "二",
    "3": "三",
    "4": "四",
    "5": "五",
    "6": "六",
    "7": "七",
    "8": "八",
    "9": "九",
}

CN_SECTION_NUMS = [
    "一",
    "二",
    "三",
    "四",
    "五",
    "六",
    "七",
    "八",
    "九",
    "十",
    "十一",
    "十二",
]


def _int_to_cn_under_100(num: int) -> str:
    ones = ["", "一", "二", "三", "四", "五", "六", "七", "八", "九"]
    if num <= 0:
        return "0"
    if num < 10:
        return ones[num]
    if num == 10:
        return "十"
    if num < 20:
        return "十" + ones[num % 10]
    tens_digit = num // 10
    rem_digit = num % 10
    return ones[tens_digit] + "十" + ones[rem_digit]


def parse_iso_date(value: str | None) -> date | None:
    text = (value or "").strip()
    if not text:
        return None
    text = text.replace("/", "-").replace(".", "-")
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", text)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def format_date_cn(value: str | None) -> str:
    dt = parse_iso_date(value)
    if not dt:
        return (value or "").strip()
    return f"{dt.year}年{dt.month}月{dt.day}日"


def format_date_upper(value: str | None) -> str:
    dt = parse_iso_date(value)
    if not dt:
        return (value or "").strip()
    year_cn = "".join(CN_DIGITS.get(ch, ch) for ch in str(dt.year))
    month_cn = _int_to_cn_under_100(dt.month)
    day_cn = _int_to_cn_under_100(dt.day)
    return f"{year_cn}年{month_cn}月{day_cn}日"


def format_work_period_cn(survey_date: str | None, issue_date: str | None) -> str:
    start = format_date_cn(survey_date)
    end = format_date_cn(issue_date)
    if start and end:
        return f"{start}至{end}"
    return start or end


def normalize_report_seq(seq: str | int | None) -> str:
    raw = str(seq if seq is not None else "").strip()
    if not raw:
        return "001"
    if raw.isdigit() and len(raw) < 3:
        return raw.zfill(3)
    return raw


def build_report_no(report_year: str | int | None, report_seq: str | int | None) -> str:
    year_str = str(report_year or datetime.now().year).strip()
    seq_str = normalize_report_seq(report_seq)
    return f"鲁众信房估字[{year_str}]第（{seq_str}）号"


def _to_decimal(val: Any, default: str = "0") -> Decimal:
    if val is None:
        return Decimal(default)
    text = str(val).strip().replace(",", "")
    if not text:
        return Decimal(default)
    try:
        return Decimal(text)
    except InvalidOperation:
        return Decimal(default)


def format_decimal_price(val: Decimal) -> str:
    quant4 = val.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    text = f"{quant4:.4f}"
    while text.endswith("0") and len(text.split(".")[1]) > 2:
        text = text[:-1]
    return text


def normalize_items_and_totals(
    raw_items: list[dict[str, Any]] | None,
    rounding_mode: str = "round",
) -> tuple[list[dict[str, Any]], str, str]:
    items = raw_items if isinstance(raw_items, list) else []
    normalized: list[dict[str, Any]] = []
    total_area = Decimal("0.00")
    total_rent = Decimal("0")

    round_rule = ROUND_CEILING if rounding_mode == "ceil" else ROUND_HALF_UP

    for idx, raw in enumerate(items, start=1):
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        cert_no = str(raw.get("cert_no") or "").strip() or "暂未办理产权证书"
        structure = str(raw.get("structure") or "钢混").strip() or "钢混"
        usage = str(raw.get("usage") or "商业").strip() or "商业"
        floors = str(raw.get("floors") or "").strip()
        remark = str(raw.get("remark") or "").strip()
        interior_note = str(raw.get("interior_note") or "").strip()

        area_dec = _to_decimal(raw.get("area"), "0").quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        price_dec = _to_decimal(raw.get("unit_price"), "0")

        manual_rent_raw = str(raw.get("annual_rent") if raw.get("annual_rent") is not None else "").strip()
        use_manual = bool(raw.get("manual_rent")) and manual_rent_raw != ""
        if use_manual:
            rent_dec = _to_decimal(manual_rent_raw, "0")
        elif manual_rent_raw != "" and raw.get("annual_rent_locked"):
            rent_dec = _to_decimal(manual_rent_raw, "0")
        elif manual_rent_raw != "" and area_dec == Decimal("0.00") and price_dec == Decimal("0"):
            rent_dec = _to_decimal(manual_rent_raw, "0")
        else:
            calc_rent = area_dec * price_dec * Decimal("365")
            if manual_rent_raw != "":
                # Respect explicit integer/decimal entered by user if it differs from blank
                entered_dec = _to_decimal(manual_rent_raw, "0")
                auto_round = calc_rent.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
                auto_ceil = calc_rent.quantize(Decimal("1"), rounding=ROUND_CEILING)
                if entered_dec not in (auto_round, auto_ceil) and entered_dec > 0:
                    rent_dec = entered_dec
                else:
                    rent_dec = calc_rent.quantize(Decimal("1"), rounding=round_rule)
            else:
                rent_dec = calc_rent.quantize(Decimal("1"), rounding=round_rule)

        total_area += area_dec
        total_rent += rent_dec

        if rent_dec == rent_dec.to_integral_value():
            rent_fmt = str(int(rent_dec))
        else:
            rent_fmt = f"{rent_dec:.2f}"

        normalized.append(
            {
                "seq": idx,
                "name": name,
                "cert_no": cert_no,
                "structure": structure,
                "usage": usage,
                "floors": floors,
                "area": float(area_dec),
                "area_fmt": f"{area_dec:.2f}",
                "unit_price": float(price_dec),
                "unit_price_fmt": format_decimal_price(price_dec),
                "annual_rent": int(rent_dec) if rent_dec == rent_dec.to_integral_value() else float(rent_dec),
                "annual_rent_fmt": rent_fmt,
                "interior_note": interior_note,
                "remark": remark,
            }
        )

    total_area_fmt = f"{total_area:.2f}"
    if total_rent == total_rent.to_integral_value():
        total_rent_fmt = str(int(total_rent))
    else:
        total_rent_fmt = f"{total_rent:.2f}"

    return normalized, total_area_fmt, total_rent_fmt


def generate_default_descriptions(payload: dict[str, Any]) -> dict[str, str]:
    location_brief = str(payload.get("location_brief") or "估价对象所在区域").strip()
    build_year = str(payload.get("build_year") or "2015").strip()
    property_attr = str(payload.get("property_attr") or "小区配套商业").strip()
    land_mode = str(payload.get("land_mode") or "出让").strip()
    land_usage = str(payload.get("land_usage") or "商服用地").strip()

    items, _, _ = normalize_items_and_totals(payload.get("items") or [])
    item_names = [it["name"] for it in items if it.get("name")]
    items_clause = "、".join(item_names) if item_names else location_brief

    if property_attr == "独立临街商业":
        loc_p2 = (
            "估价对象属于临街商业用房，具备独立对外展示面与商业出入口。所在区域商住氛围较为成熟，"
            "周边分布有居民社区、餐饮零售、金融网点及日常便民服务设施，有一定自然客流与商业集聚度。"
            "估价对象宗地地势平坦，地质条件稳定，无不良地质现象。"
        )
        loc_p3 = (
            "交通方面，估价对象紧邻区域主要道路，路网通达度较好，机动车及行人到达较为便利，"
            "公共交通站点及周边临时停车条件可基本满足日常商业经营需要，具体以估价人员现场查勘实际状况为准。"
        )
    elif property_attr == "办公用房":
        loc_p2 = (
            "估价对象属于商务办公用房，所在区域分布有写字楼、企事业单位、商业配套及金融服务网点，"
            "办公与商务氛围较为稳定。估价对象宗地地势平坦，地质条件稳定，无不良地质现象。"
        )
        loc_p3 = (
            "交通方面，估价对象周边城市道路网络较为完善，车辆对外通行及公共交通换乘条件较好，"
            "楼宇出入口及垂直交通设施可满足日常办公通行需求，具体以估价人员现场查勘实际状况为准。"
        )
    else:
        loc_p2 = (
            "估价对象物业性质为住宅小区配套商业用房，所在区域以居民住宅小区为主，"
            "周边分布有餐饮酒店、金融网点及日常商业配套，区域商业集聚程度一般，自然客流量有限。"
            "估价对象宗地地势平坦，地质条件稳定，无不良地质现象。"
        )
        loc_p3 = (
            "交通方面，估价对象周边区域道路网络较为完善，车辆对外通行条件较好；但受小区配套商业布局限制，"
            "部分房屋的对外展示面、步行可达性及客流导入能力较为一般。公共交通站点分布及停车泊位供给情况，"
            "以估价人员现场查勘实际状况为准。"
        )

    desc_location = "\n".join(
        [
            f"估价对象坐落于{location_brief}，具体包括：{items_clause}。",
            loc_p2,
            loc_p3,
        ]
    )

    structures = sorted({it["structure"] for it in items if it.get("structure")}) or ["钢混"]
    usages = sorted({it["usage"] for it in items if it.get("usage")}) or ["商业"]
    struct_label = "钢筋混凝土结构" if structures == ["钢混"] else "、".join(structures)
    usage_label = "、".join(usages)
    year_clause = f"建成于{build_year}年，" if build_year else ""

    basic_lines = [
        f"根据委托方提供的权属资料及估价人员现场查勘，估价对象所在建筑物{year_clause}建筑结构为{struct_label}，房屋规划用途为{usage_label}。具体状况如下："
    ]
    for idx, it in enumerate(items, start=1):
        cert_text = it["cert_no"]
        if "未办" in cert_text or "无" in cert_text:
            cert_clause = "该房产暂未办理不动产权属证书"
        else:
            cert_clause = f"产权证书编号为{cert_text}"
        floor_text = it["floors"]
        if "/" in floor_text:
            cur_f, tot_f = floor_text.split("/", 1)
            floor_clause = f"房屋所在层数为第{cur_f}层，建筑物总层数为{tot_f}层"
        elif floor_text:
            floor_clause = f"房屋所在层数为{floor_text}层"
        else:
            floor_clause = "房屋楼层以现场查勘为准"
        note_clause = it["interior_note"] or "室内空间布局规整，装修及设施设备维护状况以现场查勘现状为准"
        basic_lines.append(
            f"（{idx}）{it['name']}：{cert_clause}，{floor_clause}，建筑面积{it['area_fmt']}平方米。{note_clause}。"
        )
    desc_physical_basic = "\n".join(basic_lines)

    desc_physical_maint = (
        "经现场查勘，估价对象所在建筑物主体结构完整、安全稳固，未发现结构性破损、倾斜、沉降裂缝或其他影响结构安全的异常现象，"
        "建筑整体完损等级较高，成新状况较好，可满足正常使用及日常经营的安全要求。"
    )

    desc_physical_facility = (
        "估价对象所在区域市政基础设施配套齐全，已实现给水、排水、通电、通讯、通路等基础设施通达，"
        "能够充分满足日常经营使用的基本需求。周边公共服务设施及生活配套较为完善，可为估价对象的经营利用提供必要的配套支撑。"
    )

    desc_rights = (
        f"根据委托方提供的相关资料，估价对象所占用土地的土地使用权取得方式为{land_mode}，土地用途为{land_usage}。"
        "据查勘了解，估价对象不存在权属争议、查封、抵押等他项权利限制情况。"
    )

    if len(items) > 1:
        desc_summary = (
            "综合区位、实物及权益状况分析，估价对象整体权属清晰、主体结构安全、市政基础配套完善；"
            "各处房产因所在楼层、临街展示面、室内装饰装修程度及人员通行便利度存在一定差异，"
            "其商业适用性与市场租赁价值呈现相应的合理梯度差异。"
        )
    else:
        desc_summary = (
            "综合区位、实物及权益状况分析，估价对象主体结构安全稳固，区域市政基础设施与生活商业配套较为完善，"
            "整体使用条件及市场租赁适用性符合所在区域同类物业的一般市场水平。"
        )

    return {
        "desc_location": desc_location,
        "desc_physical_basic": desc_physical_basic,
        "desc_physical_maint": desc_physical_maint,
        "desc_physical_facility": desc_physical_facility,
        "desc_rights": desc_rights,
        "desc_summary": desc_summary,
    }


def _split_lines(value: Any, fallback: str = "") -> list[str]:
    text = str(value if value is not None else fallback)
    lines = [line.strip() for line in text.replace("\r\n", "\n").split("\n") if line.strip()]
    return lines or ([fallback] if fallback else ["—"])


def compress_image_bytes(
    image_path: Path,
    max_long_edge: int = 1600,
    jpeg_quality: int = 84,
) -> tuple[bytes, int, int]:
    with Image.open(image_path) as raw_img:
        img = ImageOps.exif_transpose(raw_img)
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            rgba = img.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[3])
            img = bg
        elif img.mode != "RGB":
            img = img.convert("RGB")

        width, height = img.size
        long_edge = max(width, height)
        if long_edge > max_long_edge and long_edge > 0:
            scale = max_long_edge / float(long_edge)
            width = max(1, int(round(width * scale)))
            height = max(1, int(round(height * scale)))
            img = img.resize((width, height), Image.Resampling.LANCZOS)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
        return buf.getvalue(), width, height


def normalize_uploaded_image(
    raw_bytes: bytes,
    max_long_edge: int = 1800,
    jpeg_quality: int = 85,
) -> bytes:
    with Image.open(io.BytesIO(raw_bytes)) as raw_img:
        img = ImageOps.exif_transpose(raw_img)
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            rgba = img.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[3])
            img = bg
        elif img.mode != "RGB":
            img = img.convert("RGB")

        width, height = img.size
        long_edge = max(width, height)
        if long_edge > max_long_edge and long_edge > 0:
            scale = max_long_edge / float(long_edge)
            width = max(1, int(round(width * scale)))
            height = max(1, int(round(height * scale)))
            img = img.resize((width, height), Image.Resampling.LANCZOS)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
        return buf.getvalue()


def _fit_dimensions_cm(
    px_width: int,
    px_height: int,
    max_w_cm: float,
    max_h_cm: float,
) -> tuple[Cm, Cm]:
    if px_width <= 0 or px_height <= 0:
        return Cm(max_w_cm), Cm(max_h_cm * 0.75)
    aspect = px_width / float(px_height)
    w_cm = max_w_cm
    h_cm = w_cm / aspect
    if h_cm > max_h_cm:
        h_cm = max_h_cm
        w_cm = h_cm * aspect
    return Cm(round(w_cm, 2)), Cm(round(h_cm, 2))


def _set_run_heiti_h2(run: docx.text.run.Run, size_pt: float = 15, bold: bool = True) -> None:
    run.font.name = "Times New Roman"
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    r_pr = run._r.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)
    r_fonts.set(qn("w:ascii"), "Times New Roman")
    r_fonts.set(qn("w:hAnsi"), "Times New Roman")
    r_fonts.set(qn("w:eastAsia"), "黑体")
    r_fonts.set(qn("w:cs"), "Times New Roman")


def _clear_first_line_indent(paragraph: docx.text.paragraph.Paragraph) -> None:
    paragraph.paragraph_format.left_indent = Pt(0)
    paragraph.paragraph_format.first_line_indent = Pt(0)
    p_pr = paragraph._p.get_or_add_pPr()
    ind = p_pr.find(qn("w:ind"))
    if ind is None:
        ind = OxmlElement("w:ind")
        p_pr.append(ind)
    ind.set(qn("w:firstLineChars"), "0")
    ind.set(qn("w:firstLine"), "0")


def _insert_paragraph_before(anchor_p: docx.text.paragraph.Paragraph) -> docx.text.paragraph.Paragraph:
    new_p_oxml = OxmlElement("w:p")
    anchor_p._p.addprevious(new_p_oxml)
    return docx.text.paragraph.Paragraph(new_p_oxml, anchor_p._parent)


def _populate_photo_grid_tables(
    doc: docx.document.Document,
    site_photo_paths: list[Path],
) -> None:
    photo_heading_p = None
    for p in doc.paragraphs:
        if "估价对象实地查勘情况和相关照片" in p.text and "、" in p.text and "；" not in p.text:
            if not p.style.name.startswith("toc"):
                photo_heading_p = p
                break

    if not doc.tables:
        return

    proto_table = None
    if photo_heading_p is not None:
        nxt = photo_heading_p._p.getnext()
        while nxt is not None:
            if nxt.tag.endswith("}tbl"):
                proto_table = docx.table.Table(nxt, doc)
                break
            nxt = nxt.getnext()
    if proto_table is None:
        proto_table = doc.tables[-1]

    if not site_photo_paths:
        if photo_heading_p is not None:
            photo_heading_p._p.getparent().remove(photo_heading_p._p)
        proto_table._tbl.getparent().remove(proto_table._tbl)
        return

    if photo_heading_p is not None:
        photo_heading_p.paragraph_format.page_break_before = True

    chunks = [site_photo_paths[i : i + 4] for i in range(0, len(site_photo_paths), 4)]
    proto_tbl_xml = copy.deepcopy(proto_table._tbl)

    target_tables: list[docx.table.Table] = [proto_table]
    last_node = proto_table._tbl
    for chunk_idx in range(1, len(chunks)):
        spacer_p = OxmlElement("w:p")
        p_pr = OxmlElement("w:pPr")
        page_br = OxmlElement("w:pageBreakBefore")
        p_pr.append(page_br)
        spacer_p.append(p_pr)
        last_node.addnext(spacer_p)
        cloned_tbl = copy.deepcopy(proto_tbl_xml)
        spacer_p.addnext(cloned_tbl)
        last_node = cloned_tbl
        target_tables.append(docx.table.Table(cloned_tbl, doc))

    for tbl, chunk in zip(target_tables, chunks):
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        if len(chunk) <= 2 and len(tbl.rows) >= 2:
            tbl._tbl.remove(tbl.rows[1]._tr)

        slots = []
        for row in tbl.rows:
            for cell in row.cells:
                slots.append(cell)

        for slot_idx, cell in enumerate(slots):
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            for p in list(cell.paragraphs)[1:]:
                p._p.getparent().remove(p._p)
            p0 = cell.paragraphs[0]
            p0.text = ""
            p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _clear_first_line_indent(p0)
            p0.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
            p0.paragraph_format.space_before = Pt(3)
            p0.paragraph_format.space_after = Pt(3)

            if slot_idx < len(chunk):
                img_bytes, px_w, px_h = compress_image_bytes(
                    chunk[slot_idx],
                    max_long_edge=1400,
                    jpeg_quality=82,
                )
                w_cm, h_cm = _fit_dimensions_cm(px_w, px_h, max_w_cm=7.35, max_h_cm=9.2)
                run = p0.add_run()
                run.add_picture(io.BytesIO(img_bytes), width=w_cm, height=h_cm)


def _populate_appendix_sections(
    doc: docx.document.Document,
    non_photo_sections: list[dict[str, Any]],
    start_section_index: int,
) -> None:
    anchor_p = None
    for p in doc.paragraphs:
        if "[[APPENDIX_ATTACHMENTS_ANCHOR]]" in p.text:
            anchor_p = p
            break
    if anchor_p is None:
        return

    h2_style = doc.styles["Heading 2"] if "Heading 2" in doc.styles else None

    for offset, sec in enumerate(non_photo_sections):
        sec_num_idx = start_section_index + offset
        cn_num = CN_SECTION_NUMS[sec_num_idx] if sec_num_idx < len(CN_SECTION_NUMS) else str(sec_num_idx + 1)
        heading_text = f"{cn_num}、{sec['body_title']}"

        hp = _insert_paragraph_before(anchor_p)
        if h2_style is not None:
            hp.style = h2_style
        hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
        _clear_first_line_indent(hp)
        hp.paragraph_format.space_before = Pt(6)
        hp.paragraph_format.space_after = Pt(8)
        hp.paragraph_format.page_break_before = True
        hp.paragraph_format.keep_with_next = True
        h_run = hp.add_run(heading_text)
        _set_run_heiti_h2(h_run, size_pt=15, bold=True)

        image_paths: list[Path] = sec.get("paths") or []
        for img_path in image_paths:
            if not img_path.exists():
                continue
            img_bytes, px_w, px_h = compress_image_bytes(
                img_path,
                max_long_edge=1650,
                jpeg_quality=84,
            )
            # Landscape certificates fit 2 per page cleanly; portrait scans fit 1 full A4 page
            if px_w >= px_h:
                w_cm, h_cm = _fit_dimensions_cm(px_w, px_h, max_w_cm=15.2, max_h_cm=9.9)
            else:
                w_cm, h_cm = _fit_dimensions_cm(px_w, px_h, max_w_cm=15.2, max_h_cm=20.6)

            ip = _insert_paragraph_before(anchor_p)
            ip.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _clear_first_line_indent(ip)
            ip.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
            ip.paragraph_format.space_before = Pt(4)
            ip.paragraph_format.space_after = Pt(6)
            i_run = ip.add_run()
            i_run.add_picture(io.BytesIO(img_bytes), width=w_cm, height=h_cm)

    anchor_p._p.getparent().remove(anchor_p._p)


def render_appraisal_report_docx(
    report_data: dict[str, Any],
    org_config: dict[str, Any],
    selected_appraisers: list[dict[str, Any]],
    resolved_attachments: dict[str, list[Path]],
) -> bytes:
    template_type = str(report_data.get("template_type") or "rent_comparison").strip()
    tpl_meta = REPORT_TEMPLATES.get(template_type) or REPORT_TEMPLATES["rent_comparison"]
    tpl_path = TEMPLATES_DIR / tpl_meta["template_file"]
    if not tpl_path.exists():
        raise FileNotFoundError(f"报告母版文件不存在: {tpl_path}")

    org = {**DEFAULT_ORG_CONFIG}
    for k, v in (org_config or {}).items():
        if v is not None and str(v).strip():
            org[k] = str(v).strip()

    report_year = str(report_data.get("report_year") or datetime.now().year).strip()
    report_seq = normalize_report_seq(report_data.get("report_seq"))
    report_no = str(report_data.get("report_no") or "").strip() or build_report_no(report_year, report_seq)

    rounding_mode = str(report_data.get("rounding_mode") or "round").strip()
    items, total_area_fmt, total_rent_fmt = normalize_items_and_totals(
        report_data.get("items") or [],
        rounding_mode=rounding_mode,
    )

    survey_date = str(report_data.get("survey_date") or "").strip()
    issue_date = str(report_data.get("issue_date") or "").strip()
    survey_date_cn = format_date_cn(survey_date)
    issue_date_cn = format_date_cn(issue_date)
    issue_date_upper = format_date_upper(issue_date)
    work_period_cn = format_work_period_cn(survey_date, issue_date)

    appraisers_list = []
    for ap in selected_appraisers or []:
        ap_name = str(ap.get("name") or "").strip()
        ap_reg = str(ap.get("reg_no") or "").strip()
        if ap_name:
            appraisers_list.append({"name": ap_name, "reg_no": ap_reg})
    appraisers_inline = "".join(
        f"{ap['name']}（{ap['reg_no']}）" if ap["reg_no"] else ap["name"]
        for ap in appraisers_list
    )

    descriptions = report_data.get("descriptions")
    if not isinstance(descriptions, dict):
        descriptions = {}
    defaults = generate_default_descriptions(report_data)

    site_photos = [p for p in (resolved_attachments.get("site_photos") or []) if p.exists()]
    client_license = [p for p in (resolved_attachments.get("client_license") or []) if p.exists()]
    property_certs = [p for p in (resolved_attachments.get("property_certs") or []) if p.exists()]
    purchase_contracts = [p for p in (resolved_attachments.get("purchase_contracts") or []) if p.exists()]
    org_license = [p for p in (resolved_attachments.get("org_license") or []) if p.exists()]
    org_qualification = [p for p in (resolved_attachments.get("org_qualification") or []) if p.exists()]
    appraiser_certs = [p for p in (resolved_attachments.get("appraiser_certs") or []) if p.exists()]

    # Build dynamic client basis lines for Section 8 (三)
    client_basis_items = ["估价委托书"]
    if client_license:
        client_basis_items.append("委托方营业执照副本复印件")
    has_cert_item = any("未办" not in it["cert_no"] and bool(it["cert_no"]) for it in items)
    if property_certs or has_cert_item:
        client_basis_items.append("不动产权证书复印件")
    if purchase_contracts:
        client_basis_items.append("商品房买卖合同复印件")

    client_basis_lines = []
    for idx, title in enumerate(client_basis_items, start=1):
        punct = "。" if idx == len(client_basis_items) else "；"
        client_basis_lines.append(f"{idx}. {title}{punct}")

    # Build dynamic appendix sections (synchronized across TOC, Part 4 list, and Part 4 body)
    appendix_sections: list[dict[str, Any]] = []
    if site_photos:
        appendix_sections.append(
            {
                "key": "site_photos",
                "toc_title": "估价对象实地查勘情况和相关照片",
                "list_title": "估价对象实地查勘情况和相关照片；",
                "body_title": "估价对象实地查勘情况和相关照片",
                "paths": site_photos,
            }
        )
    if client_license:
        appendix_sections.append(
            {
                "key": "client_license",
                "toc_title": "委托方营业执照副本复印件",
                "list_title": "委托方营业执照副本复印件；",
                "body_title": "委托方营业执照副本复印件",
                "paths": client_license,
            }
        )
    if property_certs:
        appendix_sections.append(
            {
                "key": "property_certs",
                "toc_title": "不动产权证书复印件",
                "list_title": "不动产权证书复印件；",
                "body_title": "不动产权证书复印件",
                "paths": property_certs,
            }
        )
    if purchase_contracts:
        appendix_sections.append(
            {
                "key": "purchase_contracts",
                "toc_title": "商品房买卖合同复印件",
                "list_title": "商品房买卖合同主要页复印件；",
                "body_title": "商品房买卖合同主要页复印件",
                "paths": purchase_contracts,
            }
        )
    if org_license:
        appendix_sections.append(
            {
                "key": "org_license",
                "toc_title": "估价机构企业法人营业执照复印件",
                "list_title": "估价机构企业法人营业执照复印件；",
                "body_title": "估价机构企业法人营业执照复印件",
                "paths": org_license,
            }
        )
    if org_qualification:
        appendix_sections.append(
            {
                "key": "org_qualification",
                "toc_title": "估价机构资格证书复印件",
                "list_title": "估价机构资格证书复印件；",
                "body_title": "估价机构资格证书复印件",
                "paths": org_qualification,
            }
        )
    if appraiser_certs:
        appendix_sections.append(
            {
                "key": "appraiser_certs",
                "toc_title": "估价机构房地产估价师资格证书复印件",
                "list_title": "估价机构房地产估价师资格证书复印件。",
                "body_title": "估价机构房地产估价师资格证书复印件",
                "paths": appraiser_certs,
            }
        )

    toc_appendix_lines = [
        f"{CN_SECTION_NUMS[idx] if idx < len(CN_SECTION_NUMS) else idx + 1}、{sec['toc_title']}"
        for idx, sec in enumerate(appendix_sections)
    ] or ["一、估价机构及注册房地产估价师资格证书复印件"]

    part4_list_lines = []
    for idx, sec in enumerate(appendix_sections, start=1):
        clean_title = sec["list_title"].rstrip("；。")
        punct = "。" if idx == len(appendix_sections) else "；"
        part4_list_lines.append(f"{idx}. {clean_title}{punct}")
    if not part4_list_lines:
        part4_list_lines = ["1. 估价机构及注册房地产估价师资格证书复印件。"]

    purpose_text = str(report_data.get("purpose") or tpl_meta["default_purpose"]).strip()
    if purpose_text and not purpose_text.endswith("。"):
        purpose_text = purpose_text + "。"

    context: dict[str, Any] = {
        **org,
        "report_no": report_no,
        "project_name": str(report_data.get("project_name") or "").strip(),
        "client_name": str(report_data.get("client_name") or "").strip(),
        "location_brief": str(report_data.get("location_brief") or "").strip(),
        "purpose": purpose_text,
        "value_type": str(report_data.get("value_type") or tpl_meta["value_type"]).strip(),
        "method_name": str(report_data.get("method_name") or tpl_meta["method_name"]).strip(),
        "survey_date_cn": survey_date_cn,
        "issue_date_cn": issue_date_cn,
        "issue_date_upper": issue_date_upper,
        "work_period_cn": work_period_cn,
        "appraisers_inline": appraisers_inline,
        "appraisers": appraisers_list,
        "items": items,
        "total_area": total_area_fmt,
        "total_rent": total_rent_fmt,
        "toc_appendix_lines": toc_appendix_lines,
        "client_basis_lines": client_basis_lines,
        "part4_list_lines": part4_list_lines,
        "desc_location_lines": _split_lines(
            descriptions.get("desc_location"), defaults["desc_location"]
        ),
        "desc_physical_basic_lines": _split_lines(
            descriptions.get("desc_physical_basic"), defaults["desc_physical_basic"]
        ),
        "desc_physical_maint_lines": _split_lines(
            descriptions.get("desc_physical_maint"), defaults["desc_physical_maint"]
        ),
        "desc_physical_facility_lines": _split_lines(
            descriptions.get("desc_physical_facility"), defaults["desc_physical_facility"]
        ),
        "desc_rights_lines": _split_lines(
            descriptions.get("desc_rights"), defaults["desc_rights"]
        ),
        "desc_summary_lines": _split_lines(
            descriptions.get("desc_summary"), defaults["desc_summary"]
        ),
    }

    tpl = DocxTemplate(str(tpl_path))
    tpl.render(context)
    rendered_buf = io.BytesIO()
    tpl.save(rendered_buf)

    rendered_buf.seek(0)
    doc = docx.Document(rendered_buf)

    _populate_photo_grid_tables(doc, site_photos)

    non_photo_sections = [s for s in appendix_sections if s["key"] != "site_photos"]
    start_idx = 1 if site_photos else 0
    _populate_appendix_sections(doc, non_photo_sections, start_section_index=start_idx)

    # Ensure pre-rendered TOC appendix lines also display clean dot-leader tab stops before manual field update
    est_page = 13
    sec_page_deltas = [max(1, math.ceil(len(s.get("paths") or []) / (4 if s["key"] == "site_photos" else 2))) for s in appendix_sections]
    app_toc_idx = 0
    for p in doc.paragraphs:
        if p.style and p.style.name.lower() == "toc 2" and not p._p.xpath(".//w:tab"):
            r_tab = p.add_run()
            r_tab.add_tab()
            r_pg = p.add_run(str(est_page))
            r_pg.font.name = "Times New Roman"
            r_pg.font.size = Pt(12)
            delta = sec_page_deltas[app_toc_idx] if app_toc_idx < len(sec_page_deltas) else 1
            est_page += delta
            app_toc_idx += 1

    final_buf = io.BytesIO()
    doc.save(final_buf)
    return final_buf.getvalue()
