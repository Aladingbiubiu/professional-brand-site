from __future__ import annotations

import hashlib
import io
import json
import mimetypes
import re
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from html import escape as html_escape
from pathlib import Path
from urllib.parse import urlparse

try:
    from PIL import Image
except ImportError:
    Image = None


DEFAULT_WX_OA_APPID = "wx49151001a12b381a"
DEFAULT_WX_OA_AUTHOR = "山东众信"
DEFAULT_WX_OA_COVER = "assets/share-cover.jpg"
DEFAULT_OA_QR_PATH = "assets/wechat-official-account-qr.jpg"
FOOTER_MARKER = "data-zx-brand-footer=\"1\""

WX_ERROR_HINTS: dict[int, str] = {
    40001: "微信接口凭证已过期或无效，系统将自动刷新重试；如持续出现请核对 AppSecret",
    40013: "服务号 AppID 无效，请在「公众号同步配置」中核对",
    40125: "服务号 AppSecret 不正确，请在服务号后台重新核对并保存",
    40164: "服务器公网 IP 未加入公众号白名单，请登录服务号后台【设置与开发 → 基本配置 → IP白名单】添加 124.222.51.198",
    45009: "今日接口调用次数已达上限，请明日再试",
    48001: "当前公众号未获得该接口权限，请确认服务号已完成微信认证",
    45002: "文章正文内容超过微信字数限制，请精简后重试",
    45003: "文章标题超过微信长度限制（最多 64 字）",
    45004: "文章摘要超过微信长度限制（最多 120 字）",
    40007: "封面素材 media_id 无效，请重新同步",
    53503: "该草稿已被发布或删除，请重新推送为新草稿",
}

TEMPLATE_CATALOG = [
    {
        "id": "auction_blue",
        "name": "商务蓝白 · 标准拍卖公告",
        "desc": "顶部深蓝众信横幅 + 居中公告文号框 + 蓝色胶囊小标题（拍卖标的 / 现场展示 / 竞买登记 / 联系方式）",
        "category": "auction",
        "accent": "#0b3b8c",
    },
    {
        "id": "property_gold",
        "name": "暖金雅致 · 房产/车辆实景推介",
        "desc": "暖金双线装饰边框 + 金色胶囊小标题 + 实景大图展示区，适合房产、车辆及大宗标的推介",
        "category": "auction",
        "accent": "#c68b2c",
    },
    {
        "id": "promo_red",
        "name": "红金大气 · 招商合作/品牌推文",
        "desc": "红金配色标题头 + 暖色引言卡 + 红金胶囊小标题，适合招商推介、合作招募与品牌宣传",
        "category": "investment",
        "accent": "#b81d24",
    },
]

_TOKEN_CACHE: dict[str, tuple[str, float]] = {}
_IMG_URL_CACHE: dict[str, str] = {}


def invalidate_wechat_token_cache() -> None:
    _TOKEN_CACHE.clear()


def _format_cn_date(date_str: str) -> str:
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", (date_str or "").strip())
    if m:
        return f"{int(m.group(1))}年{int(m.group(2))}月{int(m.group(3))}日"
    now = datetime.now()
    return f"{now.year}年{now.month}月{now.day}日"


