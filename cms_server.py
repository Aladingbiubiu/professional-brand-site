from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import smtplib
import sqlite3
import zipfile
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from html import escape as html_escape
from http import cookies
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse
from xml.sax.saxutils import escape

from report_generator import (
    DEFAULT_ORG_CONFIG,
    DEFAULT_SEED_APPRAISERS,
    PRESETS_SEED_DIR,
    REPORT_TEMPLATES,
    build_report_no,
    generate_default_descriptions,
    normalize_items_and_totals,
    normalize_report_seq,
    normalize_uploaded_image,
    render_appraisal_report_docx,
)
from wechat_publisher import (
    DEFAULT_OA_QR_PATH,
    DEFAULT_WX_OA_APPID,
    DEFAULT_WX_OA_AUTHOR,
    DEFAULT_WX_OA_COVER,
    TEMPLATE_CATALOG,
    build_brand_footer_html,
    get_access_token,
    invalidate_wechat_token_cache,
    render_template_html,
    sync_article_to_wechat_draft,
)


ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
UPLOAD_DIR = ROOT / "uploads"
MATERIALS_DIR = DATA_DIR / "materials"
SUBMISSIONS_DIR = DATA_DIR / "submissions"
RECEIPTS_DIR = DATA_DIR / "receipts"
REPORT_FILES_DIR = DATA_DIR / "report_files"
REPORT_PRESETS_DIR = DATA_DIR / "report_presets"
DB_PATH = DATA_DIR / "content.db"
SITE_URL = os.environ.get("SITE_URL", "https://zhongxinpm.cn").rstrip("/")
SESSION_SECONDS = 60 * 60 * 8
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_MATERIAL_BYTES = 20 * 1024 * 1024
MAX_RECEIPT_BYTES = 10 * 1024 * 1024
MAX_REPORT_UPLOAD_BYTES = 20 * 1024 * 1024
REPORT_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
REPORT_ATTACHMENT_GROUPS = ("site_photos", "client_license", "property_certs", "purchase_contracts")
CATEGORIES = {"auction", "industry", "investment", "case", "law", "wechat"}
INVESTMENT_TAGS = ["房地产", "车辆", "物资设备", "产权", "租赁权", "其他"]
NOTICE_FALLBACK_IMAGES = {
    "auction": "assets/site-images/auction.jpg",
    "industry": "assets/site-images/industry.jpg",
    "investment": "assets/site-images/building-hero.jpg",
    "case": "assets/site-images/case.jpg",
    "wechat": "assets/site-images/building-hero.jpg",
}
STATUSES = {"draft", "published", "archived"}
INQUIRY_STATUSES = {"new", "contacted", "closed"}
MANAGER_ROLE = "super_admin"
STAFF_ROLES = {"staff", "editor", "admin"}
ADMIN_ROLES = {MANAGER_ROLE, *STAFF_ROLES}
USER_ROLES = {*ADMIN_ROLES, "member"}
USER_TYPES = {"manager", "internal", "external"}
USER_STATUSES = {"pending", "active", "rejected", "disabled"}
MANAGER_USERNAME = "zhongxin"
DEFAULT_MANAGER_PASSWORD_HASH = "b32b4403139be87be83dcb1372c69e91$7a74e152c4f803f5a12d7023c52049f9532600695f2f0b0a50602d07f64f863c"
MATERIAL_CATEGORIES = {"通用模板", "响应文件", "竞买须知", "标的清单", "补充材料", "其他材料"}
MATERIAL_STATUSES = {"published", "archived"}
MATERIAL_SUFFIXES = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".zip", ".rar"}
SUBMISSION_STATUSES = {"submitted", "approved", "rejected"}
SUBMISSION_SUFFIXES = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".zip", ".rar", ".jpg", ".jpeg", ".png"}
DOWNLOAD_ACCESS_MODES = {"paid", "free"}
PAYMENT_STATUSES = {"pending", "paid", "rejected"}
RECEIPT_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
INQUIRY_LAST_SUBMISSION: dict[str, datetime] = {}
REGISTER_LAST_SUBMISSION: dict[str, datetime] = {}
LOGIN_FAILURES: dict[str, list[datetime]] = {}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def json_bytes(payload: object) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def positive_int(value: str, default: int, maximum: int | None = None) -> int:
    try:
        parsed = int(value or default)
    except (TypeError, ValueError):
        parsed = default
    parsed = max(parsed, 1)
    return min(parsed, maximum) if maximum else parsed


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 160_000)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, _ = stored.split("$", 1)
    except ValueError:
        return False
    return hmac.compare_digest(hash_password(password, salt), stored)


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def article_row_to_dict(row: sqlite3.Row) -> dict:
    keys = row.keys()
    return {
        "id": row["id"],
        "title": row["title"],
        "category": row["category"],
        "published_at": row["published_at"],
        "summary": row["summary"],
        "body": row["body"],
        "external_url": row["external_url"],
        "cover_image": row["cover_image"],
        "status": row["status"],
        "sort_order": row["sort_order"],
        "tag": row["tag"],
        "download_access": row["download_access"] if "download_access" in keys and row["download_access"] else "paid",
        "fee_amount": row["fee_amount"] if "fee_amount" in keys and row["fee_amount"] else "",
        "fee_note": row["fee_note"] if "fee_note" in keys and row["fee_note"] else "",
        "wx_draft_media_id": row["wx_draft_media_id"] if "wx_draft_media_id" in keys and row["wx_draft_media_id"] else "",
        "wx_publish_id": row["wx_publish_id"] if "wx_publish_id" in keys and row["wx_publish_id"] else "",
        "wx_synced_at": row["wx_synced_at"] if "wx_synced_at" in keys and row["wx_synced_at"] else "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def article_href(article: dict) -> str:
    return article.get("external_url") or f"article.html?id={article['id']}"


def article_link_attrs(article: dict) -> str:
    return ' target="_blank" rel="noopener"' if article.get("external_url") else ""


def format_dot_date(value: str) -> str:
    return (value or "").replace("-", ".")


def replace_marker_block(html: str, start_marker: str, end_marker: str, replacement: str) -> str:
    start_idx = html.find(start_marker)
    end_idx = html.find(end_marker)
    if start_idx == -1 or end_idx == -1 or end_idx < start_idx:
        return html
    return html[:start_idx] + replacement + html[end_idx + len(end_marker):]


def render_notice_body_html(articles: list[dict], category: str, empty_label: str = "") -> str:
    if not articles:
        label = f"“{empty_label}”分类暂无已发布内容" if empty_label else "暂无已发布内容"
        return f'<p class="notice-empty investment-empty">{html_escape(label)}</p>'
    featured = articles[0]
    items = articles[1:]
    image = featured.get("cover_image") or NOTICE_FALLBACK_IMAGES.get(category) or NOTICE_FALLBACK_IMAGES["industry"]
    summary = featured.get("summary") or "更多内容请查看详情。"
    featured_html = (
        f'<a class="notice-featured" href="{html_escape(article_href(featured), quote=True)}"{article_link_attrs(featured)}>'
        f'<img src="{html_escape(image, quote=True)}" alt="{html_escape(featured["title"], quote=True)}">'
        f'<div>'
        f'<time>{html_escape(format_dot_date(featured.get("published_at", "")))}</time>'
        f'<strong>{html_escape(featured["title"])}</strong>'
        f'<p>{html_escape(summary)}</p>'
        f'</div></a>'
    )
    items_html = "".join(
        f'<a class="notice-item" href="{html_escape(article_href(item), quote=True)}"{article_link_attrs(item)}>'
        f'<strong>{html_escape(item["title"])}</strong>'
        f'<time>{html_escape(format_dot_date(item.get("published_at", "")))}</time></a>'
        for item in items
    )
    return f'{featured_html}<div class="notice-list">{items_html}</div>'


def render_compact_list_html(articles: list[dict]) -> str:
    if not articles:
        return '<div class="compact-list"><p class="notice-empty">暂无已发布内容</p></div>'
    items_html = "".join(
        f'<a class="compact-item" href="{html_escape(article_href(item), quote=True)}"{article_link_attrs(item)}>'
        f'<strong>{html_escape(item["title"])}</strong>'
        f'<time>{html_escape(format_dot_date(item.get("published_at", "")))}</time></a>'
        for item in articles
    )
    return f'<div class="compact-list">{items_html}</div>'


def render_news_showcase_html(auction_articles: list[dict], investment_articles: list[dict]) -> str:
    combined = sorted(
        [*auction_articles[:4], *investment_articles[:4]],
        key=lambda item: item.get("published_at") or "",
        reverse=True,
    )[:8]
    if not combined:
        return ""
    slides_html = "".join(
        f'<a class="news-slide{" active" if idx == 0 else ""}" href="{html_escape(article_href(item), quote=True)}"{article_link_attrs(item)}>'
        f'<img src="{html_escape(item.get("cover_image") or NOTICE_FALLBACK_IMAGES.get(item.get("category", ""), NOTICE_FALLBACK_IMAGES["industry"]), quote=True)}" '
        f'alt="{html_escape(item["title"], quote=True)}"></a>'
        for idx, item in enumerate(combined)
    )
    dots_html = "".join(
        f'<button class="{"active" if idx == 0 else ""}" type="button" aria-label="查看新闻 {idx + 1}"></button>'
        for idx in range(len(combined))
    )
    first = combined[0]
    published_at = first.get("published_at") or ""
    parts = published_at.split("-")
    year = parts[0] if len(parts) == 3 else ""
    month_day = f"{parts[1]}-{parts[2]}" if len(parts) == 3 else format_dot_date(published_at)
    summary_html = (
        f'<aside class="news-summary">'
        f'<time>{html_escape(year)}</time>'
        f'<strong>{html_escape(month_day)}</strong>'
        f'<h3>{html_escape(first["title"])}</h3>'
        f'<p>{html_escape(first.get("summary") or "更多内容请查看详情。")}</p>'
        f'<a class="btn primary" href="{html_escape(article_href(first), quote=True)}"{article_link_attrs(first)}>新闻详情</a>'
        f'</aside>'
    )
    headlines_html = "".join(
        f'<a href="{html_escape(article_href(item), quote=True)}"{article_link_attrs(item)}>'
        f'<span>热门</span><strong>{html_escape(item["title"])}</strong>'
        f'<time>{html_escape(item.get("published_at") or "")}</time></a>'
        for item in combined[1:4]
    )
    return (
        f'<div class="news-showcase-body">'
        f'<div class="news-visual">{slides_html}<div class="news-dots" aria-label="新闻轮播切换">{dots_html}</div></div>'
        f'{summary_html}</div>'
        f'<div class="news-headlines">{headlines_html}</div>'
    )


def build_home_html() -> str:
    html_text = (ROOT / "index.html").read_text(encoding="utf-8")
    with db() as conn:
        def fetch_cat(category: str, limit: int) -> list[dict]:
            rows = conn.execute(
                """
                select id, title, category, published_at, summary, external_url, cover_image, tag
                from articles
                where status = 'published' and category = ?
                order by date(published_at) desc, sort_order desc, id desc
                limit ?
                """,
                (category, limit),
            ).fetchall()
            return [dict(row) for row in rows]

        auction = fetch_cat("auction", 5)
        investment = fetch_cat("investment", 50)
        industry = fetch_cat("industry", 5)
        law = fetch_cat("law", 5)

    showcase_html = render_news_showcase_html(auction, investment)
    if showcase_html:
        html_text = replace_marker_block(
            html_text, "<!-- cms:news-showcase-start -->", "<!-- cms:news-showcase-end -->", showcase_html
        )

    auction_body_html = f'<div class="notice-column-body auction-body">{render_notice_body_html(auction, "auction")}</div>'
    html_text = replace_marker_block(
        html_text, "<!-- cms:auction-body-start -->", "<!-- cms:auction-body-end -->", auction_body_html
    )

    fixed_tags = set(INVESTMENT_TAGS)

    def articles_for_tag(tag_name: str) -> list[dict]:
        if tag_name == "其他":
            return [a for a in investment if a.get("tag") == "其他" or a.get("tag") not in fixed_tags]
        return [a for a in investment if a.get("tag") == tag_name]

    active_tag = next((t for t in INVESTMENT_TAGS if articles_for_tag(t)), INVESTMENT_TAGS[0])
    active_class = ' class="active"'
    tabs_html = "".join(
        f'<a href="#investment-feed" data-investment-tag="{html_escape(t, quote=True)}"'
        f'{active_class if t == active_tag else ""}>{html_escape(t)}</a>'
        for t in INVESTMENT_TAGS
    )
    tabs_nav_html = f'<nav class="investment-tabs" aria-label="招商信息分类">{tabs_html}</nav>'
    html_text = replace_marker_block(
        html_text, "<!-- cms:investment-tabs-start -->", "<!-- cms:investment-tabs-end -->", tabs_nav_html
    )

    inv_body_html = (
        f'<div id="investment-feed" class="notice-column-body investment-body">'
        f'{render_notice_body_html(articles_for_tag(active_tag), "investment", empty_label=active_tag)}</div>'
    )
    html_text = replace_marker_block(
        html_text, "<!-- cms:investment-body-start -->", "<!-- cms:investment-body-end -->", inv_body_html
    )

    html_text = replace_marker_block(
        html_text, "<!-- cms:industry-list-start -->", "<!-- cms:industry-list-end -->", render_compact_list_html(industry)
    )
    html_text = replace_marker_block(
        html_text, "<!-- cms:law-list-start -->", "<!-- cms:law-list-end -->", render_compact_list_html(law)
    )

    bootstrap_payload = json.dumps(
        {"auction": auction, "investment": investment, "industry": industry, "law": law},
        ensure_ascii=False,
    ).replace("</", "<\\/")
    bootstrap_tag = f'<script id="cms-bootstrap" type="application/json">{bootstrap_payload}</script>'
    html_text = html_text.replace("<!-- cms:bootstrap-data -->", bootstrap_tag, 1)
    return html_text


def inquiry_row_to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "phone": row["phone"],
        "company": row["company"],
        "topic": row["topic"],
        "message": row["message"],
        "status": row["status"],
        "source_ip": row["source_ip"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def user_category_of_role(role: str) -> str:
    if role == MANAGER_ROLE:
        return "manager"
    if role in STAFF_ROLES:
        return "internal"
    return "client"


def user_row_to_dict(row: sqlite3.Row) -> dict:
    role = row["role"]
    category = user_category_of_role(role)
    is_manager = category == "manager"
    is_admin = category in {"manager", "internal"}
    normalized_type = "manager" if is_manager else ("internal" if category == "internal" else "external")
    return {
        "id": row["id"],
        "username": row["username"],
        "role": role,
        "user_category": category,
        "is_manager": is_manager,
        "is_admin": is_admin,
        "display_name": row["display_name"] or "",
        "company": row["company"] or "",
        "phone": row["phone"] or "",
        "user_type": normalized_type,
        "status": row["status"] or "active",
        "review_note": row["review_note"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"] or row["created_at"],
    }


def parse_id_list(raw: object) -> list[int]:
    if raw is None:
        return []
    items: list[object] = raw if isinstance(raw, list) else re.split(r"[\s,]+", str(raw).strip())
    result: list[int] = []
    seen: set[int] = set()
    for token in items:
        s = str(token).strip()
        if not s:
            continue
        try:
            val = int(s)
        except ValueError:
            continue
        if val > 0 and val not in seen:
            seen.add(val)
            result.append(val)
    return result


def safe_zip_entry_name(name: str, used: set[str], folder: str = "") -> str:
    clean_name = re.sub(r'[\\/:*?"<>|\r\n]+', "_", Path(name).name.strip()) or "file.bin"
    clean_folder = re.sub(r'[\\/:*?"<>|\r\n]+', "_", folder.strip()) if folder else ""
    base = Path(clean_name).stem
    ext = Path(clean_name).suffix
    candidate = f"{clean_folder}/{clean_name}" if clean_folder else clean_name
    counter = 2
    while candidate.lower() in used:
        alt = f"{base}_{counter}{ext}"
        candidate = f"{clean_folder}/{alt}" if clean_folder else alt
        counter += 1
    used.add(candidate.lower())
    return candidate


def material_links_map(conn: sqlite3.Connection, material_ids: list[int]) -> dict[int, list[dict]]:
    if not material_ids:
        return {}
    placeholders = ", ".join("?" for _ in material_ids)
    rows = conn.execute(
        f"""
        select am.material_id, a.id as article_id, a.title as article_title, a.published_at
        from article_materials am
        join articles a on a.id = am.article_id
        where am.material_id in ({placeholders})
        order by date(a.published_at) desc, a.id desc
        """,
        material_ids,
    ).fetchall()
    mapping: dict[int, list[dict]] = {}
    for r in rows:
        mapping.setdefault(r["material_id"], []).append({
            "id": r["article_id"],
            "title": r["article_title"],
            "published_at": r["published_at"],
        })
    return mapping


def article_material_ids_map(conn: sqlite3.Connection, article_ids: list[int]) -> dict[int, list[int]]:
    if not article_ids:
        return {}
    placeholders = ", ".join("?" for _ in article_ids)
    rows = conn.execute(
        f"select article_id, material_id from article_materials where article_id in ({placeholders})",
        article_ids,
    ).fetchall()
    mapping: dict[int, list[int]] = {}
    for r in rows:
        mapping.setdefault(r["article_id"], []).append(r["material_id"])
    return mapping


def material_row_to_dict(
    row: sqlite3.Row,
    include_internal: bool = False,
    linked_articles: list[dict] | None = None,
) -> dict:
    keys = row.keys()
    articles_list = linked_articles if linked_articles is not None else []
    first_article = articles_list[0] if articles_list else None
    article_id = first_article["id"] if first_article else row["article_id"]
    article_title = (
        first_article["title"]
        if first_article
        else (row["article_title"] if "article_title" in keys and row["article_title"] else "")
    )
    item = {
        "id": row["id"],
        "title": row["title"],
        "project_name": row["project_name"] or "",
        "category": row["category"] or "响应文件",
        "is_common": bool(row["is_common"]) if "is_common" in keys else False,
        "article_id": article_id,
        "article_title": article_title,
        "article_ids": [a["id"] for a in articles_list],
        "linked_articles": articles_list,
        "summary": row["summary"] or "",
        "original_name": row["original_name"],
        "file_size": row["file_size"] or 0,
        "status": row["status"],
        "sort_order": row["sort_order"] or 0,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if include_internal:
        item["uploaded_by"] = row["uploaded_by"] or ""
        item["download_count"] = row["download_count"] if "download_count" in keys else 0
    return item


def submission_row_to_dict(row: sqlite3.Row) -> dict:
    keys = row.keys()
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "username": row["username"],
        "display_name": row["display_name"] or "",
        "company": row["company"] or "",
        "phone": row["phone"] or "",
        "article_id": row["article_id"],
        "article_title": row["article_title"] if "article_title" in keys and row["article_title"] else "",
        "project_name": row["project_name"] or "",
        "note": row["note"] or "",
        "original_name": row["original_name"],
        "file_size": row["file_size"] or 0,
        "status": row["status"] or "submitted",
        "review_note": row["review_note"] or "",
        "source_ip": row["source_ip"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def payment_order_row_to_dict(row: sqlite3.Row) -> dict:
    keys = row.keys()
    return {
        "id": row["id"],
        "order_no": row["order_no"],
        "user_id": row["user_id"],
        "username": row["username"],
        "display_name": row["display_name"] or "",
        "company": row["company"] or "",
        "phone": row["phone"] or "",
        "article_id": row["article_id"],
        "article_title": row["article_title"] if "article_title" in keys and row["article_title"] else "",
        "amount": row["amount"] or "",
        "channel": row["channel"] or "offline",
        "payer_note": row["payer_note"] or "",
        "receipt_original_name": row["receipt_original_name"] or "",
        "file_size": row["file_size"] or 0,
        "status": row["status"] or "pending",
        "review_note": row["review_note"] or "",
        "reviewed_by": row["reviewed_by"] or "",
        "source_ip": row["source_ip"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "paid_at": row["paid_at"] or "",
    }


def article_access_row_to_dict(row: sqlite3.Row) -> dict:
    keys = row.keys()
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "username": row["username"] if "username" in keys else "",
        "display_name": row["display_name"] if "display_name" in keys and row["display_name"] else "",
        "company": row["company"] if "company" in keys and row["company"] else "",
        "phone": row["phone"] if "phone" in keys and row["phone"] else "",
        "article_id": row["article_id"],
        "article_title": row["article_title"] if "article_title" in keys and row["article_title"] else "",
        "source": row["source"] or "offline",
        "granted_by": row["granted_by"] or "",
        "note": row["note"] or "",
        "created_at": row["created_at"],
    }


def get_payment_settings(conn: sqlite3.Connection) -> dict[str, str]:
    rows = conn.execute(
        "select key, value from site_settings where key in ('default_fee_amount', 'default_fee_note', 'payment_qr_image')"
    ).fetchall()
    data = {row["key"]: row["value"] for row in rows}
    return {
        "default_fee_amount": data.get("default_fee_amount", ""),
        "default_fee_note": data.get("default_fee_note", "请按公告要求完成竞买文件费用缴纳后，上传付款回单或截图；工作人员核对到账后即可下载本公告竞买文件。"),
        "payment_qr_image": data.get("payment_qr_image", ""),
    }


def get_wechat_oa_settings(conn: sqlite3.Connection, include_secret: bool = False) -> dict[str, object]:
    keys = (
        "wx_oa_appid",
        "wx_oa_appsecret",
        "wx_oa_author",
        "wx_oa_default_cover",
        "wx_oa_miniprogram_qr",
        "wx_oa_auto_footer",
    )
    placeholders = ", ".join("?" for _ in keys)
    rows = conn.execute(
        f"select key, value from site_settings where key in ({placeholders})",
        keys,
    ).fetchall()
    stored = {r["key"]: r["value"] for r in rows}
    secret = (stored.get("wx_oa_appsecret") or "").strip()
    appid = (stored.get("wx_oa_appid") or "").strip() or DEFAULT_WX_OA_APPID
    result: dict[str, object] = {
        "wx_oa_appid": appid,
        "wx_oa_author": (stored.get("wx_oa_author") or "").strip() or DEFAULT_WX_OA_AUTHOR,
        "wx_oa_default_cover": (stored.get("wx_oa_default_cover") or "").strip() or DEFAULT_WX_OA_COVER,
        "wx_oa_miniprogram_qr": (stored.get("wx_oa_miniprogram_qr") or "").strip(),
        "wx_oa_auto_footer": (stored.get("wx_oa_auto_footer") or "1").strip() != "0",
        "has_secret": bool(secret),
        "secret_hint": (f"已配置（尾号 {secret[-4:]}）" if len(secret) >= 4 else ("已配置" if secret else "")),
        "oa_qr_path": DEFAULT_OA_QR_PATH,
        "server_ip": "124.222.51.198",
    }
    if include_secret:
        result["wx_oa_appsecret"] = secret
        result["wx_oa_auto_footer"] = "1" if result["wx_oa_auto_footer"] else "0"
    return result


def download_log_row_to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "username": row["username"],
        "display_name": row["display_name"] or "",
        "company": row["company"] or "",
        "phone": row["phone"] or "",
        "material_id": row["material_id"],
        "material_title": row["material_title"],
        "original_name": row["original_name"],
        "source_ip": row["source_ip"] or "",
        "downloaded_at": row["downloaded_at"],
    }


def report_appraiser_row_to_dict(row: sqlite3.Row) -> dict:
    cert_name = row["cert_stored_name"] or ""
    return {
        "id": row["id"],
        "name": row["name"],
        "reg_no": row["reg_no"] or "",
        "cert_stored_name": cert_name,
        "cert_url": f"/api/admin/report-preset-files/{quote(cert_name)}" if cert_name else "",
        "sort_order": row["sort_order"] or 0,
        "status": row["status"] or "active",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _enrich_report_attachments(raw_attachments: object) -> dict[str, list[dict]]:
    src = raw_attachments if isinstance(raw_attachments, dict) else {}
    out: dict[str, list[dict]] = {}
    for group in REPORT_ATTACHMENT_GROUPS:
        entries = src.get(group)
        clean_list: list[dict] = []
        if isinstance(entries, list):
            for item in entries:
                if isinstance(item, dict):
                    stored = Path(str(item.get("stored_name") or "")).name
                    orig = str(item.get("original_name") or stored)
                    fsize = int(item.get("file_size") or 0)
                elif isinstance(item, str):
                    stored = Path(item).name
                    orig = stored
                    fsize = 0
                else:
                    continue
                if not stored:
                    continue
                clean_list.append(
                    {
                        "stored_name": stored,
                        "original_name": orig,
                        "file_size": fsize,
                        "url": f"/api/admin/report-files/{quote(stored)}",
                    }
                )
        out[group] = clean_list
    return out


def appraisal_report_row_to_dict(row: sqlite3.Row, summary_only: bool = False) -> dict:
    base = {
        "id": row["id"],
        "template_type": row["template_type"] or "rent_comparison",
        "report_year": row["report_year"],
        "report_seq": row["report_seq"],
        "report_no": row["report_no"],
        "project_name": row["project_name"],
        "client_name": row["client_name"] or "",
        "location_brief": row["location_brief"] or "",
        "purpose": row["purpose"] or "",
        "survey_date": row["survey_date"] or "",
        "issue_date": row["issue_date"] or "",
        "rounding_mode": row["rounding_mode"] or "round",
        "build_year": row["build_year"] or "",
        "property_attr": row["property_attr"] or "小区配套商业",
        "land_mode": row["land_mode"] or "出让",
        "land_usage": row["land_usage"] or "商服用地",
        "total_area": row["total_area"] or "0.00",
        "total_rent": row["total_rent"] or "0",
        "created_by": row["created_by"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if summary_only:
        try:
            items = json.loads(row["items_json"] or "[]")
        except ValueError:
            items = []
        base["item_count"] = len(items) if isinstance(items, list) else 0
        return base

    try:
        items_parsed = json.loads(row["items_json"] or "[]")
    except ValueError:
        items_parsed = []
    try:
        desc_parsed = json.loads(row["descriptions_json"] or "{}")
    except ValueError:
        desc_parsed = {}
    try:
        appraiser_ids_parsed = json.loads(row["appraiser_ids_json"] or "[]")
    except ValueError:
        appraiser_ids_parsed = []
    try:
        attachments_parsed = json.loads(row["attachments_json"] or "{}")
    except ValueError:
        attachments_parsed = {}

    base["items"] = items_parsed if isinstance(items_parsed, list) else []
    base["descriptions"] = desc_parsed if isinstance(desc_parsed, dict) else {}
    base["appraiser_ids"] = [int(x) for x in appraiser_ids_parsed if str(x).isdigit()] if isinstance(appraiser_ids_parsed, list) else []
    base["attachments"] = _enrich_report_attachments(attachments_parsed)
    return base


def get_report_org_settings(conn: sqlite3.Connection) -> dict[str, str]:
    setting_keys = [f"report_{k}" for k in DEFAULT_ORG_CONFIG] + ["report_org_license_img", "report_org_qual_img"]
    placeholders = ", ".join("?" for _ in setting_keys)
    rows = conn.execute(
        f"select key, value from site_settings where key in ({placeholders})",
        setting_keys,
    ).fetchall()
    stored = {r["key"]: r["value"] for r in rows}
    org: dict[str, str] = {}
    for k, default_val in DEFAULT_ORG_CONFIG.items():
        val = (stored.get(f"report_{k}") or "").strip()
        org[k] = val or default_val
    lic_name = Path((stored.get("report_org_license_img") or "").strip()).name
    qual_name = Path((stored.get("report_org_qual_img") or "").strip()).name
    org["org_license_img"] = lic_name
    org["org_license_url"] = f"/api/admin/report-preset-files/{quote(lic_name)}" if lic_name else ""
    org["org_qual_img"] = qual_name
    org["org_qual_url"] = f"/api/admin/report-preset-files/{quote(qual_name)}" if qual_name else ""
    return org


def seed_report_presets(conn: sqlite3.Connection) -> None:
    REPORT_PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = now_iso()
    for k, default_val in DEFAULT_ORG_CONFIG.items():
        conn.execute(
            "insert or ignore into site_settings (key, value, updated_at) values (?, ?, ?)",
            (f"report_{k}", default_val, timestamp),
        )

    seed_org_files = [
        ("report_org_license_img", "org_license.jpg", "preset_org_license.jpg"),
        ("report_org_qual_img", "org_qualification.jpg", "preset_org_qualification.jpg"),
    ]
    for setting_key, src_filename, dst_filename in seed_org_files:
        row = conn.execute("select value from site_settings where key = ?", (setting_key,)).fetchone()
        existing_val = (row["value"] if row else "").strip()
        src_path = PRESETS_SEED_DIR / src_filename
        dst_path = REPORT_PRESETS_DIR / dst_filename
        if not existing_val and src_path.is_file():
            if not dst_path.is_file():
                shutil.copyfile(src_path, dst_path)
            conn.execute(
                """
                insert into site_settings (key, value, updated_at) values (?, ?, ?)
                on conflict(key) do update set value = excluded.value, updated_at = excluded.updated_at
                """,
                (setting_key, dst_filename, timestamp),
            )
        elif existing_val and src_path.is_file():
            cur_dst = REPORT_PRESETS_DIR / Path(existing_val).name
            if not cur_dst.is_file() and existing_val == dst_filename:
                shutil.copyfile(src_path, cur_dst)

    seeded_flag = conn.execute("select value from site_settings where key = 'report_appraisers_seeded'").fetchone()
    appraiser_count = conn.execute("select count(*) from report_appraisers").fetchone()[0]
    if not seeded_flag and appraiser_count == 0:
        for idx, ap in enumerate(DEFAULT_SEED_APPRAISERS):
            src_path = PRESETS_SEED_DIR / ap["seed_file"]
            dst_name = f"preset_{ap['seed_file']}"
            dst_path = REPORT_PRESETS_DIR / dst_name
            cert_stored = ""
            if src_path.is_file():
                if not dst_path.is_file():
                    shutil.copyfile(src_path, dst_path)
                cert_stored = dst_name
            conn.execute(
                """
                insert into report_appraisers
                (name, reg_no, cert_stored_name, sort_order, status, created_at, updated_at)
                values (?, ?, ?, ?, 'active', ?, ?)
                """,
                (ap["name"], ap["reg_no"], cert_stored, 100 - idx * 10, timestamp, timestamp),
            )
        conn.execute(
            "insert or ignore into site_settings (key, value, updated_at) values ('report_appraisers_seeded', '1', ?)",
            (timestamp,),
        )


def ensure_columns(conn: sqlite3.Connection, table: str, definitions: list[tuple[str, str]]) -> None:
    existing = {row[1] for row in conn.execute(f"pragma table_info({table})").fetchall()}
    for col_name, col_def in definitions:
        if col_name not in existing:
            conn.execute(f"alter table {table} add column {col_name} {col_def}")


def init_db() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    UPLOAD_DIR.mkdir(exist_ok=True)
    MATERIALS_DIR.mkdir(parents=True, exist_ok=True)
    SUBMISSIONS_DIR.mkdir(parents=True, exist_ok=True)
    RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_FILES_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_PRESETS_DIR.mkdir(parents=True, exist_ok=True)

    with db() as conn:
        conn.executescript(
            """
            create table if not exists users (
                id integer primary key autoincrement,
                username text not null unique,
                password_hash text not null,
                role text not null default 'editor',
                display_name text not null default '',
                company text not null default '',
                phone text not null default '',
                user_type text not null default 'external',
                status text not null default 'active',
                review_note text not null default '',
                created_at text not null,
                updated_at text not null default ''
            );

            create table if not exists sessions (
                token text primary key,
                user_id integer not null,
                expires_at text not null,
                created_at text not null,
                foreign key(user_id) references users(id)
            );

            create table if not exists articles (
                id integer primary key autoincrement,
                title text not null,
                category text not null,
                published_at text not null,
                summary text not null default '',
                body text not null default '',
                external_url text not null default '',
                cover_image text not null default '',
                status text not null default 'draft',
                sort_order integer not null default 0,
                tag text not null default '',
                download_access text not null default 'paid',
                fee_amount text not null default '',
                fee_note text not null default '',
                created_at text not null,
                updated_at text not null
            );

            create table if not exists inquiries (
                id integer primary key autoincrement,
                name text not null,
                phone text not null,
                company text not null,
                topic text not null,
                message text not null,
                status text not null default 'new',
                source_ip text not null default '',
                created_at text not null,
                updated_at text not null
            );

            create table if not exists materials (
                id integer primary key autoincrement,
                title text not null,
                project_name text not null default '',
                category text not null default '响应文件',
                article_id integer,
                is_common integer not null default 0,
                summary text not null default '',
                original_name text not null,
                stored_name text not null,
                file_size integer not null default 0,
                status text not null default 'published',
                sort_order integer not null default 0,
                uploaded_by text not null default '',
                created_at text not null,
                updated_at text not null
            );

            create table if not exists article_materials (
                article_id integer not null,
                material_id integer not null,
                primary key (article_id, material_id)
            );

            create table if not exists submissions (
                id integer primary key autoincrement,
                user_id integer not null,
                username text not null,
                display_name text not null default '',
                company text not null default '',
                phone text not null default '',
                article_id integer,
                project_name text not null default '',
                note text not null default '',
                original_name text not null,
                stored_name text not null,
                file_size integer not null default 0,
                status text not null default 'submitted',
                review_note text not null default '',
                source_ip text not null default '',
                created_at text not null,
                updated_at text not null
            );

            create table if not exists site_settings (
                key text primary key,
                value text not null default '',
                updated_at text not null
            );

            create table if not exists article_access (
                id integer primary key autoincrement,
                user_id integer not null,
                article_id integer not null,
                source text not null default 'offline',
                granted_by text not null default '',
                note text not null default '',
                created_at text not null,
                unique(user_id, article_id)
            );

            create table if not exists payment_orders (
                id integer primary key autoincrement,
                order_no text not null unique,
                user_id integer not null,
                username text not null,
                display_name text not null default '',
                company text not null default '',
                phone text not null default '',
                article_id integer not null,
                amount text not null default '',
                channel text not null default 'offline',
                payer_note text not null default '',
                receipt_original_name text not null default '',
                receipt_stored_name text not null default '',
                file_size integer not null default 0,
                status text not null default 'pending',
                review_note text not null default '',
                reviewed_by text not null default '',
                source_ip text not null default '',
                created_at text not null,
                updated_at text not null,
                paid_at text not null default ''
            );

            create table if not exists download_logs (
                id integer primary key autoincrement,
                user_id integer not null,
                username text not null,
                display_name text not null default '',
                company text not null default '',
                phone text not null default '',
                material_id integer not null,
                material_title text not null,
                original_name text not null,
                source_ip text not null default '',
                downloaded_at text not null
            );

            create table if not exists report_appraisers (
                id integer primary key autoincrement,
                name text not null,
                reg_no text not null default '',
                cert_stored_name text not null default '',
                sort_order integer not null default 0,
                status text not null default 'active',
                created_at text not null,
                updated_at text not null
            );

            create table if not exists appraisal_reports (
                id integer primary key autoincrement,
                template_type text not null default 'rent_comparison',
                report_year text not null,
                report_seq text not null,
                report_no text not null,
                project_name text not null,
                client_name text not null default '',
                location_brief text not null default '',
                purpose text not null default '',
                survey_date text not null default '',
                issue_date text not null default '',
                rounding_mode text not null default 'round',
                build_year text not null default '',
                property_attr text not null default '小区配套商业',
                land_mode text not null default '出让',
                land_usage text not null default '商服用地',
                items_json text not null default '[]',
                descriptions_json text not null default '{}',
                appraiser_ids_json text not null default '[]',
                attachments_json text not null default '{}',
                total_area text not null default '0.00',
                total_rent text not null default '0',
                created_by text not null default '',
                created_at text not null,
                updated_at text not null
            );
            """
        )

        ensure_columns(
            conn,
            "users",
            [
                ("display_name", "text not null default ''"),
                ("company", "text not null default ''"),
                ("phone", "text not null default ''"),
                ("user_type", "text not null default 'external'"),
                ("status", "text not null default 'active'"),
                ("review_note", "text not null default ''"),
                ("updated_at", "text not null default ''"),
            ],
        )
        ensure_columns(
            conn,
            "materials",
            [
                ("is_common", "integer not null default 0"),
            ],
        )
        ensure_columns(
            conn,
            "articles",
            [
                ("download_access", "text not null default 'paid'"),
                ("fee_amount", "text not null default ''"),
                ("fee_note", "text not null default ''"),
                ("wx_draft_media_id", "text not null default ''"),
                ("wx_publish_id", "text not null default ''"),
                ("wx_synced_at", "text not null default ''"),
            ],
        )
        conn.execute(
            """
            insert or ignore into article_materials (article_id, material_id)
            select article_id, id from materials where article_id is not null and article_id > 0
            """
        )

        timestamp = now_iso()
        migrated_row = conn.execute(
            "select value from site_settings where key = 'manager_zhongxin_migrated_v1'"
        ).fetchone()

        if not migrated_row:
            mgr = conn.execute(
                "select id, display_name, company from users where role = 'super_admin' order by id asc limit 1"
            ).fetchone()
            if not mgr:
                mgr = conn.execute(
                    "select id, display_name, company from users where username in ('admin', ?) order by id asc limit 1",
                    (MANAGER_USERNAME,),
                ).fetchone()

            if mgr:
                conflict = conn.execute(
                    "select id from users where username = ? and id != ?",
                    (MANAGER_USERNAME, mgr["id"]),
                ).fetchone()
                if conflict:
                    conn.execute(
                        "update users set username = ?, updated_at = ? where id = ?",
                        (f"{MANAGER_USERNAME}_staff_{conflict['id']}", timestamp, conflict["id"]),
                    )
                next_display = (mgr["display_name"] or "").strip()
                if not next_display or next_display in {"admin", "系统管理员"}:
                    next_display = MANAGER_USERNAME
                next_company = (mgr["company"] or "").strip() or "山东众信"
                conn.execute(
                    """
                    update users
                    set username = ?, password_hash = ?, role = 'super_admin',
                        display_name = ?, company = ?, user_type = 'manager',
                        status = 'active', updated_at = ?
                    where id = ?
                    """,
                    (MANAGER_USERNAME, DEFAULT_MANAGER_PASSWORD_HASH, next_display, next_company, timestamp, mgr["id"]),
                )
                conn.execute("delete from sessions where user_id = ?", (mgr["id"],))
                conn.execute(
                    "update users set role = 'staff', user_type = 'internal', updated_at = ? where role = 'super_admin' and id != ?",
                    (timestamp, mgr["id"]),
                )
            else:
                env_pw = os.environ.get("CMS_ADMIN_PASSWORD", "").strip()
                pw_hash = hash_password(env_pw) if env_pw else DEFAULT_MANAGER_PASSWORD_HASH
                conn.execute(
                    """
                    insert into users
                    (username, password_hash, role, display_name, company, user_type, status, created_at, updated_at)
                    values (?, ?, 'super_admin', ?, '山东众信', 'manager', 'active', ?, ?)
                    """,
                    (MANAGER_USERNAME, pw_hash, MANAGER_USERNAME, timestamp, timestamp),
                )

            conn.execute(
                """
                update users
                set role = 'staff', user_type = 'internal', updated_at = ?
                where role != 'super_admin' and (role in ('staff', 'editor', 'admin') or user_type = 'internal')
                """,
                (timestamp,),
            )
            conn.execute(
                """
                update users
                set role = 'member', user_type = 'external', updated_at = ?
                where role not in ('super_admin', 'staff')
                """,
                (timestamp,),
            )
            conn.execute(
                """
                insert into site_settings (key, value, updated_at) values ('manager_zhongxin_migrated_v1', '1', ?)
                on conflict(key) do update set value = '1', updated_at = excluded.updated_at
                """,
                (timestamp,),
            )
        else:
            mgr = conn.execute("select id from users where role = 'super_admin' limit 1").fetchone()
            if not mgr:
                conn.execute(
                    """
                    insert into users
                    (username, password_hash, role, display_name, company, user_type, status, created_at, updated_at)
                    values (?, ?, 'super_admin', ?, '山东众信', 'manager', 'active', ?, ?)
                    """,
                    (MANAGER_USERNAME, DEFAULT_MANAGER_PASSWORD_HASH, MANAGER_USERNAME, timestamp, timestamp),
                )

        count = conn.execute("select count(*) from articles").fetchone()[0]
        if count == 0:
            seed_articles(conn)

        seed_report_presets(conn)


def seed_articles(conn: sqlite3.Connection) -> None:
    seed = [
        ("资产评估知识点系列短视频：机器设备重置成本法评估核心考点解析", "industry", "2026-07-21", "山东省资产评估协会发布机器设备重置成本法评估核心考点解析，帮助从业人员梳理相关评估知识。", "", "https://sdicpv.org.cn/page/kaoshipeixun/4255", "", "published", 100, "行业动态"),
        ("山东省资产评估协会召开第三届人才建设指导委员会第五次工作会议", "industry", "2026-07-21", "会议围绕资产评估师考试宣传、行业人才培育和高端人才梯队建设等议题展开研讨。", "", "https://sdicpv.org.cn/page/kaoshipeixun/4254", "", "published", 100, "行业动态"),
        ("资产评估知识点系列短视频：商业银行贷款评估迁移模型", "industry", "2026-07-20", "山东省资产评估协会发布商业银行贷款评估迁移模型知识内容，聚焦金融资产评估专业实践。", "", "https://sdicpv.org.cn/page/kaoshipeixun/4251", "", "published", 100, "行业动态"),
        ("汇聚行业专业力量 助力金融立法完善——山东省资产评估协会召开专题研讨会", "industry", "2026-07-15", "山东评协组织召开金融法草案意见建议专题研讨会，围绕第三方机构执业规范、权责边界和风险防控建言。", "", "https://sdicpv.org.cn/page/huiyuanfuwu/4234", "", "published", 100, "行业动态"),
        ("山东评协启动2026年资产评估机构联合监督检查工作", "industry", "2026-07-08", "山东评协配合省财政厅启动年度联合监督检查，全省共选定49家资产评估机构开展行业体检。", "", "https://news.10jqka.com.cn/20260708/c678040451.shtml", "", "published", 100, "行业动态"),
        ("莱芜区大宗优质房产推介！", "wechat", "2026-04-26", "围绕莱芜区大宗优质房产资源发布推介信息，为意向合作方、投资方和资产处置需求提供项目线索。", "", "https://mp.weixin.qq.com/s/z5ixXhYEv4VPl5d4dxmNPw", "", "published", 100, "房产推介"),
        ("资产处置拍卖公告：涉诉财物公开处置服务启动", "auction", "2026-04-20", "围绕涉诉财物、车辆设备和资产处置需求，提供公开拍卖与流程协同服务。", "", "", "", "published", 90, "公告"),
        ("车辆及设备类标的拍卖资料征集与展示安排", "auction", "2026-04-12", "面向车辆、设备类标的开展资料征集、核验和展示安排。", "", "", "", "published", 80, "公告"),
        ("司法辅助拍卖项目委托流程及资料清单提示", "auction", "2026-03-28", "提示司法辅助拍卖项目的委托流程、资料清单和前期核验要点。", "", "", "", "published", 70, "提示"),
        ("涉诉财物价格评估中现场勘验的重要性", "industry", "2026-04-18", "现场勘验、资料核验和市场信息共同影响涉诉财物价格评估成果质量。", "", "", "", "published", 90, "观察"),
        ("征迁补偿评估如何提高资料完整性和复核效率", "industry", "2026-04-05", "围绕征迁补偿评估中的资料准备、现场确认和成果复核提出实务观察。", "", "", "", "published", 80, "评估"),
        ("资产处置项目合作机构征集：评估、拍卖、咨询协同服务", "investment", "2026-04-15", "面向资产处置项目合作机构，征集评估、拍卖、咨询等协同服务资源。", "", "", "", "published", 90, "其他"),
        ("产权交易及拍卖标的信息发布合作需求征集", "investment", "2026-04-02", "围绕产权交易和拍卖标的信息发布开展合作需求征集。", "", "", "", "published", 80, "产权"),
        ("济泰高速公路泰安段地上附着物和构筑物评估", "case", "2026-03-18", "围绕重点工程建设过程中的地上附着物、构筑物等价值判断事项，提供第三方评估支持。", "", "", "", "published", 70, "交通工程"),
        ("济泰高速公路“三改”工程评估", "case", "2026-03-12", "结合项目资料和现场情况，对相关资产及补偿事项进行评估，为工程实施提供参考依据。", "", "", "", "published", 60, "工程评估"),
        ("泰安环山路东延工程评估", "case", "2026-03-06", "在城市道路建设与改扩建过程中，参与相关资产价值评估工作。", "", "", "", "published", 50, "城市建设"),
        ("山东科大泰山科技学院征迁工程评估", "case", "2026-02-26", "服务教育机构相关征迁和资产处置场景，围绕资料核验、现场勘查和价值测算形成专业成果。", "", "", "", "published", 40, "征迁服务"),
        ("京台高速公路泰安段改扩建工程评估", "case", "2026-02-18", "面向高速公路改扩建项目中的补偿和价值认定需求，提供规范、客观的评估服务。", "", "", "", "published", 30, "交通工程"),
        ("新泰市植物园地上物评估", "case", "2026-02-12", "根据地上物类型和委托需求开展价值评估，支持项目管理、补偿确认和后续处置安排。", "", "", "", "published", 20, "资产评估"),
    ]
    timestamp = now_iso()
    conn.executemany(
        """
        insert into articles
        (title, category, published_at, summary, body, external_url, cover_image, status, sort_order, tag, created_at, updated_at)
        values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [(*row, timestamp, timestamp) for row in seed],
    )


class CMSHandler(SimpleHTTPRequestHandler):
    server_version = "ZhongxinCMS/1.0"

    def is_blocked_static_path(self, route: str) -> bool:
        cleaned = unquote(route).lstrip("/")
        if not cleaned:
            return False
        parts = [part.lower() for part in Path(cleaned).parts]
        if not parts:
            return False
        first = parts[0]
        if first in {"data", "report_assets", "miniprogram", ".git", "__pycache__"} or first.startswith("."):
            return True
        lower = cleaned.lower()
        if lower.endswith((".py", ".pyc", ".db", ".sqlite", ".sqlite3", ".log", ".err", ".out", ".env")):
            return True
        return False

    def translate_path(self, path: str) -> str:
        parsed = urlparse(path)
        route = unquote(parsed.path)
        if route == "/admin":
            route = "/admin.html"
        elif route == "/article":
            route = "/article.html"
        elif route == "/login":
            route = "/login.html"
        elif route == "/materials":
            route = "/materials.html"
        relative = route.lstrip("/") or "index.html"
        return str((ROOT / relative).resolve())

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def client_ip(self) -> str:
        forwarded = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        return (self.headers.get("X-Real-IP") or forwarded or self.client_address[0] or "").strip()

    def session_cookie_header(self, token: str, max_age: int) -> str:
        proto = (self.headers.get("X-Forwarded-Proto") or "").lower()
        secure_flag = "; Secure" if proto == "https" else ""
        return f"cms_session={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={max_age}{secure_flag}"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if self.is_blocked_static_path(parsed.path):
            self.send_error(404)
            return
        if parsed.path in ("/", "/index.html"):
            self.handle_home()
            return
        if parsed.path == "/sitemap.xml":
            self.handle_sitemap()
            return
        if parsed.path == "/api/articles":
            self.handle_public_articles(parsed)
            return
        if re.fullmatch(r"/api/articles/\d+/materials\.zip", parsed.path):
            article_id = int(parsed.path.split("/")[3])
            self.handle_download_article_materials_zip(article_id)
            return
        if parsed.path.startswith("/api/articles/"):
            self.handle_public_article(parsed.path)
            return
        if parsed.path in ("/api/auth/me", "/api/admin/me"):
            self.handle_me()
            return
        if parsed.path == "/api/materials":
            self.handle_public_materials(parsed)
            return
        if re.fullmatch(r"/api/materials/\d+/download", parsed.path):
            material_id = int(parsed.path.split("/")[3])
            self.handle_download_material(material_id, parsed)
            return
        if parsed.path == "/api/payments":
            self.handle_my_payments(parsed)
            return
        if re.fullmatch(r"/api/payments/\d+/receipt", parsed.path):
            pay_id = int(parsed.path.split("/")[3])
            self.handle_download_payment_receipt(pay_id)
            return
        if parsed.path == "/api/submissions":
            self.handle_my_submissions(parsed)
            return
        if re.fullmatch(r"/api/submissions/\d+/download", parsed.path):
            sub_id = int(parsed.path.split("/")[3])
            self.handle_download_submission(sub_id)
            return
        if parsed.path == "/api/admin/articles":
            self.handle_admin_articles(parsed)
            return
        if parsed.path == "/api/admin/article-templates":
            self.handle_admin_get_article_templates()
            return
        if parsed.path == "/api/admin/wechat-oa/settings":
            self.handle_admin_get_wechat_oa_settings()
            return
        if parsed.path == "/api/admin/wechat-oa/status":
            self.handle_admin_get_wechat_oa_status()
            return
        if parsed.path == "/api/admin/inquiries":
            self.handle_admin_inquiries(parsed)
            return
        if parsed.path == "/api/admin/materials":
            self.handle_admin_materials(parsed)
            return
        if parsed.path == "/api/admin/submissions":
            self.handle_admin_submissions(parsed)
            return
        if parsed.path == "/api/admin/submissions/export.zip":
            self.handle_admin_export_submissions_zip(parsed)
            return
        if parsed.path == "/api/admin/payment-settings":
            self.handle_admin_get_payment_settings()
            return
        if parsed.path == "/api/admin/payments":
            self.handle_admin_payments(parsed)
            return
        if parsed.path == "/api/admin/article-access":
            self.handle_admin_article_access(parsed)
            return
        if parsed.path == "/api/admin/users":
            self.handle_admin_users(parsed)
            return
        if parsed.path == "/api/admin/download-logs":
            self.handle_admin_download_logs(parsed)
            return
        if parsed.path == "/api/admin/report-presets":
            self.handle_admin_get_report_presets()
            return
        if parsed.path.startswith("/api/admin/report-preset-files/"):
            filename = unquote(parsed.path[len("/api/admin/report-preset-files/"):])
            self.handle_admin_serve_report_file(REPORT_PRESETS_DIR, filename)
            return
        if parsed.path.startswith("/api/admin/report-files/"):
            filename = unquote(parsed.path[len("/api/admin/report-files/"):])
            self.handle_admin_serve_report_file(REPORT_FILES_DIR, filename)
            return
        if parsed.path == "/api/admin/reports":
            self.handle_admin_list_reports(parsed)
            return
        if re.fullmatch(r"/api/admin/reports/\d+/export\.docx", parsed.path):
            report_id = int(parsed.path.split("/")[4])
            self.handle_admin_export_report_docx(report_id)
            return
        if re.fullmatch(r"/api/admin/reports/\d+", parsed.path):
            report_id = int(parsed.path.split("/")[4])
            self.handle_admin_get_report(report_id)
            return
        super().do_GET()

    def do_HEAD(self) -> None:
        parsed = urlparse(self.path)
        if self.is_blocked_static_path(parsed.path):
            self.send_error(404)
            return
        if parsed.path in ("/", "/index.html"):
            self.handle_home(head_only=True)
            return
        if parsed.path == "/sitemap.xml":
            self.handle_sitemap(head_only=True)
            return
        super().do_HEAD()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/api/auth/login", "/api/admin/login"):
            self.handle_login()
            return
        if parsed.path in ("/api/auth/logout", "/api/admin/logout"):
            self.handle_logout()
            return
        if parsed.path == "/api/auth/register":
            self.handle_register()
            return
        if parsed.path in ("/api/auth/password", "/api/admin/password"):
            self.handle_change_password()
            return
        if parsed.path == "/api/admin/articles":
            self.handle_save_article()
            return
        if parsed.path == "/api/admin/articles/quick-publish":
            self.handle_admin_quick_publish_article()
            return
        if re.fullmatch(r"/api/admin/articles/\d+/sync-wechat", parsed.path):
            article_id = int(parsed.path.split("/")[4])
            self.handle_admin_sync_article_wechat(article_id)
            return
        if parsed.path == "/api/admin/article-templates/render":
            self.handle_admin_render_article_template()
            return
        if parsed.path == "/api/admin/wechat-oa/test":
            self.handle_admin_test_wechat_oa()
            return
        if parsed.path == "/api/admin/upload":
            self.handle_upload()
            return
        if parsed.path == "/api/admin/materials":
            self.handle_admin_save_material()
            return
        if re.fullmatch(r"/api/admin/materials/\d+", parsed.path):
            self.handle_admin_save_material(self.article_id_from_path(parsed.path))
            return
        if parsed.path == "/api/admin/users":
            self.handle_admin_create_user()
            return
        if parsed.path == "/api/admin/article-access":
            self.handle_admin_grant_article_access()
            return
        if parsed.path == "/api/admin/report-presets":
            self.handle_admin_save_report_presets()
            return
        if parsed.path == "/api/admin/report-appraisers":
            self.handle_admin_save_report_appraiser()
            return
        if re.fullmatch(r"/api/admin/report-appraisers/\d+", parsed.path):
            self.handle_admin_save_report_appraiser(self.article_id_from_path(parsed.path))
            return
        if parsed.path == "/api/admin/report-files":
            self.handle_admin_upload_report_files()
            return
        if parsed.path == "/api/admin/reports/draft-descriptions":
            self.handle_admin_draft_report_descriptions()
            return
        if parsed.path == "/api/admin/reports":
            self.handle_admin_save_report()
            return
        if parsed.path == "/api/payments":
            self.handle_submit_payment()
            return
        if parsed.path == "/api/submissions":
            self.handle_upload_submission()
            return
        if parsed.path == "/api/inquiries":
            self.handle_submit_inquiry()
            return
        self.not_found()

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/admin/articles/"):
            self.handle_save_article(self.article_id_from_path(parsed.path))
            return
        if parsed.path.startswith("/api/admin/inquiries/"):
            self.handle_update_inquiry(self.article_id_from_path(parsed.path))
            return
        if parsed.path.startswith("/api/admin/materials/"):
            self.handle_admin_update_material(self.article_id_from_path(parsed.path))
            return
        if parsed.path.startswith("/api/admin/users/"):
            self.handle_admin_update_user(self.article_id_from_path(parsed.path))
            return
        if parsed.path.startswith("/api/admin/submissions/"):
            self.handle_admin_review_submission(self.article_id_from_path(parsed.path))
            return
        if parsed.path == "/api/admin/payment-settings":
            self.handle_admin_save_payment_settings()
            return
        if parsed.path == "/api/admin/wechat-oa/settings":
            self.handle_admin_save_wechat_oa_settings()
            return
        if parsed.path.startswith("/api/admin/payments/"):
            self.handle_admin_review_payment(self.article_id_from_path(parsed.path))
            return
        if parsed.path == "/api/admin/report-presets":
            self.handle_admin_save_report_presets()
            return
        if re.fullmatch(r"/api/admin/reports/\d+", parsed.path):
            self.handle_admin_save_report(self.article_id_from_path(parsed.path))
            return
        self.not_found()

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/submissions/"):
            self.handle_delete_submission(self.article_id_from_path(parsed.path))
            return
        if parsed.path.startswith("/api/admin/articles/"):
            article_id = self.article_id_from_path(parsed.path)
            if not article_id:
                self.error_json(400, "无效文章 ID")
                return
            if not self.require_admin():
                return
            with db() as conn:
                conn.execute("delete from article_materials where article_id = ?", (article_id,))
                conn.execute("delete from article_access where article_id = ?", (article_id,))
                conn.execute("delete from articles where id = ?", (article_id,))
            self.write_json({"ok": True})
            return
        if parsed.path.startswith("/api/admin/inquiries/"):
            inquiry_id = self.article_id_from_path(parsed.path)
            if not inquiry_id:
                self.error_json(400, "无效需求 ID")
                return
            if not self.require_admin():
                return
            with db() as conn:
                conn.execute("delete from inquiries where id = ?", (inquiry_id,))
            self.write_json({"ok": True})
            return
        if parsed.path.startswith("/api/admin/materials/"):
            self.handle_admin_delete_material(self.article_id_from_path(parsed.path))
            return
        if parsed.path.startswith("/api/admin/users/"):
            self.handle_admin_delete_user(self.article_id_from_path(parsed.path))
            return
        if parsed.path.startswith("/api/admin/submissions/"):
            self.handle_admin_delete_submission(self.article_id_from_path(parsed.path))
            return
        if parsed.path.startswith("/api/admin/payments/"):
            self.handle_admin_delete_payment(self.article_id_from_path(parsed.path))
            return
        if parsed.path.startswith("/api/admin/article-access/"):
            self.handle_admin_revoke_article_access(self.article_id_from_path(parsed.path))
            return
        if re.fullmatch(r"/api/admin/report-appraisers/\d+", parsed.path):
            self.handle_admin_delete_report_appraiser(self.article_id_from_path(parsed.path))
            return
        if re.fullmatch(r"/api/admin/reports/\d+", parsed.path):
            self.handle_admin_delete_report(self.article_id_from_path(parsed.path))
            return
        self.not_found()

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        data = self.rfile.read(length)
        return json.loads(data.decode("utf-8"))

    def write_json(self, payload: object, status: int = 200) -> None:
        body = json_bytes(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def write_text(
        self,
        body: str,
        content_type: str,
        status: int = 200,
        head_only: bool = False,
        cache_control: str | None = None,
    ) -> None:
        encoded = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        if cache_control:
            self.send_header("Cache-Control", cache_control)
        self.end_headers()
        if not head_only:
            self.wfile.write(encoded)

    def handle_home(self, head_only: bool = False) -> None:
        try:
            body = build_home_html()
        except Exception as exc:
            print(f"Home SSR fallback: {exc}")
            super().do_HEAD() if head_only else super().do_GET()
            return
        self.write_text(body, "text/html", head_only=head_only, cache_control="no-cache")

    def error_json(self, status: int, message: str) -> None:
        self.write_json({"ok": False, "message": message}, status)

    def not_found(self) -> None:
        self.error_json(404, "接口不存在")

    def get_session_token(self) -> str:
        auth = (self.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
            if token:
                return token
        header_token = (self.headers.get("X-Session-Token") or "").strip()
        if header_token:
            return header_token
        raw = self.headers.get("Cookie", "")
        jar = cookies.SimpleCookie(raw)
        if "cms_session" not in jar:
            return ""
        return jar["cms_session"].value

    def current_user(self) -> sqlite3.Row | None:
        token = self.get_session_token()
        if not token:
            return None
        with db() as conn:
            row = conn.execute(
                """
                select users.* from sessions
                join users on users.id = sessions.user_id
                where sessions.token = ? and sessions.expires_at > ? and users.status = 'active'
                """,
                (token, now_iso()),
            ).fetchone()
        return row

    def require_user(self) -> sqlite3.Row | None:
        user = self.current_user()
        if not user:
            self.error_json(401, "请先登录")
            return None
        return user

    def require_admin(self) -> sqlite3.Row | None:
        user = self.require_user()
        if not user:
            return None
        if user["role"] not in ADMIN_ROLES:
            self.error_json(403, "当前账号无管理后台权限")
            return None
        return user

    def require_manager(self) -> sqlite3.Row | None:
        user = self.require_user()
        if not user:
            return None
        if user["role"] != MANAGER_ROLE:
            self.error_json(403, "仅管理人员可执行此操作")
            return None
        return user

    def handle_public_articles(self, parsed) -> None:
        qs = parse_qs(parsed.query)
        category = qs.get("category", [""])[0]
        status = qs.get("status", ["published"])[0]
        limit = positive_int(qs.get("limit", ["50"])[0], 50, 100)
        page_size = positive_int(qs.get("page_size", [str(limit)])[0], limit, 100)
        page = positive_int(qs.get("page", ["1"])[0], 1)
        tag = qs.get("tag", [""])[0]
        exclude_categories = [
            item.strip()
            for item in qs.get("exclude_category", [""])[0].split(",")
            if item.strip()
        ]
        offset = (page - 1) * page_size

        where = ["status = ?"]
        values: list[object] = [status]
        if category:
            where.append("category = ?")
            values.append(category)
        if category == "investment" and tag == "其他":
            where.append("(tag = ? or tag not in (?, ?, ?, ?, ?, ?))")
            values.extend(["其他", "房地产", "车辆", "物资设备", "产权", "租赁权", "其他"])
        elif tag:
            where.append("tag = ?")
            values.append(tag)
        if exclude_categories:
            placeholders = ", ".join("?" for _ in exclude_categories)
            where.append(f"category not in ({placeholders})")
            values.extend(exclude_categories)

        with db() as conn:
            total = conn.execute(
                f"select count(*) from articles where {' and '.join(where)}",
                values,
            ).fetchone()[0]
            total_pages = max((total + page_size - 1) // page_size, 1)
            page = min(page, total_pages)
            offset = (page - 1) * page_size
            rows = conn.execute(
                f"""
                select * from articles
                where {' and '.join(where)}
                order by date(published_at) desc, sort_order desc, id desc
                limit ? offset ?
                """,
                [*values, page_size, offset],
            ).fetchall()
        self.write_json({
            "ok": True,
            "articles": [article_row_to_dict(row) for row in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        })

    def handle_public_article(self, path: str) -> None:
        article_id = self.article_id_from_path(path)
        if not article_id:
            self.error_json(400, "无效文章 ID")
            return
        with db() as conn:
            row = conn.execute("select * from articles where id = ? and status = 'published'", (article_id,)).fetchone()
        if not row:
            self.error_json(404, "文章不存在或未发布")
            return
        self.write_json({"ok": True, "article": article_row_to_dict(row)})

    def handle_sitemap(self, head_only: bool = False) -> None:
        static_pages = [
            ("", "weekly", "1.0"),
            ("about.html", "monthly", "0.8"),
            ("services.html", "monthly", "0.8"),
            ("insights.html", "daily", "0.9"),
            ("monitor.html", "monthly", "0.7"),
            ("contact.html", "monthly", "0.6"),
        ]
        urls = [
            (
                SITE_URL + (f"/{path}" if path else "/"),
                "",
                changefreq,
                priority,
            )
            for path, changefreq, priority in static_pages
        ]
        with db() as conn:
            rows = conn.execute(
                """
                select id, published_at, updated_at
                from articles
                where status = 'published' and trim(external_url) = ''
                order by date(published_at) desc, id desc
                """
            ).fetchall()
        urls.extend(
            (
                f"{SITE_URL}/article.html?id={row['id']}",
                (row["updated_at"] or row["published_at"] or "")[:10],
                "monthly",
                "0.7",
            )
            for row in rows
        )
        entries = []
        for loc, lastmod, changefreq, priority in urls:
            lastmod_xml = f"\n    <lastmod>{escape(lastmod)}</lastmod>" if lastmod else ""
            entries.append(
                "  <url>\n"
                f"    <loc>{escape(loc)}</loc>{lastmod_xml}\n"
                f"    <changefreq>{changefreq}</changefreq>\n"
                f"    <priority>{priority}</priority>\n"
                "  </url>"
            )
        body = '<?xml version="1.0" encoding="UTF-8"?>\n'
        body += '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        body += "\n".join(entries)
        body += "\n</urlset>\n"
        self.write_text(body, "application/xml", head_only=head_only)

    def handle_me(self) -> None:
        user = self.current_user()
        if not user:
            self.write_json({"ok": True, "user": None})
            return
        self.write_json({"ok": True, "user": user_row_to_dict(user)})

    def handle_admin_articles(self, parsed) -> None:
        if not self.require_admin():
            return
        qs = parse_qs(parsed.query)
        category = qs.get("category", [""])[0]
        status = qs.get("status", [""])[0]
        where: list[str] = []
        values: list[object] = []
        if category:
            where.append("category = ?")
            values.append(category)
        if status:
            where.append("status = ?")
            values.append(status)
        clause = "where " + " and ".join(where) if where else ""
        with db() as conn:
            rows = conn.execute(
                f"select * from articles {clause} order by date(published_at) desc, sort_order desc, id desc",
                values,
            ).fetchall()
            mat_map = article_material_ids_map(conn, [row["id"] for row in rows])
        articles = []
        for row in rows:
            item = article_row_to_dict(row)
            item["material_ids"] = mat_map.get(row["id"], [])
            articles.append(item)
        self.write_json({"ok": True, "articles": articles})

    def handle_submit_inquiry(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 32 * 1024:
            self.error_json(400, "提交内容无效")
            return
        payload = self.read_json()
        if payload.get("website"):
            self.write_json({"ok": True, "message": "提交成功。"})
            return

        name = (payload.get("name") or "").strip()
        phone = (payload.get("phone") or "").strip()
        company = (payload.get("company") or "").strip()
        topic = (payload.get("topic") or "").strip()
        message = (payload.get("message") or "").strip()
        if not all([name, phone, company, topic, message]):
            self.error_json(400, "请完整填写需求信息")
            return
        if len(name) > 50 or len(phone) > 30 or len(company) > 120 or len(topic) > 50 or len(message) > 2000:
            self.error_json(400, "提交内容过长，请精简后重试")
            return
        if not re.fullmatch(r"[0-9+\-\s]{6,20}", phone):
            self.error_json(400, "联系电话格式不正确")
            return

        source_ip = self.headers.get("X-Real-IP") or self.client_address[0]
        now = datetime.now(timezone.utc)
        last_submission = INQUIRY_LAST_SUBMISSION.get(source_ip)
        if last_submission and now - last_submission < timedelta(seconds=30):
            self.error_json(429, "提交过于频繁，请稍后再试")
            return
        INQUIRY_LAST_SUBMISSION[source_ip] = now

        timestamp = now_iso()
        with db() as conn:
            cur = conn.execute(
                """
                insert into inquiries
                (name, phone, company, topic, message, status, source_ip, created_at, updated_at)
                values (?, ?, ?, ?, ?, 'new', ?, ?, ?)
                """,
                (name, phone, company, topic, message, source_ip, timestamp, timestamp),
            )
            inquiry_id = cur.lastrowid
        self.notify_inquiry({
            "id": inquiry_id,
            "name": name,
            "phone": phone,
            "company": company,
            "topic": topic,
            "message": message,
        })
        self.write_json({"ok": True, "message": "提交成功，我们会尽快与您联系。"})

    def notify_inquiry(self, inquiry: dict) -> None:
        host = os.environ.get("SMTP_HOST", "").strip()
        username = os.environ.get("SMTP_USERNAME", "").strip()
        password = os.environ.get("SMTP_PASSWORD", "")
        if not host or not username or not password:
            return
        recipient = (
            os.environ.get("INQUIRY_REAL_ESTATE_EMAIL", "sdtaxtzx@163.com")
            if inquiry["topic"] == "房地产土地评估测绘"
            else os.environ.get("INQUIRY_PRICE_EMAIL", "zxpgpm@163.com")
        )
        email = EmailMessage()
        email["Subject"] = f"官网新需求：{inquiry['topic']} - {inquiry['name']}"
        email["From"] = os.environ.get("SMTP_FROM", username)
        email["To"] = recipient
        email.set_content(
            f"需求编号：{inquiry['id']}\n"
            f"姓名：{inquiry['name']}\n"
            f"电话：{inquiry['phone']}\n"
            f"单位：{inquiry['company']}\n"
            f"咨询事项：{inquiry['topic']}\n\n"
            f"留言：\n{inquiry['message']}\n"
        )
        try:
            port = int(os.environ.get("SMTP_PORT", "465"))
            with smtplib.SMTP_SSL(host, port, timeout=10) as smtp:
                smtp.login(username, password)
                smtp.send_message(email)
        except Exception as exc:
            print(f"Inquiry email notification failed: {exc}")

    def handle_admin_inquiries(self, parsed) -> None:
        if not self.require_admin():
            return
        qs = parse_qs(parsed.query)
        status = qs.get("status", [""])[0]
        where = "where status = ?" if status in INQUIRY_STATUSES else ""
        values = [status] if where else []
        with db() as conn:
            rows = conn.execute(
                f"select * from inquiries {where} order by datetime(created_at) desc, id desc",
                values,
            ).fetchall()
        self.write_json({"ok": True, "inquiries": [inquiry_row_to_dict(row) for row in rows]})

    def handle_update_inquiry(self, inquiry_id: int | None) -> None:
        if not inquiry_id:
            self.error_json(400, "无效需求 ID")
            return
        if not self.require_admin():
            return
        payload = self.read_json()
        status = payload.get("status") or ""
        if status not in INQUIRY_STATUSES:
            self.error_json(400, "需求状态不正确")
            return
        with db() as conn:
            conn.execute(
                "update inquiries set status = ?, updated_at = ? where id = ?",
                (status, now_iso(), inquiry_id),
            )
            row = conn.execute("select * from inquiries where id = ?", (inquiry_id,)).fetchone()
        if not row:
            self.error_json(404, "需求不存在")
            return
        self.write_json({"ok": True, "inquiry": inquiry_row_to_dict(row)})

    def is_login_rate_limited(self, key: str) -> bool:
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(minutes=10)
        recent = [ts for ts in LOGIN_FAILURES.get(key, []) if ts > cutoff]
        LOGIN_FAILURES[key] = recent
        return len(recent) >= 8

    def record_login_failure(self, key: str) -> None:
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(minutes=10)
        recent = [ts for ts in LOGIN_FAILURES.get(key, []) if ts > cutoff]
        recent.append(now)
        LOGIN_FAILURES[key] = recent

    def handle_login(self) -> None:
        payload = self.read_json()
        account = (payload.get("username") or "").strip()
        password = payload.get("password") or ""
        if not account or not password:
            self.error_json(400, "请输入账号/手机号和密码")
            return
        ip = self.client_ip()
        ip_key = f"ip:{ip}"
        acct_key = f"acct:{ip}:{account.lower()}"
        if self.is_login_rate_limited(ip_key) or self.is_login_rate_limited(acct_key):
            self.error_json(429, "登录失败次数过多，请 10 分钟后再试")
            return

        with db() as conn:
            user = conn.execute(
                "select * from users where username = ? or (phone != '' and phone = ?) limit 1",
                (account, account),
            ).fetchone()
            if not user or not verify_password(password, user["password_hash"]):
                self.record_login_failure(ip_key)
                self.record_login_failure(acct_key)
                self.error_json(401, "账号或密码错误")
                return
            user_status = user["status"] or "active"
            if user_status == "pending":
                self.error_json(403, "您的注册申请正在等待管理员审核，审核通过后即可登录下载资料。如有加急需求请联系 15963107578。")
                return
            if user_status == "rejected":
                note = (user["review_note"] or "").strip()
                reason = f"（原因：{note}）" if note else ""
                self.error_json(403, f"您的注册申请未通过审核{reason}，如有疑问请联系 15963107578。")
                return
            if user_status != "active":
                self.error_json(403, "该账号已被停用，如有疑问请联系管理员（15963107578）。")
                return

            LOGIN_FAILURES.pop(acct_key, None)
            token = secrets.token_urlsafe(32)
            expires = datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS)
            conn.execute(
                "insert into sessions (token, user_id, expires_at, created_at) values (?, ?, ?, ?)",
                (token, user["id"], expires.replace(microsecond=0).isoformat(), now_iso()),
            )
        user_info = user_row_to_dict(user)
        redirect_to = "/admin" if user_info["is_admin"] else "/materials"
        resp_payload: dict[str, object] = {"ok": True, "user": user_info, "redirect": redirect_to}
        if (self.headers.get("X-Client-Type") or "").strip().lower() == "miniprogram":
            resp_payload["token"] = token
        body = json_bytes(resp_payload)
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Set-Cookie", self.session_cookie_header(token, SESSION_SECONDS))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_register(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 16 * 1024:
            self.error_json(400, "提交内容无效")
            return
        payload = self.read_json()
        if payload.get("website"):
            self.write_json({"ok": True, "message": "注册申请已提交，请等待管理员审核。"})
            return

        company = (payload.get("company") or "").strip()
        display_name = (payload.get("display_name") or "").strip()
        phone = re.sub(r"\s+", "", (payload.get("phone") or "").strip())
        password = payload.get("password") or ""
        user_type = "external"

        if not company or not display_name or not phone or not password:
            self.error_json(400, "请完整填写单位名称、姓名、手机号和密码")
            return
        if len(company) > 120 or len(display_name) > 50:
            self.error_json(400, "单位名称或姓名过长")
            return
        if not re.fullmatch(r"1[3-9]\d{9}", phone):
            self.error_json(400, "请输入正确的 11 位手机号码")
            return
        if len(password) < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
            self.error_json(400, "登录密码至少 8 位，并同时包含字母和数字")
            return

        source_ip = self.client_ip()
        now = datetime.now(timezone.utc)
        last_reg = REGISTER_LAST_SUBMISSION.get(source_ip)
        if last_reg and now - last_reg < timedelta(seconds=30):
            self.error_json(429, "提交过于频繁，请稍后再试")
            return

        timestamp = now_iso()
        with db() as conn:
            existing = conn.execute(
                "select id, status from users where username = ? or phone = ? limit 1",
                (phone, phone),
            ).fetchone()
            if existing:
                if existing["status"] == "pending":
                    self.error_json(409, "该手机号已提交注册申请，正在等待管理员审核，请勿重复注册。")
                    return
                if existing["status"] == "active":
                    self.error_json(409, "该手机号已注册并通过审核，请直接登录。")
                    return
                self.error_json(409, "该手机号已有注册记录，请联系管理员（15963107578）协助处理。")
                return
            conn.execute(
                """
                insert into users
                (username, password_hash, role, display_name, company, phone, user_type, status, review_note, created_at, updated_at)
                values (?, ?, 'member', ?, ?, ?, ?, 'pending', '', ?, ?)
                """,
                (phone, hash_password(password), display_name, company, phone, user_type, timestamp, timestamp),
            )
        REGISTER_LAST_SUBMISSION[source_ip] = now
        self.write_json({
            "ok": True,
            "message": "注册申请已提交，工作人员审核通过后即可使用手机号登录参与投标、拍卖业务。",
        })

    def handle_logout(self) -> None:
        token = self.get_session_token()
        if token:
            with db() as conn:
                conn.execute("delete from sessions where token = ?", (token,))
        body = json_bytes({"ok": True})
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Set-Cookie", self.session_cookie_header("", 0))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_change_password(self) -> None:
        user = self.require_user()
        if not user:
            return
        payload = self.read_json()
        old_password = payload.get("old_password") or ""
        new_password = payload.get("new_password") or ""
        min_len = 8
        if len(new_password) < min_len or not re.search(r"[A-Za-z]", new_password) or not re.search(r"\d", new_password):
            self.error_json(400, f"新密码至少 {min_len} 位，并同时包含字母和数字")
            return
        if old_password == new_password:
            self.error_json(400, "新密码不能与当前密码相同")
            return
        if not verify_password(old_password, user["password_hash"]):
            self.error_json(400, "原密码错误")
            return
        current_token = self.get_session_token()
        with db() as conn:
            conn.execute(
                "update users set password_hash = ?, updated_at = ? where id = ?",
                (hash_password(new_password), now_iso(), user["id"]),
            )
            conn.execute("delete from sessions where user_id = ? and token != ?", (user["id"], current_token))
        self.write_json({"ok": True})

    def fetch_materials_for_article(
        self,
        conn: sqlite3.Connection,
        article_id: int,
        include_archived: bool = False,
    ) -> tuple[sqlite3.Row | None, list[sqlite3.Row]]:
        article = conn.execute(
            "select id, title, category, status, download_access, fee_amount, fee_note from articles where id = ?",
            (article_id,),
        ).fetchone()
        if not article:
            return None, []
        status_clause = "" if include_archived else "and m.status = 'published'"
        include_common = article["category"] == "auction"
        if include_common:
            rows = conn.execute(
                f"""
                select distinct m.*,
                    case when am.article_id is not null then 0 else 1 end as common_rank
                from materials m
                left join article_materials am on am.material_id = m.id and am.article_id = ?
                where (am.article_id is not null or m.is_common = 1) {status_clause}
                order by common_rank asc, m.sort_order desc, datetime(m.updated_at) desc, m.id desc
                """,
                (article_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                f"""
                select distinct m.*
                from materials m
                join article_materials am on am.material_id = m.id
                where am.article_id = ? {status_clause}
                order by m.sort_order desc, datetime(m.updated_at) desc, m.id desc
                """,
                (article_id,),
            ).fetchall()
        return article, rows

    def user_has_article_download_access(
        self,
        conn: sqlite3.Connection,
        user: sqlite3.Row | None,
        article: sqlite3.Row,
    ) -> bool:
        if not user:
            return False
        if user["role"] in ADMIN_ROLES:
            return True
        mode = (article["download_access"] or "paid").strip()
        if mode == "free":
            return True
        found = conn.execute(
            "select 1 from article_access where user_id = ? and article_id = ? limit 1",
            (user["id"], article["id"]),
        ).fetchone()
        return found is not None

    def handle_public_materials(self, parsed) -> None:
        qs = parse_qs(parsed.query)
        article_id_raw = (qs.get("article_id", [""])[0] or "").strip()
        category = (qs.get("category", [""])[0] or "").strip()
        keyword = (qs.get("q", [""])[0] or "").strip()
        user = self.current_user()

        if not article_id_raw and not user:
            self.error_json(401, "请先登录后查看拍卖资料")
            return

        with db() as conn:
            pay_settings = get_payment_settings(conn)
            if article_id_raw:
                try:
                    article_id = int(article_id_raw)
                except ValueError:
                    self.error_json(400, "无效文章 ID")
                    return
                article, rows = self.fetch_materials_for_article(conn, article_id, include_archived=False)
                if not article:
                    self.write_json({"ok": True, "requires_login": user is None, "has_access": False, "count": 0, "materials": []})
                    return
                has_access = self.user_has_article_download_access(conn, user, article)
                latest_payment = None
                if user and not has_access:
                    p_row = conn.execute(
                        """
                        select p.*, a.title as article_title
                        from payment_orders p
                        left join articles a on a.id = p.article_id
                        where p.user_id = ? and p.article_id = ?
                        order by p.id desc limit 1
                        """,
                        (user["id"], article_id),
                    ).fetchone()
                    if p_row:
                        latest_payment = payment_order_row_to_dict(p_row)
                items = []
                if has_access:
                    links = material_links_map(conn, [r["id"] for r in rows])
                    items = [material_row_to_dict(r, linked_articles=links.get(r["id"], [])) for r in rows]
                self.write_json({
                    "ok": True,
                    "requires_login": user is None,
                    "download_access": article["download_access"] or "paid",
                    "has_access": has_access,
                    "count": len(rows),
                    "article_title": article["title"],
                    "fee_amount": (article["fee_amount"] or pay_settings["default_fee_amount"]).strip(),
                    "fee_note": (article["fee_note"] or pay_settings["default_fee_note"]).strip(),
                    "payment_qr_image": pay_settings["payment_qr_image"],
                    "latest_payment": latest_payment,
                    "materials": items,
                })
                return

            # Portal listing (/materials)
            if user["role"] in ADMIN_ROLES:
                where = ["m.status = 'published'"]
                values: list[object] = []
                if category:
                    where.append("m.category = ?")
                    values.append(category)
                if keyword:
                    like = f"%{keyword}%"
                    where.append("(m.title like ? or m.project_name like ? or m.original_name like ? or m.summary like ?)")
                    values.extend([like, like, like, like])
                rows = conn.execute(
                    f"""
                    select m.*
                    from materials m
                    where {' and '.join(where)}
                    order by m.is_common desc, m.sort_order desc, datetime(m.updated_at) desc, m.id desc
                    """,
                    values,
                ).fetchall()
                links = material_links_map(conn, [r["id"] for r in rows])
                items = [material_row_to_dict(r, linked_articles=links.get(r["id"], [])) for r in rows]
                self.write_json({
                    "ok": True,
                    "is_admin": True,
                    "requires_login": False,
                    "count": len(items),
                    "materials": items,
                    "unlocked_articles": [],
                })
                return

            # Non-admin users: ONLY materials belonging to announcements they have paid for (or explicitly free)
            unlocked_rows = conn.execute(
                """
                select distinct a.id, a.title, a.category, a.published_at, a.download_access, aa.created_at as granted_at
                from articles a
                left join article_access aa on aa.article_id = a.id and aa.user_id = ?
                where a.status = 'published' and (aa.id is not null or a.download_access = 'free')
                order by date(a.published_at) desc, a.id desc
                """,
                (user["id"],),
            ).fetchall()
            unlocked_articles = []
            flat_items = []
            for a_row in unlocked_rows:
                _, m_rows = self.fetch_materials_for_article(conn, a_row["id"], include_archived=False)
                if not m_rows:
                    continue
                m_items = []
                for mr in m_rows:
                    if category and mr["category"] != category:
                        continue
                    if keyword:
                        hay = f"{mr['title']} {mr['project_name']} {mr['original_name']} {mr['summary']} {a_row['title']}".lower()
                        if keyword.lower() not in hay:
                            continue
                    md = material_row_to_dict(mr)
                    md["access_article_id"] = a_row["id"]
                    md["access_article_title"] = a_row["title"]
                    m_items.append(md)
                    flat_items.append(md)
                if m_items or (not category and not keyword):
                    unlocked_articles.append({
                        "article_id": a_row["id"],
                        "article_title": a_row["title"],
                        "published_at": a_row["published_at"],
                        "download_access": a_row["download_access"] or "paid",
                        "granted_at": a_row["granted_at"] or "",
                        "materials": m_items,
                    })
        self.write_json({
            "ok": True,
            "is_admin": False,
            "requires_login": False,
            "count": len(flat_items),
            "materials": flat_items,
            "unlocked_articles": unlocked_articles,
        })

    def handle_download_article_materials_zip(self, article_id: int) -> None:
        user = self.require_user()
        if not user:
            return
        with db() as conn:
            article, rows = self.fetch_materials_for_article(conn, article_id, include_archived=False)
            if not article or not rows:
                self.error_json(404, "当前公告暂无可下载的响应材料")
                return
            if not self.user_has_article_download_access(conn, user, article):
                self.error_json(403, "您尚未完成本公告的缴费审核，暂无法下载竞买文件")
                return

            buf = io.BytesIO()
            used_names: set[str] = set()
            included: list[sqlite3.Row] = []
            with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for row in rows:
                    file_path = (MATERIALS_DIR / row["stored_name"]).resolve()
                    if file_path.parent != MATERIALS_DIR.resolve() or not file_path.is_file():
                        continue
                    entry_name = safe_zip_entry_name(row["original_name"], used_names)
                    zf.writestr(entry_name, file_path.read_bytes())
                    included.append(row)

            if not included:
                self.error_json(404, "服务器材料文件缺失，请联系管理员")
                return

            timestamp = now_iso()
            ip = self.client_ip()
            for row in included:
                conn.execute(
                    """
                    insert into download_logs
                    (user_id, username, display_name, company, phone, material_id, material_title, original_name, source_ip, downloaded_at)
                    values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user["id"],
                        user["username"],
                        user["display_name"] or "",
                        user["company"] or "",
                        user["phone"] or "",
                        row["id"],
                        f"[ZIP打包] {row['title']}",
                        row["original_name"],
                        ip,
                        timestamp,
                    ),
                )

        zip_bytes = buf.getvalue()
        safe_title = re.sub(r'[\\/:*?"<>|\r\n]+', "_", (article["title"] or f"公告{article_id}").strip())[:50]
        download_name = f"{safe_title}-响应材料.zip"
        ascii_fallback = f"auction-{article_id}-materials.zip"
        encoded_name = quote(download_name, safe="")
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded_name}')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(zip_bytes)))
        self.end_headers()
        self.wfile.write(zip_bytes)

    def handle_download_material(self, material_id: int, parsed=None) -> None:
        user = self.require_user()
        if not user:
            return
        qs = parse_qs(parsed.query) if parsed else {}
        article_id_raw = (qs.get("article_id", [""])[0] or "").strip()
        with db() as conn:
            row = conn.execute("select * from materials where id = ?", (material_id,)).fetchone()
            if not row:
                self.error_json(404, "资料文件不存在")
                return
            is_admin = user["role"] in ADMIN_ROLES
            if row["status"] != "published" and not is_admin:
                self.error_json(404, "资料文件已下架")
                return
            if not is_admin:
                if not article_id_raw:
                    self.error_json(403, "请先在对应拍卖公告完成缴费并经确认后再下载竞买文件")
                    return
                try:
                    article_id = int(article_id_raw)
                except ValueError:
                    self.error_json(400, "无效公告 ID")
                    return
                article, allowed_rows = self.fetch_materials_for_article(conn, article_id, include_archived=False)
                if not article:
                    self.error_json(404, "对应公告不存在")
                    return
                if not self.user_has_article_download_access(conn, user, article):
                    self.error_json(403, "您尚未完成本公告的缴费审核，暂无法下载竞买文件")
                    return
                allowed_ids = {r["id"] for r in allowed_rows}
                if material_id not in allowed_ids:
                    self.error_json(403, "该文件不属于您已付费开通的公告")
                    return
            file_path = (MATERIALS_DIR / row["stored_name"]).resolve()
            if file_path.parent != MATERIALS_DIR.resolve() or not file_path.is_file():
                self.error_json(404, "服务器文件缺失，请联系管理员")
                return
            data = file_path.read_bytes()
            conn.execute(
                """
                insert into download_logs
                (user_id, username, display_name, company, phone, material_id, material_title, original_name, source_ip, downloaded_at)
                values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user["id"],
                    user["username"],
                    user["display_name"] or "",
                    user["company"] or "",
                    user["phone"] or "",
                    row["id"],
                    row["title"],
                    row["original_name"],
                    self.client_ip(),
                    now_iso(),
                ),
            )

        suffix = Path(row["original_name"]).suffix.lower() or ".bin"
        ascii_fallback = f"material-{material_id}{suffix}"
        encoded_name = quote(row["original_name"], safe="")
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded_name}')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_my_payments(self, parsed) -> None:
        user = self.require_user()
        if not user:
            return
        qs = parse_qs(parsed.query)
        article_id_raw = (qs.get("article_id", [""])[0] or "").strip()
        where = ["p.user_id = ?"]
        values: list[object] = [user["id"]]
        if article_id_raw:
            try:
                where.append("p.article_id = ?")
                values.append(int(article_id_raw))
            except ValueError:
                self.error_json(400, "无效公告 ID")
                return
        with db() as conn:
            rows = conn.execute(
                f"""
                select p.*, a.title as article_title
                from payment_orders p
                left join articles a on a.id = p.article_id
                where {' and '.join(where)}
                order by p.id desc
                limit 100
                """,
                values,
            ).fetchall()
        self.write_json({"ok": True, "payments": [payment_order_row_to_dict(r) for r in rows]})

    def handle_submit_payment(self) -> None:
        user = self.require_user()
        if not user:
            return
        parsed_form = self.parse_multipart(MAX_RECEIPT_BYTES)
        if parsed_form is None:
            return
        fields_multi, files_multi = parsed_form

        def get_field(name: str, default: str = "") -> str:
            vals = fields_multi.get(name)
            return vals[-1].strip() if vals else default

        article_id_raw = get_field("article_id")
        payer_note = get_field("payer_note")
        try:
            article_id = int(article_id_raw)
        except ValueError:
            self.error_json(400, "请选择对应公告")
            return

        uploaded_files = [*files_multi.get("receipt", []), *files_multi.get("file", [])]
        if not uploaded_files:
            self.error_json(400, "请上传付款回单或转账截图")
            return
        orig_name, body = uploaded_files[0]
        original_name = Path(orig_name).name.strip() or "receipt.jpg"
        if len(body) > MAX_RECEIPT_BYTES:
            self.error_json(413, "付款凭证文件不能超过 10MB")
            return
        suffix = Path(original_name).suffix.lower() or self.detect_image_suffix(body)
        if suffix not in RECEIPT_SUFFIXES:
            self.error_json(400, "付款凭证仅支持 jpg、png、webp、pdf 格式")
            return

        with db() as conn:
            article = conn.execute(
                "select id, title, download_access, fee_amount from articles where id = ? and status = 'published'",
                (article_id,),
            ).fetchone()
            if not article:
                self.error_json(404, "对应公告不存在")
                return
            if self.user_has_article_download_access(conn, user, article):
                self.error_json(400, "您已拥有本公告的竞买文件下载权限，无需重复缴费")
                return
            pay_settings = get_payment_settings(conn)
            amount = (article["fee_amount"] or pay_settings["default_fee_amount"]).strip()
            RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
            stored_name = f"pay-{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(6)}{suffix}"
            (RECEIPTS_DIR / stored_name).write_bytes(body)
            order_no = f"ZX{datetime.now().strftime('%Y%m%d%H%M%S')}{secrets.token_hex(3).upper()}"
            timestamp = now_iso()
            cur = conn.execute(
                """
                insert into payment_orders
                (order_no, user_id, username, display_name, company, phone, article_id, amount, channel,
                 payer_note, receipt_original_name, receipt_stored_name, file_size, status, review_note,
                 reviewed_by, source_ip, created_at, updated_at, paid_at)
                values (?, ?, ?, ?, ?, ?, ?, ?, 'offline', ?, ?, ?, ?, 'pending', '', '', ?, ?, ?, '')
                """,
                (
                    order_no,
                    user["id"],
                    user["username"],
                    user["display_name"] or user["username"],
                    user["company"] or "",
                    user["phone"] or user["username"],
                    article_id,
                    amount,
                    payer_note,
                    original_name,
                    stored_name,
                    len(body),
                    self.client_ip(),
                    timestamp,
                    timestamp,
                ),
            )
            row = conn.execute(
                "select p.*, a.title as article_title from payment_orders p left join articles a on a.id = p.article_id where p.id = ?",
                (cur.lastrowid,),
            ).fetchone()
        self.write_json({
            "ok": True,
            "message": "付款凭证已提交，管理员核对到账后将为您开通本公告竞买文件下载权限。",
            "payment": payment_order_row_to_dict(row),
        })

    def handle_download_payment_receipt(self, pay_id: int) -> None:
        user = self.require_user()
        if not user:
            return
        with db() as conn:
            row = conn.execute("select * from payment_orders where id = ?", (pay_id,)).fetchone()
        if not row or not row["receipt_stored_name"]:
            self.error_json(404, "付款凭证不存在")
            return
        if row["user_id"] != user["id"] and user["role"] not in ADMIN_ROLES:
            self.error_json(403, "无权查看他人付款凭证")
            return
        file_path = (RECEIPTS_DIR / row["receipt_stored_name"]).resolve()
        if file_path.parent != RECEIPTS_DIR.resolve() or not file_path.is_file():
            self.error_json(404, "服务器凭证文件缺失")
            return
        data = file_path.read_bytes()
        suffix = Path(row["receipt_original_name"] or row["receipt_stored_name"]).suffix.lower()
        mime_map = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
            ".pdf": "application/pdf",
        }
        ctype = mime_map.get(suffix, "application/octet-stream")
        encoded_name = quote(row["receipt_original_name"] or f"receipt-{pay_id}{suffix}", safe="")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Disposition", f'inline; filename="receipt-{pay_id}{suffix}"; filename*=UTF-8\'\'{encoded_name}')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_admin_get_payment_settings(self) -> None:
        if not self.require_admin():
            return
        with db() as conn:
            settings = get_payment_settings(conn)
        self.write_json({"ok": True, "settings": settings})

    def handle_admin_save_payment_settings(self) -> None:
        if not self.require_admin():
            return
        payload = self.read_json()
        timestamp = now_iso()
        allowed = ("default_fee_amount", "default_fee_note", "payment_qr_image")
        with db() as conn:
            for key in allowed:
                if key in payload:
                    val = str(payload.get(key) or "").strip()
                    conn.execute(
                        """
                        insert into site_settings (key, value, updated_at) values (?, ?, ?)
                        on conflict(key) do update set value = excluded.value, updated_at = excluded.updated_at
                        """,
                        (key, val, timestamp),
                    )
            settings = get_payment_settings(conn)
        self.write_json({"ok": True, "settings": settings})

    def handle_admin_payments(self, parsed) -> None:
        if not self.require_admin():
            return
        qs = parse_qs(parsed.query)
        article_id_raw = (qs.get("article_id", [""])[0] or "").strip()
        status = (qs.get("status", [""])[0] or "").strip()
        keyword = (qs.get("q", [""])[0] or "").strip()
        where: list[str] = []
        values: list[object] = []
        if article_id_raw:
            try:
                where.append("p.article_id = ?")
                values.append(int(article_id_raw))
            except ValueError:
                pass
        if status in PAYMENT_STATUSES:
            where.append("p.status = ?")
            values.append(status)
        if keyword:
            like = f"%{keyword}%"
            where.append("(p.company like ? or p.display_name like ? or p.phone like ? or p.order_no like ? or p.payer_note like ?)")
            values.extend([like, like, like, like, like])
        clause = "where " + " and ".join(where) if where else ""
        with db() as conn:
            rows = conn.execute(
                f"""
                select p.*, a.title as article_title
                from payment_orders p
                left join articles a on a.id = p.article_id
                {clause}
                order by case p.status when 'pending' then 0 when 'rejected' then 1 else 2 end, p.id desc
                limit 300
                """,
                values,
            ).fetchall()
            counts_rows = conn.execute("select status, count(*) as cnt from payment_orders group by status").fetchall()
        counts = {r["status"]: r["cnt"] for r in counts_rows}
        self.write_json({
            "ok": True,
            "payments": [payment_order_row_to_dict(r) for r in rows],
            "counts": {
                "pending": counts.get("pending", 0),
                "paid": counts.get("paid", 0),
                "rejected": counts.get("rejected", 0),
            },
        })

    def handle_admin_review_payment(self, pay_id: int | None) -> None:
        admin = self.require_admin()
        if not admin:
            return
        if not pay_id:
            self.error_json(400, "无效缴费单 ID")
            return
        payload = self.read_json()
        status = (payload.get("status") or "").strip()
        review_note = (payload.get("review_note") or "").strip()
        if status not in PAYMENT_STATUSES:
            self.error_json(400, "审核状态不正确")
            return
        timestamp = now_iso()
        with db() as conn:
            order = conn.execute("select * from payment_orders where id = ?", (pay_id,)).fetchone()
            if not order:
                self.error_json(404, "缴费记录不存在")
                return
            paid_at = timestamp if status == "paid" else ""
            conn.execute(
                """
                update payment_orders set status = ?, review_note = ?, reviewed_by = ?, updated_at = ?, paid_at = ?
                where id = ?
                """,
                (status, review_note, admin["username"], timestamp, paid_at, pay_id),
            )
            if status == "paid":
                conn.execute(
                    """
                    insert or ignore into article_access (user_id, article_id, source, granted_by, note, created_at)
                    values (?, ?, 'receipt', ?, ?, ?)
                    """,
                    (order["user_id"], order["article_id"], admin["username"], f"缴费单 {order['order_no']}", timestamp),
                )
            row = conn.execute(
                "select p.*, a.title as article_title from payment_orders p left join articles a on a.id = p.article_id where p.id = ?",
                (pay_id,),
            ).fetchone()
        self.write_json({"ok": True, "payment": payment_order_row_to_dict(row)})

    def handle_admin_delete_payment(self, pay_id: int | None) -> None:
        if not self.require_admin():
            return
        if not pay_id:
            self.error_json(400, "无效缴费单 ID")
            return
        stored_name = ""
        with db() as conn:
            row = conn.execute("select receipt_stored_name from payment_orders where id = ?", (pay_id,)).fetchone()
            if row:
                stored_name = row["receipt_stored_name"] or ""
            conn.execute("delete from payment_orders where id = ?", (pay_id,))
        if stored_name:
            path = (RECEIPTS_DIR / stored_name).resolve()
            if path.parent == RECEIPTS_DIR.resolve():
                path.unlink(missing_ok=True)
        self.write_json({"ok": True})

    def handle_admin_article_access(self, parsed) -> None:
        if not self.require_admin():
            return
        qs = parse_qs(parsed.query)
        article_id_raw = (qs.get("article_id", [""])[0] or "").strip()
        keyword = (qs.get("q", [""])[0] or "").strip()
        where: list[str] = []
        values: list[object] = []
        if article_id_raw:
            try:
                where.append("aa.article_id = ?")
                values.append(int(article_id_raw))
            except ValueError:
                pass
        if keyword:
            like = f"%{keyword}%"
            where.append("(u.company like ? or u.display_name like ? or u.phone like ? or a.title like ?)")
            values.extend([like, like, like, like])
        clause = "where " + " and ".join(where) if where else ""
        with db() as conn:
            rows = conn.execute(
                f"""
                select aa.*, u.username, u.display_name, u.company, u.phone, a.title as article_title
                from article_access aa
                join users u on u.id = aa.user_id
                join articles a on a.id = aa.article_id
                {clause}
                order by aa.id desc
                limit 300
                """,
                values,
            ).fetchall()
        self.write_json({"ok": True, "access_list": [article_access_row_to_dict(r) for r in rows]})

    def handle_admin_grant_article_access(self) -> None:
        admin = self.require_admin()
        if not admin:
            return
        payload = self.read_json()
        try:
            user_id = int(payload.get("user_id") or 0)
            article_id = int(payload.get("article_id") or 0)
        except (TypeError, ValueError):
            self.error_json(400, "请选择有效的用户和公告")
            return
        note = (payload.get("note") or "").strip()
        if not user_id or not article_id:
            self.error_json(400, "请选择用户和对应公告")
            return
        timestamp = now_iso()
        with db() as conn:
            u = conn.execute("select id from users where id = ?", (user_id,)).fetchone()
            a = conn.execute("select id from articles where id = ?", (article_id,)).fetchone()
            if not u or not a:
                self.error_json(404, "用户或公告不存在")
                return
            conn.execute(
                """
                insert into article_access (user_id, article_id, source, granted_by, note, created_at)
                values (?, ?, 'manual', ?, ?, ?)
                on conflict(user_id, article_id) do update set note = excluded.note, granted_by = excluded.granted_by
                """,
                (user_id, article_id, admin["username"], note or "后台手动开通", timestamp),
            )
            row = conn.execute(
                """
                select aa.*, u.username, u.display_name, u.company, u.phone, a.title as article_title
                from article_access aa
                join users u on u.id = aa.user_id
                join articles a on a.id = aa.article_id
                where aa.user_id = ? and aa.article_id = ?
                """,
                (user_id, article_id),
            ).fetchone()
        self.write_json({"ok": True, "access": article_access_row_to_dict(row)})

    def handle_admin_revoke_article_access(self, access_id: int | None) -> None:
        if not self.require_admin():
            return
        if not access_id:
            self.error_json(400, "无效授权 ID")
            return
        with db() as conn:
            conn.execute("delete from article_access where id = ?", (access_id,))
        self.write_json({"ok": True})

    def handle_admin_materials(self, parsed) -> None:
        if not self.require_admin():
            return
        qs = parse_qs(parsed.query)
        status = (qs.get("status", [""])[0] or "").strip()
        category = (qs.get("category", [""])[0] or "").strip()
        where: list[str] = []
        values: list[object] = []
        if status in MATERIAL_STATUSES:
            where.append("m.status = ?")
            values.append(status)
        if category:
            where.append("m.category = ?")
            values.append(category)
        clause = "where " + " and ".join(where) if where else ""
        with db() as conn:
            rows = conn.execute(
                f"""
                select m.*,
                    (select count(*) from download_logs d where d.material_id = m.id) as download_count
                from materials m
                {clause}
                order by m.is_common desc, m.sort_order desc, datetime(m.updated_at) desc, m.id desc
                """,
                values,
            ).fetchall()
            links = material_links_map(conn, [r["id"] for r in rows])
            items = [material_row_to_dict(row, include_internal=True, linked_articles=links.get(row["id"], [])) for row in rows]
        self.write_json({"ok": True, "materials": items})

    def parse_multipart(self, max_bytes: int) -> tuple[dict[str, list[str]], dict[str, list[tuple[str, bytes]]]] | None:
        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in content_type or "boundary=" not in content_type:
            self.error_json(400, "请使用表单文件上传")
            return None
        boundary = content_type.split("boundary=", 1)[1].split(";", 1)[0].strip().strip('"').encode("utf-8")
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            self.error_json(400, "请求内容为空")
            return None
        if length > max_bytes + 1024 * 1024:
            self.error_json(413, f"单次上传总大小不能超过 {max_bytes // (1024 * 1024)}MB")
            return None
        raw = self.rfile.read(length)
        fields: dict[str, list[str]] = {}
        files: dict[str, list[tuple[str, bytes]]] = {}
        marker = b"--" + boundary
        for part in raw.split(marker)[1:]:
            if part.startswith(b"--"):
                break
            part = part.lstrip(b"\r\n")
            header_bytes, sep, body = part.partition(b"\r\n\r\n")
            if not sep:
                continue
            if body.endswith(b"\r\n"):
                body = body[:-2]
            header_text = header_bytes.decode("utf-8", errors="replace")
            name_match = re.search(r'name="([^"]+)"', header_text)
            if not name_match:
                continue
            field_name = name_match.group(1)
            if "filename=" in header_text or "filename*=" in header_text:
                filename = self.extract_filename(header_text)
                if body:
                    files.setdefault(field_name, []).append((filename, body))
            else:
                fields.setdefault(field_name, []).append(body.decode("utf-8", errors="replace"))
        return fields, files

    def handle_admin_save_material(self, material_id: int | None = None) -> None:
        admin = self.require_admin()
        if not admin:
            return
        parsed_form = self.parse_multipart(MAX_MATERIAL_BYTES)
        if parsed_form is None:
            return
        fields_multi, files_multi = parsed_form

        def get_field(name: str, default: str = "") -> str:
            vals = fields_multi.get(name)
            return vals[-1].strip() if vals else default

        title = get_field("title")
        project_name = get_field("project_name")
        category = get_field("category", "响应文件")
        summary = get_field("summary")
        status = get_field("status", "published")
        is_common = 1 if get_field("is_common") in ("1", "true", "on", "yes") else 0
        sort_order_raw = get_field("sort_order", "0")

        raw_article_ids: list[str] = []
        raw_article_ids.extend(fields_multi.get("article_ids", []))
        raw_article_ids.extend(fields_multi.get("article_id", []))
        article_ids = parse_id_list(",".join(raw_article_ids))
        primary_article_id = article_ids[0] if article_ids else None

        if category not in MATERIAL_CATEGORIES:
            category = "其他材料"
        if status not in MATERIAL_STATUSES:
            status = "published"
        try:
            sort_order = int(sort_order_raw or "0")
        except ValueError:
            sort_order = 0

        uploaded_files = [*files_multi.get("files", []), *files_multi.get("file", [])]
        for orig_name, body in uploaded_files:
            clean_name = Path(orig_name).name.strip() or "material.pdf"
            if len(body) > MAX_MATERIAL_BYTES:
                self.error_json(413, f"文件“{clean_name}”超过 20MB 限制")
                return
            suffix = Path(clean_name).suffix.lower()
            if suffix not in MATERIAL_SUFFIXES:
                self.error_json(400, f"文件“{clean_name}”格式不支持（仅支持 pdf/doc/docx/xls/xlsx/zip/rar）")
                return

        if not material_id and not uploaded_files:
            self.error_json(400, "请选择至少一个要上传的响应文件")
            return
        if material_id and not title:
            self.error_json(400, "请填写资料名称")
            return

        timestamp = now_iso()
        MATERIALS_DIR.mkdir(parents=True, exist_ok=True)

        if material_id:
            old_stored_name = ""
            stored_name = ""
            original_name = ""
            file_size = 0
            if uploaded_files:
                orig_name, body = uploaded_files[0]
                original_name = Path(orig_name).name.strip() or "material.pdf"
                suffix = Path(original_name).suffix.lower()
                stored_name = f"{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(6)}{suffix}"
                (MATERIALS_DIR / stored_name).write_bytes(body)
                file_size = len(body)
            with db() as conn:
                existing = conn.execute("select * from materials where id = ?", (material_id,)).fetchone()
                if not existing:
                    if stored_name:
                        (MATERIALS_DIR / stored_name).unlink(missing_ok=True)
                    self.error_json(404, "资料记录不存在")
                    return
                if stored_name:
                    old_stored_name = existing["stored_name"]
                else:
                    original_name = existing["original_name"]
                    stored_name = existing["stored_name"]
                    file_size = existing["file_size"]
                conn.execute(
                    """
                    update materials set
                    title = ?, project_name = ?, category = ?, article_id = ?, is_common = ?, summary = ?,
                    original_name = ?, stored_name = ?, file_size = ?, status = ?, sort_order = ?, updated_at = ?
                    where id = ?
                    """,
                    (
                        title, project_name, category, primary_article_id, is_common, summary,
                        original_name, stored_name, file_size, status, sort_order, timestamp, material_id,
                    ),
                )
                conn.execute("delete from article_materials where material_id = ?", (material_id,))
                for aid in article_ids:
                    conn.execute("insert or ignore into article_materials (article_id, material_id) values (?, ?)", (aid, material_id))
                row = conn.execute(
                    """
                    select m.*, (select count(*) from download_logs d where d.material_id = m.id) as download_count
                    from materials m where m.id = ?
                    """,
                    (material_id,),
                ).fetchone()
                links = material_links_map(conn, [material_id])
            if old_stored_name and old_stored_name != stored_name:
                old_path = (MATERIALS_DIR / old_stored_name).resolve()
                if old_path.parent == MATERIALS_DIR.resolve():
                    old_path.unlink(missing_ok=True)
            item = material_row_to_dict(row, include_internal=True, linked_articles=links.get(material_id, []))
            self.write_json({"ok": True, "material": item, "materials": [item]})
            return

        # Batch upload 1 or more new files
        created_ids: list[int] = []
        with db() as conn:
            for orig_name, body in uploaded_files:
                original_name = Path(orig_name).name.strip() or "material.pdf"
                suffix = Path(original_name).suffix.lower()
                stored_name = f"{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(6)}{suffix}"
                (MATERIALS_DIR / stored_name).write_bytes(body)
                if len(uploaded_files) == 1 and title:
                    item_title = title
                else:
                    stem = Path(original_name).stem.strip() or original_name
                    item_title = f"{title} - {stem}" if title else stem
                cur = conn.execute(
                    """
                    insert into materials
                    (title, project_name, category, article_id, is_common, summary, original_name, stored_name, file_size, status, sort_order, uploaded_by, created_at, updated_at)
                    values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item_title, project_name, category, primary_article_id, is_common, summary,
                        original_name, stored_name, len(body), status, sort_order, admin["username"], timestamp, timestamp,
                    ),
                )
                mid = cur.lastrowid
                created_ids.append(mid)
                for aid in article_ids:
                    conn.execute("insert or ignore into article_materials (article_id, material_id) values (?, ?)", (aid, mid))
            placeholders = ", ".join("?" for _ in created_ids)
            rows = conn.execute(
                f"""
                select m.*, (select count(*) from download_logs d where d.material_id = m.id) as download_count
                from materials m where m.id in ({placeholders}) order by m.id desc
                """,
                created_ids,
            ).fetchall()
            links = material_links_map(conn, created_ids)
            created_items = [material_row_to_dict(r, include_internal=True, linked_articles=links.get(r["id"], [])) for r in rows]
        self.write_json({"ok": True, "count": len(created_items), "material": created_items[0], "materials": created_items})

    def handle_admin_update_material(self, material_id: int | None) -> None:
        if not material_id:
            self.error_json(400, "无效资料 ID")
            return
        if not self.require_admin():
            return
        payload = self.read_json()
        with db() as conn:
            existing = conn.execute("select * from materials where id = ?", (material_id,)).fetchone()
            if not existing:
                self.error_json(404, "资料记录不存在")
                return
            status = (payload.get("status") or existing["status"]).strip()
            if status not in MATERIAL_STATUSES:
                self.error_json(400, "资料状态不正确")
                return
            title = (payload.get("title") if "title" in payload else existing["title"]).strip()
            if not title:
                self.error_json(400, "资料名称不能为空")
                return
            project_name = (payload.get("project_name") if "project_name" in payload else existing["project_name"]).strip()
            category = (payload.get("category") if "category" in payload else existing["category"]).strip()
            if category not in MATERIAL_CATEGORIES:
                category = existing["category"]
            summary = (payload.get("summary") if "summary" in payload else existing["summary"]).strip()
            is_common = (1 if payload.get("is_common") else 0) if "is_common" in payload else (existing["is_common"] or 0)
            article_id = existing["article_id"]
            if "article_ids" in payload:
                article_ids = parse_id_list(payload.get("article_ids"))
                article_id = article_ids[0] if article_ids else None
                conn.execute("delete from article_materials where material_id = ?", (material_id,))
                for aid in article_ids:
                    conn.execute("insert or ignore into article_materials (article_id, material_id) values (?, ?)", (aid, material_id))
            elif "article_id" in payload:
                raw_aid = payload.get("article_id")
                article_id = int(raw_aid) if raw_aid not in ("", None) else None
                conn.execute("delete from article_materials where material_id = ?", (material_id,))
                if article_id:
                    conn.execute("insert or ignore into article_materials (article_id, material_id) values (?, ?)", (article_id, material_id))
            conn.execute(
                """
                update materials set title = ?, project_name = ?, category = ?, article_id = ?, is_common = ?, summary = ?, status = ?, updated_at = ?
                where id = ?
                """,
                (title, project_name, category, article_id, is_common, summary, status, now_iso(), material_id),
            )
            row = conn.execute(
                """
                select m.*, (select count(*) from download_logs d where d.material_id = m.id) as download_count
                from materials m where m.id = ?
                """,
                (material_id,),
            ).fetchone()
            links = material_links_map(conn, [material_id])
        self.write_json({"ok": True, "material": material_row_to_dict(row, include_internal=True, linked_articles=links.get(material_id, []))})

    def handle_admin_delete_material(self, material_id: int | None) -> None:
        if not material_id:
            self.error_json(400, "无效资料 ID")
            return
        if not self.require_admin():
            return
        stored_name = ""
        with db() as conn:
            row = conn.execute("select stored_name from materials where id = ?", (material_id,)).fetchone()
            if row:
                stored_name = row["stored_name"]
            conn.execute("delete from article_materials where material_id = ?", (material_id,))
            conn.execute("delete from materials where id = ?", (material_id,))
        if stored_name:
            path = (MATERIALS_DIR / stored_name).resolve()
            if path.parent == MATERIALS_DIR.resolve():
                path.unlink(missing_ok=True)
        self.write_json({"ok": True})

    def handle_my_submissions(self, parsed) -> None:
        user = self.require_user()
        if not user:
            return
        qs = parse_qs(parsed.query)
        article_id_raw = (qs.get("article_id", [""])[0] or "").strip()
        where = ["s.user_id = ?"]
        values: list[object] = [user["id"]]
        if article_id_raw:
            try:
                where.append("s.article_id = ?")
                values.append(int(article_id_raw))
            except ValueError:
                self.error_json(400, "无效公告 ID")
                return
        with db() as conn:
            rows = conn.execute(
                f"""
                select s.*, a.title as article_title
                from submissions s
                left join articles a on a.id = s.article_id
                where {' and '.join(where)}
                order by s.id desc
                limit 100
                """,
                values,
            ).fetchall()
        self.write_json({"ok": True, "submissions": [submission_row_to_dict(r) for r in rows]})

    def handle_upload_submission(self) -> None:
        user = self.require_user()
        if not user:
            return
        parsed_form = self.parse_multipart(MAX_MATERIAL_BYTES)
        if parsed_form is None:
            return
        fields_multi, files_multi = parsed_form

        def get_field(name: str, default: str = "") -> str:
            vals = fields_multi.get(name)
            return vals[-1].strip() if vals else default

        article_id_raw = get_field("article_id")
        project_name = get_field("project_name")
        note = get_field("note")
        article_id: int | None = None
        if article_id_raw:
            try:
                article_id = int(article_id_raw)
            except ValueError:
                self.error_json(400, "关联公告 ID 无效")
                return
        if not article_id and not project_name:
            self.error_json(400, "请选择对应拍卖公告或填写项目名称")
            return

        uploaded_files = [*files_multi.get("files", []), *files_multi.get("file", [])]
        if not uploaded_files:
            self.error_json(400, "请选择要上传的报名盖章材料")
            return
        for orig_name, body in uploaded_files:
            clean_name = Path(orig_name).name.strip() or "submission.pdf"
            if len(body) > MAX_MATERIAL_BYTES:
                self.error_json(413, f"文件“{clean_name}”超过 20MB 限制")
                return
            suffix = Path(clean_name).suffix.lower()
            if suffix not in SUBMISSION_SUFFIXES:
                self.error_json(400, f"文件“{clean_name}”格式不支持（支持 pdf/doc/docx/xls/xlsx/zip/rar/jpg/png）")
                return

        SUBMISSIONS_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = now_iso()
        source_ip = self.client_ip()
        created_ids: list[int] = []
        with db() as conn:
            if article_id and not project_name:
                art = conn.execute("select title from articles where id = ?", (article_id,)).fetchone()
                if art:
                    project_name = art["title"]
            for orig_name, body in uploaded_files:
                original_name = Path(orig_name).name.strip() or "submission.pdf"
                suffix = Path(original_name).suffix.lower()
                stored_name = f"sub-{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(6)}{suffix}"
                (SUBMISSIONS_DIR / stored_name).write_bytes(body)
                cur = conn.execute(
                    """
                    insert into submissions
                    (user_id, username, display_name, company, phone, article_id, project_name, note,
                     original_name, stored_name, file_size, status, review_note, source_ip, created_at, updated_at)
                    values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'submitted', '', ?, ?, ?)
                    """,
                    (
                        user["id"],
                        user["username"],
                        user["display_name"] or user["username"],
                        user["company"] or "",
                        user["phone"] or user["username"],
                        article_id,
                        project_name,
                        note,
                        original_name,
                        stored_name,
                        len(body),
                        source_ip,
                        timestamp,
                        timestamp,
                    ),
                )
                created_ids.append(cur.lastrowid)
            placeholders = ", ".join("?" for _ in created_ids)
            rows = conn.execute(
                f"""
                select s.*, a.title as article_title
                from submissions s
                left join articles a on a.id = s.article_id
                where s.id in ({placeholders}) order by s.id desc
                """,
                created_ids,
            ).fetchall()
        self.write_json({
            "ok": True,
            "count": len(created_ids),
            "message": f"已成功上传 {len(created_ids)} 份报名材料，等待工作人员审阅。",
            "submissions": [submission_row_to_dict(r) for r in rows],
        })

    def handle_download_submission(self, sub_id: int) -> None:
        user = self.require_user()
        if not user:
            return
        with db() as conn:
            row = conn.execute("select * from submissions where id = ?", (sub_id,)).fetchone()
        if not row:
            self.error_json(404, "报名材料不存在")
            return
        if row["user_id"] != user["id"] and user["role"] not in ADMIN_ROLES:
            self.error_json(403, "无权下载他人提交的报名材料")
            return
        file_path = (SUBMISSIONS_DIR / row["stored_name"]).resolve()
        if file_path.parent != SUBMISSIONS_DIR.resolve() or not file_path.is_file():
            self.error_json(404, "服务器文件缺失")
            return
        data = file_path.read_bytes()
        suffix = Path(row["original_name"]).suffix.lower() or ".bin"
        ascii_fallback = f"submission-{sub_id}{suffix}"
        encoded_name = quote(row["original_name"], safe="")
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded_name}')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_delete_submission(self, sub_id: int | None) -> None:
        user = self.require_user()
        if not user:
            return
        if not sub_id:
            self.error_json(400, "无效材料 ID")
            return
        stored_name = ""
        with db() as conn:
            row = conn.execute("select * from submissions where id = ?", (sub_id,)).fetchone()
            if not row:
                self.error_json(404, "记录不存在")
                return
            is_admin = user["role"] in ADMIN_ROLES
            if row["user_id"] != user["id"] and not is_admin:
                self.error_json(403, "无权删除他人材料")
                return
            if not is_admin and row["status"] == "approved":
                self.error_json(400, "已审核合格的材料不可自行删除，如需变更请联系管理员")
                return
            stored_name = row["stored_name"]
            conn.execute("delete from submissions where id = ?", (sub_id,))
        if stored_name:
            path = (SUBMISSIONS_DIR / stored_name).resolve()
            if path.parent == SUBMISSIONS_DIR.resolve():
                path.unlink(missing_ok=True)
        self.write_json({"ok": True})

    def handle_admin_submissions(self, parsed) -> None:
        if not self.require_admin():
            return
        qs = parse_qs(parsed.query)
        article_id_raw = (qs.get("article_id", [""])[0] or "").strip()
        status = (qs.get("status", [""])[0] or "").strip()
        keyword = (qs.get("q", [""])[0] or "").strip()
        where: list[str] = []
        values: list[object] = []
        if article_id_raw:
            try:
                where.append("s.article_id = ?")
                values.append(int(article_id_raw))
            except ValueError:
                pass
        if status in SUBMISSION_STATUSES:
            where.append("s.status = ?")
            values.append(status)
        if keyword:
            like = f"%{keyword}%"
            where.append("(s.company like ? or s.display_name like ? or s.phone like ? or s.project_name like ? or s.original_name like ?)")
            values.extend([like, like, like, like, like])
        clause = "where " + " and ".join(where) if where else ""
        with db() as conn:
            rows = conn.execute(
                f"""
                select s.*, a.title as article_title
                from submissions s
                left join articles a on a.id = s.article_id
                {clause}
                order by case s.status when 'submitted' then 0 when 'rejected' then 1 else 2 end, s.id desc
                limit 300
                """,
                values,
            ).fetchall()
            counts_rows = conn.execute("select status, count(*) as cnt from submissions group by status").fetchall()
        counts = {r["status"]: r["cnt"] for r in counts_rows}
        self.write_json({
            "ok": True,
            "submissions": [submission_row_to_dict(r) for r in rows],
            "counts": {
                "submitted": counts.get("submitted", 0),
                "approved": counts.get("approved", 0),
                "rejected": counts.get("rejected", 0),
            },
        })

    def handle_admin_export_submissions_zip(self, parsed) -> None:
        if not self.require_admin():
            return
        qs = parse_qs(parsed.query)
        article_id_raw = (qs.get("article_id", [""])[0] or "").strip()
        status = (qs.get("status", [""])[0] or "").strip()
        keyword = (qs.get("q", [""])[0] or "").strip()
        where: list[str] = []
        values: list[object] = []
        if article_id_raw:
            try:
                where.append("s.article_id = ?")
                values.append(int(article_id_raw))
            except ValueError:
                pass
        if status in SUBMISSION_STATUSES:
            where.append("s.status = ?")
            values.append(status)
        if keyword:
            like = f"%{keyword}%"
            where.append("(s.company like ? or s.display_name like ? or s.phone like ? or s.project_name like ? or s.original_name like ?)")
            values.extend([like, like, like, like, like])
        clause = "where " + " and ".join(where) if where else ""
        with db() as conn:
            rows = conn.execute(
                f"""
                select s.*, a.title as article_title
                from submissions s
                left join articles a on a.id = s.article_id
                {clause}
                order by s.company asc, s.display_name asc, s.id asc
                limit 300
                """,
                values,
            ).fetchall()
        if not rows:
            self.error_json(404, "当前筛选条件下没有可打包的报名材料")
            return
        buf = io.BytesIO()
        used_names: set[str] = set()
        added = 0
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for r in rows:
                file_path = (SUBMISSIONS_DIR / r["stored_name"]).resolve()
                if file_path.parent != SUBMISSIONS_DIR.resolve() or not file_path.is_file():
                    continue
                proj = (r["article_title"] or r["project_name"] or "未关联公告").strip()[:32]
                who = f"{r['company'] or '未知单位'}-{r['display_name'] or r['username']}"
                bad_chars = r'[\\/:*?"<>|\r\n]+'
                proj_dir = re.sub(bad_chars, "_", proj)
                who_dir = re.sub(bad_chars, "_", who)
                folder = f"{proj_dir}/{who_dir}"
                entry = safe_zip_entry_name(r["original_name"], used_names, folder=folder)
                zf.writestr(entry, file_path.read_bytes())
                added += 1
        if not added:
            self.error_json(404, "服务器报名文件缺失")
            return
        zip_bytes = buf.getvalue()
        download_name = f"报名材料汇总-{datetime.now().strftime('%Y%m%d')}.zip"
        encoded_name = quote(download_name, safe="")
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", f'attachment; filename="submissions-export.zip"; filename*=UTF-8\'\'{encoded_name}')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(zip_bytes)))
        self.end_headers()
        self.wfile.write(zip_bytes)

    def handle_admin_review_submission(self, sub_id: int | None) -> None:
        if not self.require_admin():
            return
        if not sub_id:
            self.error_json(400, "无效材料 ID")
            return
        payload = self.read_json()
        status = (payload.get("status") or "").strip()
        review_note = (payload.get("review_note") or "").strip()
        if status not in SUBMISSION_STATUSES:
            self.error_json(400, "审阅状态不正确")
            return
        with db() as conn:
            conn.execute(
                "update submissions set status = ?, review_note = ?, updated_at = ? where id = ?",
                (status, review_note, now_iso(), sub_id),
            )
            row = conn.execute(
                "select s.*, a.title as article_title from submissions s left join articles a on a.id = s.article_id where s.id = ?",
                (sub_id,),
            ).fetchone()
        if not row:
            self.error_json(404, "报名材料不存在")
            return
        self.write_json({"ok": True, "submission": submission_row_to_dict(row)})

    def handle_admin_delete_submission(self, sub_id: int | None) -> None:
        if not self.require_admin():
            return
        if not sub_id:
            self.error_json(400, "无效材料 ID")
            return
        stored_name = ""
        with db() as conn:
            row = conn.execute("select stored_name from submissions where id = ?", (sub_id,)).fetchone()
            if row:
                stored_name = row["stored_name"]
            conn.execute("delete from submissions where id = ?", (sub_id,))
        if stored_name:
            path = (SUBMISSIONS_DIR / stored_name).resolve()
            if path.parent == SUBMISSIONS_DIR.resolve():
                path.unlink(missing_ok=True)
        self.write_json({"ok": True})

    def handle_admin_users(self, parsed) -> None:
        qs = parse_qs(parsed.query)
        category = (qs.get("category", ["client"])[0] or "client").strip()
        status = (qs.get("status", [""])[0] or "").strip()

        if category == "internal":
            mgr = self.require_manager()
            if not mgr:
                return
            staff_placeholders = ", ".join("?" for _ in STAFF_ROLES)
            where = [f"role in ({staff_placeholders})"]
            values: list[object] = list(STAFF_ROLES)
            if status in {"active", "disabled"}:
                where.append("status = ?")
                values.append(status)
            with db() as conn:
                rows = conn.execute(
                    f"""
                    select * from users
                    where {' and '.join(where)}
                    order by case status when 'active' then 0 else 1 end,
                             datetime(created_at) desc, id desc
                    """,
                    values,
                ).fetchall()
                counts_rows = conn.execute(
                    f"select status, count(*) as cnt from users where role in ({staff_placeholders}) group by status",
                    list(STAFF_ROLES),
                ).fetchall()
            counts = {row["status"]: row["cnt"] for row in counts_rows}
            self.write_json({
                "ok": True,
                "manager": user_row_to_dict(mgr),
                "users": [user_row_to_dict(row) for row in rows],
                "counts": {
                    "active": counts.get("active", 0),
                    "disabled": counts.get("disabled", 0),
                    "total": sum(counts.values()),
                },
            })
            return

        if not self.require_admin():
            return
        where = ["role = 'member'"]
        values = []
        if status in USER_STATUSES:
            where.append("status = ?")
            values.append(status)
        with db() as conn:
            rows = conn.execute(
                f"""
                select * from users
                where {' and '.join(where)}
                order by case status when 'pending' then 0 when 'active' then 1 when 'disabled' then 2 else 3 end,
                         datetime(created_at) desc, id desc
                """,
                values,
            ).fetchall()
            counts_rows = conn.execute(
                "select status, count(*) as cnt from users where role = 'member' group by status"
            ).fetchall()
        counts = {row["status"]: row["cnt"] for row in counts_rows}
        self.write_json({
            "ok": True,
            "users": [user_row_to_dict(row) for row in rows],
            "counts": {
                "pending": counts.get("pending", 0),
                "active": counts.get("active", 0),
                "rejected": counts.get("rejected", 0),
                "disabled": counts.get("disabled", 0),
            },
        })

    def handle_admin_create_user(self) -> None:
        payload = self.read_json()
        req_category = (payload.get("user_category") or payload.get("category") or "").strip()
        req_role = (payload.get("role") or "").strip()
        req_type = (payload.get("user_type") or "").strip()

        if req_category == "manager" or req_role == MANAGER_ROLE or req_type == "manager":
            self.error_json(403, "管理人员账号唯一，不可新增管理人员")
            return

        is_internal = (
            req_category == "internal"
            or (not req_category and (req_role in STAFF_ROLES or req_type == "internal"))
        )

        if is_internal:
            if not self.require_manager():
                return
            display_name = (payload.get("display_name") or "").strip()
            company = (payload.get("company") or "").strip() or "山东众信"
            phone = re.sub(r"\s+", "", (payload.get("phone") or "").strip())
            username = (payload.get("username") or phone).strip()
            password = payload.get("password") or ""

            if not username or not display_name or not password:
                self.error_json(400, "请填写内部人员登录账号、姓名和初始密码")
                return
            if not re.fullmatch(r"[A-Za-z0-9_.\-]{3,32}", username):
                self.error_json(400, "登录账号需为 3~32 位字母、数字、下划线或手机号")
                return
            if username.lower() in {"admin", MANAGER_USERNAME}:
                self.error_json(409, "该登录账号为系统保留账号，请更换其他账号名称")
                return
            if phone and not re.fullmatch(r"1[3-9]\d{9}", phone):
                self.error_json(400, "请输入正确的 11 位手机号码（或留空）")
                return
            if len(password) < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
                self.error_json(400, "初始密码至少 8 位，并同时包含字母和数字")
                return

            role = "staff"
            user_type = "internal"
        else:
            if not self.require_admin():
                return
            display_name = (payload.get("display_name") or "").strip()
            company = (payload.get("company") or "").strip()
            phone = re.sub(r"\s+", "", (payload.get("phone") or "").strip())
            username = (payload.get("username") or phone).strip()
            password = payload.get("password") or ""

            if not display_name or not company or not phone or not password:
                self.error_json(400, "请完整填写客户单位名称、姓名、手机号和初始密码")
                return
            if not re.fullmatch(r"1[3-9]\d{9}", phone):
                self.error_json(400, "请输入正确的 11 位手机号码")
                return
            if len(password) < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
                self.error_json(400, "初始密码至少 8 位，并同时包含字母和数字")
                return

            role = "member"
            user_type = "external"

        timestamp = now_iso()
        with db() as conn:
            if phone:
                existing = conn.execute(
                    "select id from users where username in (?, ?) or (phone != '' and phone in (?, ?)) limit 1",
                    (username, phone, username, phone),
                ).fetchone()
            else:
                existing = conn.execute(
                    "select id from users where username = ? or (phone != '' and phone = ?) limit 1",
                    (username, username),
                ).fetchone()
            if existing:
                self.error_json(409, "该登录账号或手机号已存在")
                return
            cur = conn.execute(
                """
                insert into users
                (username, password_hash, role, display_name, company, phone, user_type, status, review_note, created_at, updated_at)
                values (?, ?, ?, ?, ?, ?, ?, 'active', '', ?, ?)
                """,
                (username, hash_password(password), role, display_name, company, phone, user_type, timestamp, timestamp),
            )
            row = conn.execute("select * from users where id = ?", (cur.lastrowid,)).fetchone()
        self.write_json({"ok": True, "user": user_row_to_dict(row)})

    def handle_admin_update_user(self, user_id: int | None) -> None:
        actor = self.require_admin()
        if not actor:
            return
        if not user_id:
            self.error_json(400, "无效用户 ID")
            return
        payload = self.read_json()
        with db() as conn:
            target = conn.execute("select * from users where id = ?", (user_id,)).fetchone()
            if not target:
                self.error_json(404, "用户不存在")
                return
            if target["role"] == MANAGER_ROLE:
                self.error_json(403, "管理人员账号不可在此修改，如需改密请前往「账号安全」")
                return
            if target["id"] == actor["id"]:
                self.error_json(403, "不能在此修改当前登录账号")
                return

            target_is_internal = target["role"] in STAFF_ROLES
            if target_is_internal and actor["role"] != MANAGER_ROLE:
                self.error_json(403, "仅管理人员可修改或管理内部人员账号")
                return

            new_status = (payload.get("status") or target["status"] or "active").strip()
            allowed_statuses = {"active", "disabled"} if target_is_internal else USER_STATUSES
            if new_status not in allowed_statuses:
                self.error_json(400, "账号状态不正确")
                return
            review_note = (payload.get("review_note") if "review_note" in payload else (target["review_note"] or "")).strip()

            display_name = (payload.get("display_name") if "display_name" in payload else (target["display_name"] or "")).strip()
            if not display_name:
                display_name = target["display_name"] or ""
            company = (payload.get("company") if "company" in payload else (target["company"] or "")).strip()
            if target_is_internal and not company:
                company = "山东众信"

            username = target["username"]
            phone = target["phone"] or ""
            if target_is_internal:
                if "username" in payload and (payload.get("username") or "").strip():
                    cand_user = (payload.get("username") or "").strip()
                    if not re.fullmatch(r"[A-Za-z0-9_.\-]{3,32}", cand_user):
                        self.error_json(400, "登录账号需为 3~32 位字母、数字、下划线或手机号")
                        return
                    if cand_user.lower() in {"admin", MANAGER_USERNAME}:
                        self.error_json(409, "该登录账号为系统保留账号，请更换其他名称")
                        return
                    dup_u = conn.execute(
                        "select id from users where id != ? and (username = ? or (phone != '' and phone = ?)) limit 1",
                        (user_id, cand_user, cand_user),
                    ).fetchone()
                    if dup_u:
                        self.error_json(409, "该登录账号已被其他用户使用")
                        return
                    username = cand_user
                if "phone" in payload:
                    cand_phone = re.sub(r"\s+", "", (payload.get("phone") or "").strip())
                    if cand_phone and not re.fullmatch(r"1[3-9]\d{9}", cand_phone):
                        self.error_json(400, "请输入正确的 11 位手机号码（或留空）")
                        return
                    if cand_phone:
                        dup_p = conn.execute(
                            "select id from users where id != ? and (username = ? or (phone != '' and phone = ?)) limit 1",
                            (user_id, cand_phone, cand_phone),
                        ).fetchone()
                        if dup_p:
                            self.error_json(409, "该手机号已被其他用户使用")
                            return
                    phone = cand_phone

            password_hash = target["password_hash"]
            reset_password = (payload.get("new_password") or "").strip()
            should_revoke_sessions = new_status != "active" or username != target["username"]
            if reset_password:
                if len(reset_password) < 8 or not re.search(r"[A-Za-z]", reset_password) or not re.search(r"\d", reset_password):
                    self.error_json(400, "密码至少 8 位，并同时包含字母和数字")
                    return
                password_hash = hash_password(reset_password)
                should_revoke_sessions = True

            norm_role = "staff" if target_is_internal else "member"
            norm_type = "internal" if target_is_internal else "external"
            conn.execute(
                """
                update users
                set username = ?, display_name = ?, company = ?, phone = ?,
                    role = ?, user_type = ?, status = ?, review_note = ?,
                    password_hash = ?, updated_at = ?
                where id = ?
                """,
                (
                    username,
                    display_name,
                    company,
                    phone,
                    norm_role,
                    norm_type,
                    new_status,
                    review_note,
                    password_hash,
                    now_iso(),
                    user_id,
                ),
            )
            if should_revoke_sessions:
                conn.execute("delete from sessions where user_id = ?", (user_id,))
            row = conn.execute("select * from users where id = ?", (user_id,)).fetchone()
        self.write_json({"ok": True, "user": user_row_to_dict(row)})

    def handle_admin_delete_user(self, user_id: int | None) -> None:
        actor = self.require_admin()
        if not actor:
            return
        if not user_id:
            self.error_json(400, "无效用户 ID")
            return
        with db() as conn:
            target = conn.execute("select * from users where id = ?", (user_id,)).fetchone()
            if not target:
                self.error_json(404, "用户不存在")
                return
            if target["role"] == MANAGER_ROLE:
                self.error_json(403, "管理人员账号不可删除")
                return
            if target["id"] == actor["id"]:
                self.error_json(403, "不能删除当前登录账号")
                return
            if target["role"] in STAFF_ROLES and actor["role"] != MANAGER_ROLE:
                self.error_json(403, "仅管理人员可删除内部人员账号")
                return
            conn.execute("delete from sessions where user_id = ?", (user_id,))
            conn.execute("delete from users where id = ?", (user_id,))
        self.write_json({"ok": True})

    def handle_admin_download_logs(self, parsed) -> None:
        if not self.require_admin():
            return
        qs = parse_qs(parsed.query)
        limit = positive_int(qs.get("limit", ["100"])[0], 100, 300)
        with db() as conn:
            rows = conn.execute(
                "select * from download_logs order by id desc limit ?",
                (limit,),
            ).fetchall()
        self.write_json({"ok": True, "logs": [download_log_row_to_dict(row) for row in rows]})

    def handle_admin_serve_report_file(self, base_dir: Path, filename: str) -> None:
        if not self.require_admin():
            return
        safe_name = Path(filename or "").name
        if not safe_name:
            self.error_json(404, "文件不存在")
            return
        resolved_base = base_dir.resolve()
        file_path = (base_dir / safe_name).resolve()
        if file_path.parent != resolved_base or not file_path.is_file():
            self.error_json(404, "文件不存在")
            return
        data = file_path.read_bytes()
        suffix = file_path.suffix.lower()
        mime_map = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
            ".bmp": "image/bmp",
        }
        ctype = mime_map.get(suffix, "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "private, max-age=300")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_admin_get_report_presets(self) -> None:
        if not self.require_admin():
            return
        with db() as conn:
            org = get_report_org_settings(conn)
            ap_rows = conn.execute(
                "select * from report_appraisers order by sort_order desc, id asc"
            ).fetchall()
        self.write_json(
            {
                "ok": True,
                "templates": list(REPORT_TEMPLATES.values()),
                "org": org,
                "appraisers": [report_appraiser_row_to_dict(r) for r in ap_rows],
            }
        )

    def handle_admin_save_report_presets(self) -> None:
        if not self.require_admin():
            return
        content_type = self.headers.get("Content-Type", "")
        fields_dict: dict[str, str] = {}
        files_multi: dict[str, list[tuple[str, bytes]]] = {}
        if "multipart/form-data" in content_type:
            parsed_form = self.parse_multipart(MAX_REPORT_UPLOAD_BYTES)
            if parsed_form is None:
                return
            fields_multi, files_multi = parsed_form
            for k, vals in fields_multi.items():
                if vals:
                    fields_dict[k] = vals[-1].strip()
        else:
            payload = self.read_json()
            for k, v in payload.items():
                if v is not None:
                    fields_dict[k] = str(v).strip()

        REPORT_PRESETS_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = now_iso()

        file_updates: list[tuple[str, str]] = []
        for field_key, setting_key, prefix in (
            ("org_license_file", "report_org_license_img", "org_lic"),
            ("org_qual_file", "report_org_qual_img", "org_qual"),
        ):
            uploaded = files_multi.get(field_key) or []
            if not uploaded:
                continue
            orig_name, raw_bytes = uploaded[0]
            suffix = Path(orig_name).suffix.lower() or self.detect_image_suffix(raw_bytes)
            if suffix not in REPORT_IMAGE_SUFFIXES:
                self.error_json(400, f"证照图片“{orig_name}”格式不支持（仅支持 jpg/png/webp/bmp）")
                return
            try:
                norm_bytes = normalize_uploaded_image(raw_bytes, max_long_edge=1800, jpeg_quality=86)
            except Exception:
                self.error_json(400, f"无法解析图片文件“{orig_name}”")
                return
            stored_name = f"{prefix}-{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(4)}.jpg"
            (REPORT_PRESETS_DIR / stored_name).write_bytes(norm_bytes)
            file_updates.append((setting_key, stored_name))

        with db() as conn:
            for k in DEFAULT_ORG_CONFIG:
                if k in fields_dict and fields_dict[k]:
                    conn.execute(
                        """
                        insert into site_settings (key, value, updated_at) values (?, ?, ?)
                        on conflict(key) do update set value = excluded.value, updated_at = excluded.updated_at
                        """,
                        (f"report_{k}", fields_dict[k], timestamp),
                    )
            for setting_key, new_stored_name in file_updates:
                old_row = conn.execute("select value from site_settings where key = ?", (setting_key,)).fetchone()
                old_name = Path((old_row["value"] if old_row else "").strip()).name
                conn.execute(
                    """
                    insert into site_settings (key, value, updated_at) values (?, ?, ?)
                    on conflict(key) do update set value = excluded.value, updated_at = excluded.updated_at
                    """,
                    (setting_key, new_stored_name, timestamp),
                )
                if old_name and not old_name.startswith("preset_") and old_name != new_stored_name:
                    old_path = (REPORT_PRESETS_DIR / old_name).resolve()
                    if old_path.parent == REPORT_PRESETS_DIR.resolve():
                        old_path.unlink(missing_ok=True)
            org = get_report_org_settings(conn)
        self.write_json({"ok": True, "org": org})

    def handle_admin_save_report_appraiser(self, appraiser_id: int | None = None) -> None:
        if not self.require_admin():
            return
        content_type = self.headers.get("Content-Type", "")
        fields_dict: dict[str, str] = {}
        files_multi: dict[str, list[tuple[str, bytes]]] = {}
        if "multipart/form-data" in content_type:
            parsed_form = self.parse_multipart(MAX_REPORT_UPLOAD_BYTES)
            if parsed_form is None:
                return
            fields_multi, files_multi = parsed_form
            for k, vals in fields_multi.items():
                if vals:
                    fields_dict[k] = vals[-1].strip()
        else:
            payload = self.read_json()
            for k, v in payload.items():
                if v is not None:
                    fields_dict[k] = str(v).strip()

        name = (fields_dict.get("name") or "").strip()
        reg_no = (fields_dict.get("reg_no") or "").strip()
        status = (fields_dict.get("status") or "active").strip()
        if status not in ("active", "disabled"):
            status = "active"
        try:
            sort_order = int(fields_dict.get("sort_order") or "50")
        except ValueError:
            sort_order = 50

        if not name or not reg_no:
            self.error_json(400, "请填写估价师姓名和注册号")
            return

        new_cert_stored = ""
        uploaded = [*files_multi.get("cert_file", []), *files_multi.get("file", [])]
        if uploaded:
            orig_name, raw_bytes = uploaded[0]
            suffix = Path(orig_name).suffix.lower() or self.detect_image_suffix(raw_bytes)
            if suffix not in REPORT_IMAGE_SUFFIXES:
                self.error_json(400, "证书扫描件仅支持 jpg/png/webp/bmp 图片")
                return
            try:
                norm_bytes = normalize_uploaded_image(raw_bytes, max_long_edge=1800, jpeg_quality=86)
            except Exception:
                self.error_json(400, "无法解析上传的证书图片")
                return
            REPORT_PRESETS_DIR.mkdir(parents=True, exist_ok=True)
            new_cert_stored = f"ap-{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(4)}.jpg"
            (REPORT_PRESETS_DIR / new_cert_stored).write_bytes(norm_bytes)

        timestamp = now_iso()
        old_cert_to_delete = ""
        with db() as conn:
            if appraiser_id:
                existing = conn.execute("select * from report_appraisers where id = ?", (appraiser_id,)).fetchone()
                if not existing:
                    if new_cert_stored:
                        (REPORT_PRESETS_DIR / new_cert_stored).unlink(missing_ok=True)
                    self.error_json(404, "估价师记录不存在")
                    return
                cert_name = new_cert_stored or existing["cert_stored_name"]
                if new_cert_stored and existing["cert_stored_name"]:
                    old_cert_to_delete = existing["cert_stored_name"]
                conn.execute(
                    """
                    update report_appraisers
                    set name = ?, reg_no = ?, cert_stored_name = ?, sort_order = ?, status = ?, updated_at = ?
                    where id = ?
                    """,
                    (name, reg_no, cert_name, sort_order, status, timestamp, appraiser_id),
                )
            else:
                cur = conn.execute(
                    """
                    insert into report_appraisers
                    (name, reg_no, cert_stored_name, sort_order, status, created_at, updated_at)
                    values (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (name, reg_no, new_cert_stored, sort_order, status, timestamp, timestamp),
                )
                appraiser_id = cur.lastrowid
            row = conn.execute("select * from report_appraisers where id = ?", (appraiser_id,)).fetchone()

        if old_cert_to_delete and not old_cert_to_delete.startswith("preset_"):
            old_path = (REPORT_PRESETS_DIR / Path(old_cert_to_delete).name).resolve()
            if old_path.parent == REPORT_PRESETS_DIR.resolve():
                old_path.unlink(missing_ok=True)

        self.write_json({"ok": True, "appraiser": report_appraiser_row_to_dict(row)})

    def handle_admin_delete_report_appraiser(self, appraiser_id: int | None) -> None:
        if not self.require_admin():
            return
        if not appraiser_id:
            self.error_json(400, "无效估价师 ID")
            return
        old_cert = ""
        with db() as conn:
            row = conn.execute("select cert_stored_name from report_appraisers where id = ?", (appraiser_id,)).fetchone()
            if row:
                old_cert = row["cert_stored_name"] or ""
            conn.execute("delete from report_appraisers where id = ?", (appraiser_id,))
        if old_cert and not old_cert.startswith("preset_"):
            old_path = (REPORT_PRESETS_DIR / Path(old_cert).name).resolve()
            if old_path.parent == REPORT_PRESETS_DIR.resolve():
                old_path.unlink(missing_ok=True)
        self.write_json({"ok": True})

    def handle_admin_upload_report_files(self) -> None:
        if not self.require_admin():
            return
        parsed_form = self.parse_multipart(MAX_REPORT_UPLOAD_BYTES)
        if parsed_form is None:
            return
        _, files_multi = parsed_form
        uploaded = [*files_multi.get("files", []), *files_multi.get("file", [])]
        if not uploaded:
            self.error_json(400, "请选择要上传的图片文件")
            return

        REPORT_FILES_DIR.mkdir(parents=True, exist_ok=True)
        saved_items: list[dict] = []
        for orig_name, raw_bytes in uploaded:
            clean_name = Path(orig_name).name.strip() or "photo.jpg"
            suffix = Path(clean_name).suffix.lower() or self.detect_image_suffix(raw_bytes)
            if suffix not in REPORT_IMAGE_SUFFIXES:
                self.error_json(400, f"文件“{clean_name}”格式不支持（仅支持 jpg/jpeg/png/webp/bmp 图片）")
                return
            try:
                norm_bytes = normalize_uploaded_image(raw_bytes, max_long_edge=1800, jpeg_quality=85)
            except Exception:
                self.error_json(400, f"无法解析图片文件“{clean_name}”")
                return
            stored_name = f"rep-{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(5)}.jpg"
            (REPORT_FILES_DIR / stored_name).write_bytes(norm_bytes)
            saved_items.append(
                {
                    "stored_name": stored_name,
                    "original_name": clean_name,
                    "file_size": len(norm_bytes),
                    "url": f"/api/admin/report-files/{quote(stored_name)}",
                }
            )
        self.write_json({"ok": True, "files": saved_items})

    def handle_admin_draft_report_descriptions(self) -> None:
        if not self.require_admin():
            return
        payload = self.read_json()
        descriptions = generate_default_descriptions(payload)
        self.write_json({"ok": True, "descriptions": descriptions})

    def _suggest_next_report_seq(self, conn: sqlite3.Connection, year_str: str) -> str:
        rows = conn.execute(
            "select report_seq from appraisal_reports where report_year = ?",
            (year_str,),
        ).fetchall()
        max_num = 0
        for r in rows:
            seq_txt = (r["report_seq"] or "").strip()
            if seq_txt.isdigit():
                max_num = max(max_num, int(seq_txt))
        return str(max_num + 1).zfill(3)

    def handle_admin_list_reports(self, parsed) -> None:
        if not self.require_admin():
            return
        qs = parse_qs(parsed.query)
        keyword = (qs.get("q", [""])[0] or "").strip()
        year_filter = (qs.get("year", [""])[0] or "").strip()
        where: list[str] = []
        values: list[object] = []
        if year_filter:
            where.append("report_year = ?")
            values.append(year_filter)
        if keyword:
            like = f"%{keyword}%"
            where.append("(report_no like ? or project_name like ? or client_name like ? or location_brief like ?)")
            values.extend([like, like, like, like])
        clause = "where " + " and ".join(where) if where else ""
        cur_year = str(datetime.now().year)
        with db() as conn:
            rows = conn.execute(
                f"select * from appraisal_reports {clause} order by id desc limit 200",
                values,
            ).fetchall()
            next_seq = self._suggest_next_report_seq(conn, year_filter or cur_year)
        self.write_json(
            {
                "ok": True,
                "reports": [appraisal_report_row_to_dict(r, summary_only=True) for r in rows],
                "next_seq": next_seq,
                "current_year": cur_year,
            }
        )

    def handle_admin_get_report(self, report_id: int) -> None:
        if not self.require_admin():
            return
        with db() as conn:
            row = conn.execute("select * from appraisal_reports where id = ?", (report_id,)).fetchone()
        if not row:
            self.error_json(404, "评估报告记录不存在")
            return
        self.write_json({"ok": True, "report": appraisal_report_row_to_dict(row, summary_only=False)})

    def handle_admin_save_report(self, report_id: int | None = None) -> None:
        admin = self.require_admin()
        if not admin:
            return
        payload = self.read_json()

        template_type = str(payload.get("template_type") or "rent_comparison").strip()
        if template_type not in REPORT_TEMPLATES:
            template_type = "rent_comparison"
        tpl_meta = REPORT_TEMPLATES[template_type]

        report_year = str(payload.get("report_year") or datetime.now().year).strip()
        report_seq = normalize_report_seq(payload.get("report_seq"))
        report_no = str(payload.get("report_no") or "").strip() or build_report_no(report_year, report_seq)

        client_name = str(payload.get("client_name") or "").strip()
        location_brief = str(payload.get("location_brief") or "").strip()
        project_name = str(payload.get("project_name") or "").strip()
        if not project_name and location_brief:
            project_name = f"{location_brief}市场租金价格评估"

        if not project_name:
            self.error_json(400, "请填写估价项目名称（或估价对象坐落概括）")
            return
        if not client_name:
            self.error_json(400, "请填写估价委托人")
            return

        purpose = str(payload.get("purpose") or tpl_meta["default_purpose"]).strip()
        survey_date = str(payload.get("survey_date") or "").strip()
        issue_date = str(payload.get("issue_date") or "").strip()
        rounding_mode = str(payload.get("rounding_mode") or "round").strip()
        if rounding_mode not in ("round", "ceil"):
            rounding_mode = "round"

        build_year = str(payload.get("build_year") or "").strip()
        property_attr = str(payload.get("property_attr") or "小区配套商业").strip()
        land_mode = str(payload.get("land_mode") or "出让").strip()
        land_usage = str(payload.get("land_usage") or "商服用地").strip()

        raw_items = payload.get("items")
        if not isinstance(raw_items, list) or not raw_items:
            self.error_json(400, "请至少添加 1 处估价对象房产明细")
            return
        items_norm, total_area_fmt, total_rent_fmt = normalize_items_and_totals(raw_items, rounding_mode=rounding_mode)
        if not any(it.get("name") for it in items_norm):
            self.error_json(400, "请填写估价对象明细中的项目名称/房号")
            return

        raw_desc = payload.get("descriptions")
        descriptions = raw_desc if isinstance(raw_desc, dict) else {}
        if not any(str(v).strip() for v in descriptions.values()):
            descriptions = generate_default_descriptions(
                {
                    "location_brief": location_brief,
                    "build_year": build_year,
                    "property_attr": property_attr,
                    "land_mode": land_mode,
                    "land_usage": land_usage,
                    "items": items_norm,
                }
            )

        raw_ap_ids = payload.get("appraiser_ids")
        appraiser_ids: list[int] = []
        if isinstance(raw_ap_ids, list):
            for x in raw_ap_ids:
                if str(x).isdigit():
                    val = int(x)
                    if val not in appraiser_ids:
                        appraiser_ids.append(val)

        clean_attachments = _enrich_report_attachments(payload.get("attachments"))
        attachments_for_db: dict[str, list[dict]] = {}
        for group, entries in clean_attachments.items():
            attachments_for_db[group] = [
                {
                    "stored_name": e["stored_name"],
                    "original_name": e["original_name"],
                    "file_size": e["file_size"],
                }
                for e in entries
            ]

        timestamp = now_iso()
        with db() as conn:
            if report_id:
                existing = conn.execute("select id from appraisal_reports where id = ?", (report_id,)).fetchone()
                if not existing:
                    self.error_json(404, "评估报告记录不存在")
                    return
                conn.execute(
                    """
                    update appraisal_reports set
                        template_type = ?, report_year = ?, report_seq = ?, report_no = ?,
                        project_name = ?, client_name = ?, location_brief = ?, purpose = ?,
                        survey_date = ?, issue_date = ?, rounding_mode = ?, build_year = ?,
                        property_attr = ?, land_mode = ?, land_usage = ?, items_json = ?,
                        descriptions_json = ?, appraiser_ids_json = ?, attachments_json = ?,
                        total_area = ?, total_rent = ?, updated_at = ?
                    where id = ?
                    """,
                    (
                        template_type,
                        report_year,
                        report_seq,
                        report_no,
                        project_name,
                        client_name,
                        location_brief,
                        purpose,
                        survey_date,
                        issue_date,
                        rounding_mode,
                        build_year,
                        property_attr,
                        land_mode,
                        land_usage,
                        json.dumps(items_norm, ensure_ascii=False),
                        json.dumps(descriptions, ensure_ascii=False),
                        json.dumps(appraiser_ids, ensure_ascii=False),
                        json.dumps(attachments_for_db, ensure_ascii=False),
                        total_area_fmt,
                        total_rent_fmt,
                        timestamp,
                        report_id,
                    ),
                )
            else:
                cur = conn.execute(
                    """
                    insert into appraisal_reports (
                        template_type, report_year, report_seq, report_no,
                        project_name, client_name, location_brief, purpose,
                        survey_date, issue_date, rounding_mode, build_year,
                        property_attr, land_mode, land_usage, items_json,
                        descriptions_json, appraiser_ids_json, attachments_json,
                        total_area, total_rent, created_by, created_at, updated_at
                    ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        template_type,
                        report_year,
                        report_seq,
                        report_no,
                        project_name,
                        client_name,
                        location_brief,
                        purpose,
                        survey_date,
                        issue_date,
                        rounding_mode,
                        build_year,
                        property_attr,
                        land_mode,
                        land_usage,
                        json.dumps(items_norm, ensure_ascii=False),
                        json.dumps(descriptions, ensure_ascii=False),
                        json.dumps(appraiser_ids, ensure_ascii=False),
                        json.dumps(attachments_for_db, ensure_ascii=False),
                        total_area_fmt,
                        total_rent_fmt,
                        admin["username"],
                        timestamp,
                        timestamp,
                    ),
                )
                report_id = cur.lastrowid
            row = conn.execute("select * from appraisal_reports where id = ?", (report_id,)).fetchone()
            next_seq = self._suggest_next_report_seq(conn, report_year)

        self.write_json(
            {
                "ok": True,
                "report": appraisal_report_row_to_dict(row, summary_only=False),
                "next_seq": next_seq,
            }
        )

    def handle_admin_delete_report(self, report_id: int | None) -> None:
        if not self.require_admin():
            return
        if not report_id:
            self.error_json(400, "无效评估报告 ID")
            return
        candidate_files: set[str] = set()
        still_referenced: set[str] = set()
        with db() as conn:
            row = conn.execute("select attachments_json from appraisal_reports where id = ?", (report_id,)).fetchone()
            if not row:
                self.error_json(404, "评估报告记录不存在")
                return
            try:
                att = json.loads(row["attachments_json"] or "{}")
            except ValueError:
                att = {}
            for entries in (att.values() if isinstance(att, dict) else []):
                if isinstance(entries, list):
                    for item in entries:
                        sname = Path(str(item.get("stored_name") if isinstance(item, dict) else item)).name
                        if sname:
                            candidate_files.add(sname)
            conn.execute("delete from appraisal_reports where id = ?", (report_id,))
            if candidate_files:
                other_rows = conn.execute("select attachments_json from appraisal_reports").fetchall()
                for orow in other_rows:
                    txt = orow["attachments_json"] or ""
                    for sname in candidate_files:
                        if sname in txt:
                            still_referenced.add(sname)

        for sname in candidate_files - still_referenced:
            fpath = (REPORT_FILES_DIR / sname).resolve()
            if fpath.parent == REPORT_FILES_DIR.resolve():
                fpath.unlink(missing_ok=True)
        self.write_json({"ok": True})

    def handle_admin_export_report_docx(self, report_id: int) -> None:
        if not self.require_admin():
            return
        with db() as conn:
            row = conn.execute("select * from appraisal_reports where id = ?", (report_id,)).fetchone()
            if not row:
                self.error_json(404, "评估报告记录不存在")
                return
            report_dict = appraisal_report_row_to_dict(row, summary_only=False)
            org = get_report_org_settings(conn)
            ap_rows = conn.execute("select * from report_appraisers").fetchall()

        ap_map = {r["id"]: report_appraiser_row_to_dict(r) for r in ap_rows}
        selected_appraisers = [ap_map[aid] for aid in report_dict["appraiser_ids"] if aid in ap_map]
        if not selected_appraisers:
            selected_appraisers = [
                report_appraiser_row_to_dict(r)
                for r in ap_rows
                if (r["status"] or "active") == "active"
            ][:2]

        resolved_attachments: dict[str, list[Path]] = {}
        resolved_files_base = REPORT_FILES_DIR.resolve()
        for group in REPORT_ATTACHMENT_GROUPS:
            paths: list[Path] = []
            for entry in report_dict["attachments"].get(group, []):
                sname = Path(entry["stored_name"]).name
                p = (REPORT_FILES_DIR / sname).resolve()
                if p.parent == resolved_files_base and p.is_file():
                    paths.append(p)
            resolved_attachments[group] = paths

        resolved_presets_base = REPORT_PRESETS_DIR.resolve()
        org_lic_paths: list[Path] = []
        if org.get("org_license_img"):
            p = (REPORT_PRESETS_DIR / Path(org["org_license_img"]).name).resolve()
            if p.parent == resolved_presets_base and p.is_file():
                org_lic_paths.append(p)
        resolved_attachments["org_license"] = org_lic_paths

        org_qual_paths: list[Path] = []
        if org.get("org_qual_img"):
            p = (REPORT_PRESETS_DIR / Path(org["org_qual_img"]).name).resolve()
            if p.parent == resolved_presets_base and p.is_file():
                org_qual_paths.append(p)
        resolved_attachments["org_qualification"] = org_qual_paths

        ap_cert_paths: list[Path] = []
        for ap in selected_appraisers:
            cname = Path(ap.get("cert_stored_name") or "").name
            if cname:
                p = (REPORT_PRESETS_DIR / cname).resolve()
                if p.parent == resolved_presets_base and p.is_file():
                    ap_cert_paths.append(p)
        resolved_attachments["appraiser_certs"] = ap_cert_paths

        try:
            docx_bytes = render_appraisal_report_docx(
                report_data=report_dict,
                org_config=org,
                selected_appraisers=selected_appraisers,
                resolved_attachments=resolved_attachments,
            )
        except Exception as exc:
            self.error_json(500, f"生成 Word 报告失败：{exc}")
            return

        bad_chars = r'[\\/:*?"<>|\r\n]+'
        safe_no = re.sub(bad_chars, "_", report_dict["report_no"]).strip()
        safe_proj = re.sub(bad_chars, "_", report_dict["project_name"]).strip()[:40]
        download_name = f"{safe_no}-{safe_proj}.docx" if safe_proj else f"{safe_no}.docx"
        ascii_fallback = f"appraisal-report-{report_id}.docx"
        encoded_name = quote(download_name, safe="")

        self.send_response(200)
        self.send_header(
            "Content-Type",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        self.send_header(
            "Content-Disposition",
            f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded_name}',
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(docx_bytes)))
        self.end_headers()
        self.wfile.write(docx_bytes)

    def handle_admin_get_article_templates(self) -> None:
        if not self.require_admin():
            return
        with db() as conn:
            oa_cfg = get_wechat_oa_settings(conn, include_secret=False)
        footer_html = build_brand_footer_html(
            DEFAULT_OA_QR_PATH,
            str(oa_cfg.get("wx_oa_miniprogram_qr") or ""),
        )
        self.write_json({
            "ok": True,
            "templates": TEMPLATE_CATALOG,
            "footer_html": footer_html,
            "oa_configured": bool(oa_cfg.get("has_secret")),
            "oa_appid": oa_cfg.get("wx_oa_appid"),
        })

    def handle_admin_render_article_template(self) -> None:
        if not self.require_admin():
            return
        payload = self.read_json()
        with db() as conn:
            oa_cfg = get_wechat_oa_settings(conn, include_secret=False)
        raw_images = payload.get("images")
        images = [str(x).strip() for x in raw_images if str(x).strip()] if isinstance(raw_images, list) else []
        html_out = render_template_html(
            template_id=(payload.get("template_id") or "auction_blue").strip(),
            title=(payload.get("title") or "").strip(),
            summary=(payload.get("summary") or "").strip(),
            body_text=payload.get("body_text") or "",
            images=images,
            meta=payload.get("meta") if isinstance(payload.get("meta"), dict) else {},
            published_at=(payload.get("published_at") or datetime.now().strftime("%Y-%m-%d")).strip(),
            include_footer=bool(payload.get("include_footer", True)),
            oa_qr_path=DEFAULT_OA_QR_PATH,
            mp_qr_path=str(oa_cfg.get("wx_oa_miniprogram_qr") or ""),
        )
        self.write_json({"ok": True, "html": html_out})

    def handle_admin_get_wechat_oa_status(self) -> None:
        if not self.require_admin():
            return
        with db() as conn:
            cfg = get_wechat_oa_settings(conn, include_secret=False)
        self.write_json({
            "ok": True,
            "wx_oa_appid": cfg["wx_oa_appid"],
            "has_secret": cfg["has_secret"],
            "wx_oa_auto_footer": cfg["wx_oa_auto_footer"],
        })

    def handle_admin_get_wechat_oa_settings(self) -> None:
        if not self.require_manager():
            return
        with db() as conn:
            cfg = get_wechat_oa_settings(conn, include_secret=False)
        self.write_json({"ok": True, "settings": cfg})

    def handle_admin_save_wechat_oa_settings(self) -> None:
        if not self.require_manager():
            return
        payload = self.read_json()
        appid = (payload.get("wx_oa_appid") or DEFAULT_WX_OA_APPID).strip()[:64]
        appsecret = (payload.get("wx_oa_appsecret") or "").strip()[:128]
        author = (payload.get("wx_oa_author") or DEFAULT_WX_OA_AUTHOR).strip()[:32]
        default_cover = (payload.get("wx_oa_default_cover") or DEFAULT_WX_OA_COVER).strip()[:300]
        mp_qr = (payload.get("wx_oa_miniprogram_qr") or "").strip()[:300]
        auto_footer = "1" if payload.get("wx_oa_auto_footer", True) else "0"
        timestamp = now_iso()

        updates: list[tuple[str, str]] = [
            ("wx_oa_appid", appid),
            ("wx_oa_author", author),
            ("wx_oa_default_cover", default_cover),
            ("wx_oa_miniprogram_qr", mp_qr),
            ("wx_oa_auto_footer", auto_footer),
        ]
        if appsecret:
            updates.append(("wx_oa_appsecret", appsecret))

        with db() as conn:
            for k, v in updates:
                conn.execute(
                    """
                    insert into site_settings (key, value, updated_at) values (?, ?, ?)
                    on conflict(key) do update set value = excluded.value, updated_at = excluded.updated_at
                    """,
                    (k, v, timestamp),
                )
            cfg = get_wechat_oa_settings(conn, include_secret=False)
        invalidate_wechat_token_cache()
        self.write_json({"ok": True, "settings": cfg})

    def handle_admin_test_wechat_oa(self) -> None:
        if not self.require_manager():
            return
        with db() as conn:
            cfg = get_wechat_oa_settings(conn, include_secret=True)
        try:
            get_access_token(str(cfg["wx_oa_appid"]), str(cfg["wx_oa_appsecret"]), force_refresh=True)
        except RuntimeError as exc:
            self.error_json(400, str(exc))
            return
        self.write_json({"ok": True, "message": f"服务号（{cfg['wx_oa_appid']}）连接验证成功，可随时一键推送图文到草稿箱！"})

    def handle_admin_sync_article_wechat(self, article_id: int) -> None:
        if not self.require_admin():
            return
        payload = self.read_json()
        publish_now = bool(payload.get("publish_now"))
        with db() as conn:
            row = conn.execute("select * from articles where id = ?", (article_id,)).fetchone()
            if not row:
                self.error_json(404, "文章不存在")
                return
            oa_cfg = get_wechat_oa_settings(conn, include_secret=True)
        article_dict = article_row_to_dict(row)
        try:
            sync_res = sync_article_to_wechat_draft(
                article=article_dict,
                settings={k: str(v) for k, v in oa_cfg.items()},
                root_dir=ROOT,
                site_url=SITE_URL,
                publish_now=publish_now,
            )
        except RuntimeError as exc:
            self.error_json(400, str(exc))
            return

        synced_at = now_iso()
        with db() as conn:
            conn.execute(
                """
                update articles
                set wx_draft_media_id = ?, wx_publish_id = ?, wx_synced_at = ?, updated_at = ?
                where id = ?
                """,
                (
                    sync_res["media_id"],
                    sync_res["publish_id"] or article_dict.get("wx_publish_id") or "",
                    synced_at,
                    synced_at,
                    article_id,
                ),
            )
            updated_row = conn.execute("select * from articles where id = ?", (article_id,)).fetchone()
        msg = (
            "已同步并提交到服务号发布队列（不占每月4次群发额度）。"
            if sync_res["published"]
            else ("已更新服务号草稿箱中的图文内容，请前往公众号后台预览群发。" if sync_res["updated"] else "已成功推送至服务号草稿箱，请前往公众号后台预览并群发。")
        )
        self.write_json({
            "ok": True,
            "message": msg,
            "sync": sync_res,
            "article": article_row_to_dict(updated_row),
        })

    def handle_admin_quick_publish_article(self) -> None:
        if not self.require_admin():
            return
        payload = self.read_json()
        title = (payload.get("title") or "").strip()
        if not title:
            self.error_json(400, "请填写标题")
            return
        category = (payload.get("category") or "auction").strip()
        if category not in CATEGORIES:
            category = "auction"
        status = (payload.get("status") or "published").strip()
        if status not in STATUSES:
            status = "published"
        tag = (payload.get("tag") or "").strip()
        if category == "investment" and tag not in INVESTMENT_TAGS:
            tag = tag or "其他"
        published_at = (payload.get("published_at") or datetime.now().strftime("%Y-%m-%d")).strip()
        summary = (payload.get("summary") or "").strip()
        body_text = (payload.get("body_text") or "").strip()
        template_id = (payload.get("template_id") or "auction_blue").strip()
        raw_images = payload.get("images")
        images = [str(x).strip() for x in raw_images if str(x).strip()] if isinstance(raw_images, list) else []
        cover_image = (payload.get("cover_image") or (images[0] if images else "")).strip()
        download_access = (payload.get("download_access") or "paid").strip()
        if download_access not in DOWNLOAD_ACCESS_MODES:
            download_access = "paid"
        include_footer = bool(payload.get("include_footer", True))
        sync_wechat = bool(payload.get("sync_wechat", False))
        publish_wechat = bool(payload.get("publish_wechat", False))
        meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}

        with db() as conn:
            oa_cfg = get_wechat_oa_settings(conn, include_secret=True)

        body_html = render_template_html(
            template_id=template_id,
            title=title,
            summary=summary,
            body_text=body_text,
            images=images,
            meta=meta,
            published_at=published_at,
            include_footer=include_footer,
            oa_qr_path=DEFAULT_OA_QR_PATH,
            mp_qr_path=str(oa_cfg.get("wx_oa_miniprogram_qr") or ""),
        )
        if not summary:
            plain = re.sub(r"\s+", " ", body_text).strip()
            summary = (plain[:110] + ("..." if len(plain) > 110 else "")) if plain else title

        timestamp = now_iso()
        with db() as conn:
            cur = conn.execute(
                """
                insert into articles
                (title, category, published_at, summary, body, external_url, cover_image, status, sort_order, tag,
                 download_access, fee_amount, fee_note, created_at, updated_at)
                values (?, ?, ?, ?, ?, '', ?, ?, 0, ?, ?, '', '', ?, ?)
                """,
                (title, category, published_at, summary, body_html, cover_image, status, tag, download_access, timestamp, timestamp),
            )
            article_id = cur.lastrowid
            row = conn.execute("select * from articles where id = ?", (article_id,)).fetchone()
        article_dict = article_row_to_dict(row)

        wechat_result: dict[str, object] = {"attempted": False, "ok": False, "message": ""}
        if sync_wechat or publish_wechat:
            wechat_result["attempted"] = True
            try:
                sync_res = sync_article_to_wechat_draft(
                    article=article_dict,
                    settings={k: str(v) for k, v in oa_cfg.items()},
                    root_dir=ROOT,
                    site_url=SITE_URL,
                    publish_now=publish_wechat,
                )
                synced_at = now_iso()
                with db() as conn:
                    conn.execute(
                        "update articles set wx_draft_media_id = ?, wx_publish_id = ?, wx_synced_at = ? where id = ?",
                        (sync_res["media_id"], sync_res["publish_id"], synced_at, article_id),
                    )
                    row = conn.execute("select * from articles where id = ?", (article_id,)).fetchone()
                article_dict = article_row_to_dict(row)
                wechat_result["ok"] = True
                wechat_result["message"] = (
                    "已同步并发布至服务号" if sync_res["published"] else "已同步至服务号草稿箱"
                )
            except RuntimeError as exc:
                wechat_result["ok"] = False
                wechat_result["message"] = str(exc)

        self.write_json({
            "ok": True,
            "article": article_dict,
            "wechat_sync": wechat_result,
        })

    def handle_save_article(self, article_id: int | None = None) -> None:
        if not self.require_admin():
            return
        payload = self.read_json()
        data = self.clean_article_payload(payload)
        if "message" in data:
            self.error_json(400, data["message"])
            return
        timestamp = now_iso()
        with db() as conn:
            if article_id:
                conn.execute(
                    """
                    update articles set
                    title = ?, category = ?, published_at = ?, summary = ?, body = ?, external_url = ?,
                    cover_image = ?, status = ?, sort_order = ?, tag = ?,
                    download_access = ?, fee_amount = ?, fee_note = ?, updated_at = ?
                    where id = ?
                    """,
                    (*data["values"], timestamp, article_id),
                )
            else:
                cur = conn.execute(
                    """
                    insert into articles
                    (title, category, published_at, summary, body, external_url, cover_image, status, sort_order, tag,
                     download_access, fee_amount, fee_note, created_at, updated_at)
                    values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*data["values"], timestamp, timestamp),
                )
                article_id = cur.lastrowid
            if "material_ids" in payload:
                mat_ids = parse_id_list(payload.get("material_ids"))
                conn.execute("delete from article_materials where article_id = ?", (article_id,))
                for mid in mat_ids:
                    conn.execute("insert or ignore into article_materials (article_id, material_id) values (?, ?)", (article_id, mid))
            row = conn.execute("select * from articles where id = ?", (article_id,)).fetchone()
            mat_map = article_material_ids_map(conn, [article_id])
        article_dict = article_row_to_dict(row)
        article_dict["material_ids"] = mat_map.get(article_id, [])
        self.write_json({"ok": True, "article": article_dict})

    def clean_article_payload(self, payload: dict) -> dict:
        title = (payload.get("title") or "").strip()
        category = payload.get("category") or "industry"
        status = payload.get("status") or "draft"
        if not title:
            return {"message": "请填写标题"}
        if category not in CATEGORIES:
            return {"message": "栏目类型不正确"}
        if status not in STATUSES:
            return {"message": "状态不正确"}
        published_at = (payload.get("published_at") or datetime.now().strftime("%Y-%m-%d")).strip()
        summary = (payload.get("summary") or "").strip()
        body = (payload.get("body") or "").strip()
        external_url = (payload.get("external_url") or "").strip()
        cover_image = (payload.get("cover_image") or "").strip()
        tag = (payload.get("tag") or "").strip()
        download_access = (payload.get("download_access") or "paid").strip()
        if download_access not in DOWNLOAD_ACCESS_MODES:
            download_access = "paid"
        fee_amount = (payload.get("fee_amount") or "").strip()[:30]
        fee_note = (payload.get("fee_note") or "").strip()[:500]
        try:
            sort_order = int(payload.get("sort_order") or 0)
        except ValueError:
            sort_order = 0
        return {
            "values": (
                title, category, published_at, summary, body, external_url, cover_image,
                status, sort_order, tag, download_access, fee_amount, fee_note,
            )
        }

    def handle_upload(self) -> None:
        if not self.require_admin():
            return
        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in content_type or "boundary=" not in content_type:
            self.error_json(400, "请上传文件")
            return
        boundary = content_type.split("boundary=", 1)[1].strip().strip('"').encode("utf-8")
        length = int(self.headers.get("Content-Length", "0"))
        if length > MAX_UPLOAD_BYTES:
            self.error_json(413, "图片大小不能超过 5MB")
            return
        data = self.rfile.read(length)
        marker = b"--" + boundary
        for part in data.split(marker):
            if b"filename=" not in part:
                continue
            header, _, body = part.partition(b"\r\n\r\n")
            if not body:
                continue
            body = body.rsplit(b"\r\n", 1)[0]
            if len(body) > MAX_UPLOAD_BYTES:
                self.error_json(413, "图片大小不能超过 5MB")
                return
            filename = self.extract_filename(header.decode("utf-8", errors="ignore"))
            suffix = Path(filename).suffix.lower() or self.detect_image_suffix(body)
            if suffix not in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
                self.error_json(400, "仅支持 jpg、png、webp、gif 图片")
                return
            saved = f"{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(4)}{suffix}"
            path = UPLOAD_DIR / saved
            path.write_bytes(body)
            self.write_json({"ok": True, "path": f"uploads/{saved}"})
            return
        self.error_json(400, "未找到上传文件")

    def extract_filename(self, header: str) -> str:
        utf8_match = re.search(r"filename\*\s*=\s*UTF-8''([^\r\n;]+)", header, re.IGNORECASE)
        if utf8_match:
            decoded = unquote(utf8_match.group(1).strip().strip('"'))
            if decoded:
                return decoded

        match = re.search(r'filename="([^"]+)"', header)
        if match:
            return match.group(1) or "upload.jpg"

        match = re.search(r"filename=([^\r\n;]+)", header)
        if match:
            return match.group(1).strip() or "upload.jpg"

        return "upload.jpg"

    def detect_image_suffix(self, data: bytes) -> str:
        if data.startswith(b"\xff\xd8\xff"):
            return ".jpg"
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            return ".png"
        if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
            return ".gif"
        if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
            return ".webp"
        return ""

    def article_id_from_path(self, path: str) -> int | None:
        try:
            return int(path.rstrip("/").split("/")[-1])
        except ValueError:
            return None


def main() -> None:
    init_db()
    port = int(os.environ.get("PORT", "8080"))
    os.chdir(ROOT)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), CMSHandler)
    print(f"Zhongxin CMS running at http://127.0.0.1:{port}")
    print(f"Sole manager account: {MANAGER_USERNAME} (add internal staff via /admin)")
    print("Production note: change the password, back up data/content.db and uploads/, and run behind HTTPS/reverse proxy.")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