def _strip_html(html_text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html_text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _lines_to_paragraphs(raw: str, p_style: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    if re.search(r"<\/?(p|div|section|table|ul|ol|img|h[1-6])\b", text, re.I):
        return text
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return "".join(f'<p style="{p_style}">{html_escape(line)}</p>' for line in lines)


def _render_images_block(images: list[str], border_color: str = "#e2e8f2") -> str:
    if not images:
        return ""
    parts = []
    for src in images:
        clean = (src or "").strip()
        if not clean:
            continue
        parts.append(
            f'<p style="margin:12px 0;text-align:center;">'
            f'<img src="{html_escape(clean)}" alt="标的实景图" '
            f'style="display:block;width:100%;max-width:100%;height:auto;border-radius:6px;border:1px solid {border_color};" />'
            f"</p>"
        )
    return "".join(parts)


def build_brand_footer_html(
    oa_qr_path: str = DEFAULT_OA_QR_PATH,
    mp_qr_path: str = "",
) -> str:
    qr_cells = []
    if oa_qr_path:
        qr_cells.append(
            '<td style="text-align:center;padding:8px 12px;vertical-align:top;">'
            f'<img src="{html_escape(oa_qr_path)}" alt="山东众信服务号二维码" '
            'style="display:block;width:128px;height:128px;margin:0 auto 8px;border:1px solid #dce4f0;border-radius:6px;background:#ffffff;padding:4px;" />'
            '<p style="margin:0;font-size:12px;color:#08215d;font-weight:700;">扫码关注服务号</p>'
            '<p style="margin:2px 0 0;font-size:11px;color:#66758c;">第一时间获取拍卖公告</p>'
            "</td>"
        )
    if mp_qr_path:
        qr_cells.append(
            '<td style="text-align:center;padding:8px 12px;vertical-align:top;">'
            f'<img src="{html_escape(mp_qr_path)}" alt="山东众信小程序码" '
            'style="display:block;width:128px;height:128px;margin:0 auto 8px;border:1px solid #dce4f0;border-radius:6px;background:#ffffff;padding:4px;" />'
            '<p style="margin:0;font-size:12px;color:#08215d;font-weight:700;">微信扫小程序码</p>'
            '<p style="margin:2px 0 0;font-size:11px;color:#66758c;">下载竞买文件 · 在线报名</p>'
            "</td>"
        )
    qr_table = ""
    if qr_cells:
        qr_table = (
            '<table style="width:100%;border-collapse:collapse;margin:14px 0 10px;">'
            f'<tr>{"".join(qr_cells)}</tr>'
            "</table>"
        )

    return (
        f'<section {FOOTER_MARKER} style="margin:24px 0 8px;padding:18px 16px;background:#f5f8fe;'
        'border:1px solid #d7e2f4;border-top:4px solid #08215d;border-radius:8px;">'
        '<p style="margin:0 0 4px;text-align:center;font-size:15px;font-weight:700;color:#08215d;">'
        "山东众信土地房地产评估测绘有限公司"
        "</p>"
        '<p style="margin:0 0 6px;text-align:center;font-size:15px;font-weight:700;color:#08215d;">'
        "山东众信价格评估拍卖有限公司"
        "</p>"
        '<p style="margin:0 0 10px;text-align:center;font-size:12px;color:#b4822e;letter-spacing:1px;">'
        "价格公正 · 评估专业 · 拍卖规范 · 服务诚信"
        "</p>"
        f"{qr_table}"
        '<section style="margin-top:10px;padding-top:10px;border-top:1px dashed #c8d6ec;'
        'text-align:center;font-size:12px;line-height:1.85;color:#4a5a73;">'
        '<p style="margin:0;">咨询热线：<strong style="color:#08215d;">15963107578</strong> ｜ 官网：<strong style="color:#08215d;">zhongxinpm.cn</strong></p>'
        '<p style="margin:0;">价格拍卖邮箱：zxpgpm@163.com ｜ 房地产评估邮箱：sdtaxtzx@163.com</p>'
        '<p style="margin:0;">办公地址：济南市历下区经十路11111号</p>'
        "</section>"
        "</section>"
    )


def _split_markdown_sections(raw_text: str) -> list[tuple[str, str]]:
    """Split optional `## 小标题` blocks from plain text into (heading, body) pairs."""
    lines = (raw_text or "").splitlines()
    sections: list[tuple[str, str]] = []
    cur_title = ""
    cur_lines: list[str] = []
    for line in lines:
        s = line.strip()
        if s.startswith("##"):
            if cur_title or cur_lines:
                sections.append((cur_title, "\n".join(cur_lines).strip()))
            cur_title = s.lstrip("#").strip()
            cur_lines = []
        else:
            cur_lines.append(line)
    if cur_title or cur_lines:
        sections.append((cur_title, "\n".join(cur_lines).strip()))
    return [(t, b) for t, b in sections if t or b]


def render_template_html(
    template_id: str,
    title: str = "",
    summary: str = "",
    body_text: str = "",
    images: list[str] | None = None,
    meta: dict | None = None,
    published_at: str = "",
    include_footer: bool = True,
    oa_qr_path: str = DEFAULT_OA_QR_PATH,
    mp_qr_path: str = "",
) -> str:
    """Render an inline-styled WeChat-compatible HTML article from a template."""
    tpl = template_id if template_id in {"auction_blue", "property_gold", "promo_red"} else "auction_blue"
    meta = meta or {}
    images = images or []
    cn_date = _format_cn_date(published_at)
    doc_no = (meta.get("doc_no") or "").strip()
    auction_time = (meta.get("auction_time") or "").strip()
    price_info = (meta.get("price_info") or "").strip()
    viewing_info = (meta.get("viewing_info") or "").strip()
    register_info = (meta.get("register_info") or "").strip()
    contact_info = (meta.get("contact_info") or "联系电话：15963107578（山东众信项目部）").strip()
    safe_title = html_escape((title or "拍卖公告").strip())

    sections = _split_markdown_sections(body_text)
    has_raw_html = bool(re.search(r"<\/?(p|div|section|table|ul|ol|img|h[1-6])\b", body_text or "", re.I))

    if tpl == "auction_blue":
        p_style = "margin:0 0 10px;font-size:15px;line-height:1.85;color:#243247;"
        pill_style = (
            "display:inline-block;padding:6px 22px;background:#0b3b8c;color:#ffffff;"
            "font-size:15px;font-weight:700;border-radius:999px;letter-spacing:1px;"
        )
        box_style = (
            "margin:12px 0 20px;padding:14px 16px;background:#f4f8ff;"
            "border:1px solid #d4e3f8;border-left:4px solid #0b3b8c;border-radius:6px;"
        )

        # Header banner + formal centered preamble
        preamble_lines = [
            '<p style="margin:0 0 6px;font-size:16px;font-weight:700;color:#08215d;">山东众信价格评估拍卖有限公司拍卖公告</p>',
        ]
        if doc_no:
            preamble_lines.append(f'<p style="margin:0 0 10px;font-size:13px;color:#5b6f8f;">{html_escape(doc_no)}</p>')
        if summary:
            preamble_lines.append(f'<p style="margin:0;font-size:14px;line-height:1.8;color:#2b3a50;">{html_escape(summary)}</p>')
        else:
            when_line = f"我公司定于 {html_escape(auction_time)} " if auction_time else "我公司定于近期"
            preamble_lines.append(
                f'<p style="margin:0;font-size:14px;line-height:1.8;color:#2b3a50;">受委托，{when_line}对以下标的依法进行公开拍卖，现将有关事项公告如下：</p>'
            )

        blocks: list[str] = [
            '<section style="margin:0 auto;max-width:680px;font-family:-apple-system,BlinkMacSystemFont,PingFang SC,Microsoft YaHei,sans-serif;">',
            '<section style="padding:18px 16px;background:linear-gradient(135deg,#071d52 0%,#123b8f 100%);border-radius:8px 8px 0 0;text-align:center;">'
            '<p style="margin:0 0 4px;font-size:12px;color:#f0c879;letter-spacing:2px;">ZHONGXIN AUCTION ANNOUNCEMENT</p>'
            f'<p style="margin:0;font-size:18px;font-weight:700;color:#ffffff;line-height:1.45;">{safe_title}</p>'
            "</section>",
            '<section style="padding:18px 16px;background:#ffffff;border:1px solid #d4e3f8;border-top:none;border-radius:0 0 8px 8px;text-align:center;margin-bottom:20px;">'
            + "".join(preamble_lines)
            + "</section>",
        ]

        def add_blue_section(heading: str, content_html: str) -> None:
            if not content_html:
                return
            blocks.append(f'<p style="margin:18px 0 0;text-align:center;"><span style="{pill_style}">{html_escape(heading)}</span></p>')
            blocks.append(f'<section style="{box_style}">{content_html}</section>')

        if has_raw_html:
            add_blue_section("拍卖标的及概况", body_text + _render_images_block(images, "#d4e3f8"))
        elif sections:
            for idx, (sec_title, sec_body) in enumerate(sections):
                head = sec_title or ("拍卖标的" if idx == 0 else f"事项说明 {idx + 1}")
                extra = ""
                if idx == 0 and price_info:
                    extra = f'<p style="margin:0 0 10px;font-size:15px;font-weight:700;color:#b45309;">{html_escape(price_info)}</p>'
                img_html = _render_images_block(images, "#d4e3f8") if idx == 0 else ""
                add_blue_section(head, extra + _lines_to_paragraphs(sec_body, p_style) + img_html)
        else:
            body_inner = ""
            if price_info:
                body_inner += f'<p style="margin:0 0 10px;font-size:15px;font-weight:700;color:#b45309;">{html_escape(price_info)}</p>'
            body_inner += (
                f'<p style="{p_style}">标的物名称、数量、现状及起拍价、竞买保证金详见本次拍卖标的清单（具体以现场实物现状为准）。</p>'
                + _render_images_block(images, "#d4e3f8")
            )
            add_blue_section("拍卖标的", body_inner)

        if viewing_info or (not body_text and not has_raw_html):
            add_blue_section(
                "现场展示与勘验",
                _lines_to_paragraphs(
                    viewing_info or "自公告之日起在标的所在地公开展示，请意向竞买人提前致电预约现场查勘。",
                    p_style,
                ),
            )
        if register_info or (not body_text and not has_raw_html):
            add_blue_section(
                "竞买申请与登记",
                _lines_to_paragraphs(
                    register_info or "有意竞买者请在规定截止时间前缴纳竞买保证金（以到账为准），持有效身份证明或营业执照办理竞买登记手续，也可登录官网 zhongxinpm.cn 或“山东众信”小程序下载响应文件并上传盖章报名材料。",
                    p_style,
                ),
            )
        add_blue_section("联系方式", _lines_to_paragraphs(contact_info, p_style))
        blocks.append(
            f'<p style="margin:14px 4px 6px;text-align:right;font-size:14px;color:#334155;font-weight:600;">山东众信价格评估拍卖有限公司<br/>{cn_date}</p>'
        )
        if include_footer:
            blocks.append(build_brand_footer_html(oa_qr_path, mp_qr_path))
        blocks.append("</section>")
        return "".join(blocks)

    if tpl == "property_gold":
        p_style = "margin:0 0 10px;font-size:15px;line-height:1.85;color:#382e20;"
        pill_style = (
            "display:inline-block;padding:6px 24px;background:linear-gradient(90deg,#c9953c 0%,#e2b969 100%);"
            "color:#ffffff;font-size:15px;font-weight:700;border-radius:999px;letter-spacing:1px;"
        )
        blocks = [
            '<section style="margin:0 auto;max-width:680px;padding:18px 16px;background:#fffdf8;'
            'border:2px solid #d5a45a;border-radius:10px;font-family:-apple-system,BlinkMacSystemFont,PingFang SC,Microsoft YaHei,sans-serif;">',
            '<section style="padding:16px 14px;background:#fdf6e7;border:1px solid #ead09c;border-radius:8px;text-align:center;margin-bottom:20px;">'
            '<p style="margin:0 0 4px;font-size:12px;color:#9a6b1f;letter-spacing:2px;">山东众信 · 优质标的推介</p>'
            f'<p style="margin:0 0 8px;font-size:18px;font-weight:700;color:#08215d;line-height:1.45;">{safe_title}</p>'
            + (f'<p style="margin:0 0 6px;font-size:13px;color:#7a6032;">{html_escape(doc_no)}</p>' if doc_no else "")
            + (f'<p style="margin:0;font-size:14px;color:#5a492c;line-height:1.75;">{html_escape(summary)}</p>' if summary else "")
            + "</section>",
        ]

        if price_info:
            blocks.append(
                '<section style="margin:0 0 18px;padding:12px 16px;background:#fff8eb;border:1px solid #e6c684;border-radius:8px;text-align:center;">'
                f'<p style="margin:0;font-size:16px;font-weight:700;color:#b45309;">{html_escape(price_info)}</p>'
                "</section>"
            )

        if has_raw_html:
            blocks.append(f'<p style="margin:14px 0 12px;text-align:center;"><span style="{pill_style}">一、标的介绍</span></p>')
            blocks.append(f'<section style="padding:6px 4px;">{body_text}</section>')
        elif sections:
            for idx, (sec_title, sec_body) in enumerate(sections):
                head = sec_title or f"标的详情"
                blocks.append(f'<p style="margin:16px 0 12px;text-align:center;"><span style="{pill_style}">{html_escape(head)}</span></p>')
                blocks.append(
                    '<section style="padding:14px 16px;background:#ffffff;border:1px solid #eedcb6;border-radius:8px;margin-bottom:16px;">'
                    + _lines_to_paragraphs(sec_body, p_style)
                    + "</section>"
                )
        else:
            blocks.append(f'<p style="margin:16px 0 12px;text-align:center;"><span style="{pill_style}">一、标的介绍</span></p>')
            blocks.append(
                '<section style="padding:14px 16px;background:#ffffff;border:1px solid #eedcb6;border-radius:8px;margin-bottom:16px;">'
                f'<p style="{p_style}">坐落位置、建筑面积、权属证号、参考起拍价及保证金明细请在此补充填写。</p>'
                "</section>"
            )

        if images:
            blocks.append(f'<p style="margin:18px 0 12px;text-align:center;"><span style="{pill_style}">标的实景展示</span></p>')
            blocks.append(_render_images_block(images, "#e6cfa0"))

        if viewing_info or register_info:
            extra_text = "\n".join([x for x in [viewing_info, register_info] if x])
            blocks.append(f'<p style="margin:18px 0 12px;text-align:center;"><span style="{pill_style}">看样与报名须知</span></p>')
            blocks.append(
                '<section style="padding:14px 16px;background:#ffffff;border:1px solid #eedcb6;border-radius:8px;margin-bottom:16px;">'
                + _lines_to_paragraphs(extra_text, p_style)
                + "</section>"
            )

        blocks.append(
            f'<p style="margin:14px 4px 6px;text-align:right;font-size:13px;color:#7a6032;">山东众信价格评估拍卖有限公司 · {cn_date}</p>'
        )
        if include_footer:
            blocks.append(build_brand_footer_html(oa_qr_path, mp_qr_path))
        blocks.append("</section>")
        return "".join(blocks)

    # promo_red: 红金大气 · 招商合作/品牌推文
    p_style = "margin:0 0 10px;font-size:15px;line-height:1.85;color:#2f2424;"
    pill_style = (
        "display:inline-block;padding:6px 26px;background:linear-gradient(90deg,#a8181f 0%,#d12f2f 100%);"
        "color:#fff7e6;font-size:15px;font-weight:700;border-radius:999px;letter-spacing:1.5px;"
        "border:1px solid #f0c879;"
    )
    box_style = (
        "margin:12px 0 20px;padding:16px;background:#ffffff;"
        "border:1px solid #f1d3c8;border-top:3px solid #c9953c;border-radius:8px;"
    )
    blocks = [
        '<section style="margin:0 auto;max-width:680px;padding:16px 14px;background:#fffaf5;'
        'border:1px solid #f0d8c8;border-radius:10px;font-family:-apple-system,BlinkMacSystemFont,PingFang SC,Microsoft YaHei,sans-serif;">',
        '<section style="padding:24px 18px;background:linear-gradient(135deg,#9f161d 0%,#c72727 65%,#b01c22 100%);'
        'border-radius:8px;text-align:center;margin-bottom:18px;border:1px solid #e7be72;">'
        '<p style="margin:0 0 6px;font-size:12px;color:#fbe1a6;letter-spacing:2px;">山东众信 · 招商合作与专题推介</p>'
        f'<p style="margin:0;font-size:20px;font-weight:700;color:#ffffff;line-height:1.45;">{safe_title}</p>'
        "</section>",
    ]
    if summary:
        blocks.append(
            '<section style="margin:0 0 18px;padding:14px 16px;background:#fff3e8;border-left:4px solid #b81d24;border-radius:6px;">'
            f'<p style="margin:0;font-size:14px;line-height:1.8;color:#5a2824;">{html_escape(summary)}</p>'
            "</section>"
        )
    if price_info:
        blocks.append(
            '<section style="margin:0 0 18px;padding:12px 16px;background:#fff6df;border:1px solid #e7c273;border-radius:8px;text-align:center;">'
            f'<p style="margin:0;font-size:16px;font-weight:700;color:#a8181f;">{html_escape(price_info)}</p>'
            "</section>"
        )

    if has_raw_html:
        blocks.append(f'<p style="margin:16px 0 0;text-align:center;"><span style="{pill_style}">项目推介</span></p>')
        blocks.append(f'<section style="{box_style}">{body_text}{_render_images_block(images, "#edd5c9")}</section>')
    elif sections:
        for idx, (sec_title, sec_body) in enumerate(sections):
            head = sec_title or ("项目亮点" if idx == 0 else "详细介绍")
            img_html = _render_images_block(images, "#edd5c9") if idx == 0 else ""
            blocks.append(f'<p style="margin:16px 0 0;text-align:center;"><span style="{pill_style}">{html_escape(head)}</span></p>')
            blocks.append(f'<section style="{box_style}">{_lines_to_paragraphs(sec_body, p_style)}{img_html}</section>')
    else:
        blocks.append(f'<p style="margin:16px 0 0;text-align:center;"><span style="{pill_style}">项目亮点与优势</span></p>')
        blocks.append(
            f'<section style="{box_style}">'
            f'<p style="{p_style}">在此介绍项目背景、资产亮点、合作模式及投资价值。依托山东众信 20 年专业评估与拍卖服务经验，为合作方提供高效规范的全流程支持。</p>'
            + _render_images_block(images, "#edd5c9")
            + "</section>"
        )

    blocks.append(f'<p style="margin:16px 0 0;text-align:center;"><span style="{pill_style}">联系方式</span></p>')
    blocks.append(f'<section style="{box_style}">{_lines_to_paragraphs(contact_info, p_style)}</section>')
    if include_footer:
        blocks.append(build_brand_footer_html(oa_qr_path, mp_qr_path))
    blocks.append("</section>")
    return "".join(blocks)


def _wx_error_message(data: dict, fallback: str) -> str:
    errcode = data.get("errcode")
    errmsg = data.get("errmsg") or ""
    if isinstance(errcode, int) and errcode in WX_ERROR_HINTS:
        return f"{WX_ERROR_HINTS[errcode]}（错误码 {errcode}）"
    if errcode:
        return f"{fallback}：微信返回 {errcode} - {errmsg}"
    return fallback


def _http_json(url: str, payload: dict | None = None, timeout: int = 20) -> dict:
    data_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json; charset=utf-8"} if payload is not None else {}
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method="POST" if payload is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"微信接口 HTTP {exc.code}: {raw[:200]}") from exc
    except Exception as exc:
        raise RuntimeError(f"请求微信服务器失败：{exc}") from exc


def _http_multipart_file(url: str, field_name: str, filename: str, file_bytes: bytes, content_type: str, timeout: int = 30) -> dict:
    boundary = f"----ZhongxinWxBoundary{uuid.uuid4().hex}"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"上传微信素材 HTTP {exc.code}: {raw[:200]}") from exc
    except Exception as exc:
        raise RuntimeError(f"上传微信素材失败：{exc}") from exc


def get_access_token(appid: str, appsecret: str, force_refresh: bool = False) -> str:
    appid = (appid or "").strip()
    appsecret = (appsecret or "").strip()
    if not appid or not appsecret:
        raise RuntimeError("请先在「人员与系统 → 公众号同步配置」中填写服务号 AppID 和 AppSecret")

    cache_key = f"{appid}:{hashlib.sha256(appsecret.encode('utf-8')).hexdigest()[:12]}"
    now = time.time()
    if not force_refresh and cache_key in _TOKEN_CACHE:
        tok, exp = _TOKEN_CACHE[cache_key]
        if exp > now + 300:
            return tok

    url = (
        "https://api.weixin.qq.com/cgi-bin/token"
        f"?grant_type=client_credential&appid={appid}&secret={appsecret}"
    )
    data = _http_json(url)
    token = data.get("access_token")
    if not token:
        raise RuntimeError(_wx_error_message(data, "获取微信 access_token 失败"))
    expires_in = int(data.get("expires_in") or 7200)
    _TOKEN_CACHE[cache_key] = (token, now + expires_in)
    return token


def _resolve_local_image(src: str, root_dir: Path, site_url: str) -> Path | None:
    clean = (src or "").strip()
    if not clean or clean.startswith("data:"):
        return None
    if re.match(r"^https?://", clean, re.I):
        parsed = urlparse(clean)
        site_host = urlparse(site_url).netloc.lower()
        if parsed.netloc.lower() not in {site_host, f"www.{site_host}", "127.0.0.1:8080", "localhost:8080"}:
            return None
        rel = parsed.path.lstrip("/")
    else:
        rel = clean.split("?", 1)[0].lstrip("/")
    candidate = (root_dir / rel).resolve()
    try:
        candidate.relative_to(root_dir.resolve())
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def _prepare_image_bytes(path: Path, max_side: int = 1280, max_bytes: int = 900 * 1024) -> tuple[bytes, str, str]:
    raw = path.read_bytes()
    suffix = path.suffix.lower() or ".jpg"
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    if Image is None:
        return raw, path.name, mime
    if suffix in {".jpg", ".jpeg", ".png"} and len(raw) <= max_bytes:
        try:
            with Image.open(io.BytesIO(raw)) as im:
                if max(im.size) <= max_side:
                    return raw, path.name, mime
        except Exception:
            return raw, path.name, mime
    try:
        with Image.open(io.BytesIO(raw)) as im:
            rgb = im.convert("RGB")
            rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=86, optimize=True)
            return buf.getvalue(), f"{path.stem}.jpg", "image/jpeg"
    except Exception:
        return raw, path.name, mime


def upload_thumb_material(token: str, image_path: Path) -> str:
    file_bytes, filename, mime = _prepare_image_bytes(image_path, max_side=1080, max_bytes=950 * 1024)
    url = f"https://api.weixin.qq.com/cgi-bin/material/add_material?access_token={token}&type=image"
    data = _http_multipart_file(url, "media", filename, file_bytes, mime)
    media_id = data.get("media_id")
    if not media_id:
        raise RuntimeError(_wx_error_message(data, "上传公众号封面素材失败"))
    return media_id


def upload_body_image(token: str, appid: str, image_path: Path) -> str:
    stat = image_path.stat()
    cache_key = f"{appid}:{image_path.resolve()}:{stat.st_mtime_ns}:{stat.st_size}"
    if cache_key in _IMG_URL_CACHE:
        return _IMG_URL_CACHE[cache_key]
    file_bytes, filename, mime = _prepare_image_bytes(image_path, max_side=1200, max_bytes=950 * 1024)
    url = f"https://api.weixin.qq.com/cgi-bin/media/uploadimg?access_token={token}"
    data = _http_multipart_file(url, "media", filename, file_bytes, mime)
    wx_url = data.get("url")
    if not wx_url:
        raise RuntimeError(_wx_error_message(data, f"上传正文图片 {image_path.name} 失败"))
    _IMG_URL_CACHE[cache_key] = wx_url
    return wx_url


def prepare_wechat_html(
    body_html: str,
    token: str,
    appid: str,
    root_dir: Path,
    site_url: str,
    append_footer: bool = False,
    mp_qr_path: str = "",
) -> str:
    html = (body_html or "").strip()
    if not re.search(r"<\/?[a-z][\s\S]*>", html, re.I):
        html = _lines_to_paragraphs(html, "margin:0 0 14px;font-size:15px;line-height:1.85;color:#243247;")

    if append_footer and FOOTER_MARKER not in html:
        html += build_brand_footer_html(DEFAULT_OA_QR_PATH, mp_qr_path)

    # Remove unsafe tags
    html = re.sub(r"<(script|iframe|object|embed|style)[^>]*>[\s\S]*?</\1>", "", html, flags=re.I)

    # Upload all local images inside <img> tags to WeChat CDN
    def replace_img(match: re.Match) -> str:
        prefix, quote_ch, src_val, suffix = match.group(1), match.group(2), match.group(3), match.group(4)
        if "mmbiz.qpic.cn" in src_val or "mmbiz.qlogo.cn" in src_val:
            return match.group(0)
        local_file = _resolve_local_image(src_val, root_dir, site_url)
        if local_file:
            wx_url = upload_body_image(token, appid, local_file)
            return f"{prefix}{quote_ch}{wx_url}{quote_ch}{suffix}"
        return match.group(0)

    html = re.sub(r'(<img\b[^>]*?\bsrc=)(["\'])([^"\']+)\2([^>]*>)', replace_img, html, flags=re.I)
    return html


def sync_article_to_wechat_draft(
    article: dict,
    settings: dict[str, str],
    root_dir: Path,
    site_url: str,
    publish_now: bool = False,
) -> dict:
    appid = (settings.get("wx_oa_appid") or DEFAULT_WX_OA_APPID).strip()
    appsecret = (settings.get("wx_oa_appsecret") or "").strip()
    author = (settings.get("wx_oa_author") or DEFAULT_WX_OA_AUTHOR).strip()[:16]
    default_cover = (settings.get("wx_oa_default_cover") or DEFAULT_WX_OA_COVER).strip()
    mp_qr_path = (settings.get("wx_oa_miniprogram_qr") or "").strip()
    auto_footer = (settings.get("wx_oa_auto_footer") or "1") == "1"

    token = get_access_token(appid, appsecret)

    # Resolve cover image (article cover -> configured default cover -> share-cover.jpg -> logo)
    cover_candidates = [
        article.get("cover_image") or "",
        default_cover,
        DEFAULT_WX_OA_COVER,
        "assets/logo-original.png",
    ]
    cover_path: Path | None = None
    for cand in cover_candidates:
        resolved = _resolve_local_image(cand, root_dir, site_url)
        if resolved:
            cover_path = resolved
            break
    if not cover_path:
        raise RuntimeError("未找到可用的封面图片文件，请为文章上传封面图或检查默认封面设置")

    thumb_media_id = upload_thumb_material(token, cover_path)

    content_html = prepare_wechat_html(
        article.get("body") or article.get("summary") or "",
        token=token,
        appid=appid,
        root_dir=root_dir,
        site_url=site_url,
        append_footer=auto_footer,
        mp_qr_path=mp_qr_path,
    )

    title = (article.get("title") or "山东众信公告").strip()[:64]
    raw_digest = (article.get("summary") or _strip_html(content_html)).strip()
    digest = raw_digest[:118]
    article_id = article.get("id")
    source_url = (article.get("external_url") or "").strip() or (f"{site_url}/article.html?id={article_id}" if article_id else site_url)

    draft_article = {
        "title": title,
        "author": author,
        "digest": digest,
        "content": content_html,
        "content_source_url": source_url,
        "thumb_media_id": thumb_media_id,
        "need_open_comment": 0,
        "only_fans_can_comment": 0,
    }

    existing_media_id = (article.get("wx_draft_media_id") or "").strip()
    media_id = ""
    updated = False

    if existing_media_id and not publish_now:
        upd_url = f"https://api.weixin.qq.com/cgi-bin/draft/update?access_token={token}"
        upd_res = _http_json(upd_url, {"media_id": existing_media_id, "index": 0, "articles": draft_article})
        if upd_res.get("errcode", 0) == 0:
            media_id = existing_media_id
            updated = True

    if not media_id:
        add_url = f"https://api.weixin.qq.com/cgi-bin/draft/add?access_token={token}"
        add_res = _http_json(add_url, {"articles": [draft_article]})
        media_id = (add_res.get("media_id") or "").strip()
        if not media_id:
            raise RuntimeError(_wx_error_message(add_res, "推送到微信公众号草稿箱失败"))

    publish_id = ""
    if publish_now:
        pub_url = f"https://api.weixin.qq.com/cgi-bin/freepublish/submit?access_token={token}"
        pub_res = _http_json(pub_url, {"media_id": media_id})
        if pub_res.get("errcode", 0) != 0:
            raise RuntimeError(_wx_error_message(pub_res, "草稿已推送成功，但自动发布失败"))
        publish_id = str(pub_res.get("publish_id") or "")

    return {
        "media_id": media_id,
        "publish_id": publish_id,
        "updated": updated,
        "published": bool(publish_id),
    }
