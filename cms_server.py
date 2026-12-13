from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import smtplib
import sqlite3
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from html import escape as html_escape
from http import cookies
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse
from xml.sax.saxutils import escape


ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
UPLOAD_DIR = ROOT / "uploads"
MATERIALS_DIR = DATA_DIR / "materials"
DB_PATH = DATA_DIR / "content.db"
SITE_URL = os.environ.get("SITE_URL", "https://zhongxinpm.cn").rstrip("/")
SESSION_SECONDS = 60 * 60 * 8
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_MATERIAL_BYTES = 20 * 1024 * 1024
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
ADMIN_ROLES = {"super_admin", "admin", "editor"}
USER_ROLES = {"super_admin", "admin", "editor", "member"}
USER_TYPES = {"external", "internal"}
USER_STATUSES = {"pending", "active", "rejected", "disabled"}
MATERIAL_CATEGORIES = {"响应文件", "竞买须知", "标的清单", "补充材料", "其他材料"}
MATERIAL_STATUSES = {"published", "archived"}
MATERIAL_SUFFIXES = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".zip", ".rar"}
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


def user_row_to_dict(row: sqlite3.Row) -> dict:
    role = row["role"]
    return {
        "id": row["id"],
        "username": row["username"],
        "role": role,
        "is_admin": role in ADMIN_ROLES,
        "display_name": row["display_name"] or "",
        "company": row["company"] or "",
        "phone": row["phone"] or "",
        "user_type": row["user_type"] or "external",
        "status": row["status"] or "active",
        "review_note": row["review_note"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"] or row["created_at"],
    }


def material_row_to_dict(row: sqlite3.Row, include_internal: bool = False) -> dict:
    keys = row.keys()
    item = {
        "id": row["id"],
        "title": row["title"],
        "project_name": row["project_name"] or "",
        "category": row["category"] or "响应文件",
        "article_id": row["article_id"],
        "article_title": row["article_title"] if "article_title" in keys and row["article_title"] else "",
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


def ensure_columns(conn: sqlite3.Connection, table: str, definitions: list[tuple[str, str]]) -> None:
    existing = {row[1] for row in conn.execute(f"pragma table_info({table})").fetchall()}
    for col_name, col_def in definitions:
        if col_name not in existing:
            conn.execute(f"alter table {table} add column {col_name} {col_def}")


def init_db() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    UPLOAD_DIR.mkdir(exist_ok=True)
    MATERIALS_DIR.mkdir(parents=True, exist_ok=True)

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

        admin = conn.execute("select id from users where username = 'admin'").fetchone()
        if not admin:
            password = os.environ.get("CMS_ADMIN_PASSWORD", "admin123")
            timestamp = now_iso()
            conn.execute(
                """
                insert into users
                (username, password_hash, role, display_name, company, user_type, status, created_at, updated_at)
                values (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("admin", hash_password(password), "super_admin", "系统管理员", "山东众信", "internal", "active", timestamp, timestamp),
            )

        count = conn.execute("select count(*) from articles").fetchone()[0]
        if count == 0:
            seed_articles(conn)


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
        if first in {"data", ".git", "__pycache__"} or first.startswith("."):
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
            self.handle_download_material(material_id)
            return
        if parsed.path == "/api/admin/articles":
            self.handle_admin_articles(parsed)
            return
        if parsed.path == "/api/admin/inquiries":
            self.handle_admin_inquiries(parsed)
            return
        if parsed.path == "/api/admin/materials":
            self.handle_admin_materials(parsed)
            return
        if parsed.path == "/api/admin/users":
            self.handle_admin_users(parsed)
            return
        if parsed.path == "/api/admin/download-logs":
            self.handle_admin_download_logs(parsed)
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
        self.not_found()

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/admin/articles/"):
            article_id = self.article_id_from_path(parsed.path)
            if not article_id:
                self.error_json(400, "无效文章 ID")
                return
            if not self.require_admin():
                return
            with db() as conn:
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
        self.write_json({"ok": True, "articles": [article_row_to_dict(row) for row in rows]})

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
        body = json_bytes({"ok": True, "user": user_info, "redirect": redirect_to})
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
        user_type = (payload.get("user_type") or "external").strip()
        if user_type not in USER_TYPES:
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
            "message": "注册申请已提交，管理员审核通过后即可使用手机号登录下载响应文件。",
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
        min_len = 10 if user["role"] in ADMIN_ROLES else 8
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

    def handle_public_materials(self, parsed) -> None:
        qs = parse_qs(parsed.query)
        article_id_raw = (qs.get("article_id", [""])[0] or "").strip()
        category = (qs.get("category", [""])[0] or "").strip()
        keyword = (qs.get("q", [""])[0] or "").strip()
        user = self.current_user()

        if not article_id_raw and not user:
            self.error_json(401, "请先登录后查看拍卖资料")
            return

        where = ["m.status = 'published'"]
        values: list[object] = []
        if article_id_raw:
            try:
                where.append("m.article_id = ?")
                values.append(int(article_id_raw))
            except ValueError:
                self.error_json(400, "无效文章 ID")
                return
        if category:
            where.append("m.category = ?")
            values.append(category)
        if keyword:
            like = f"%{keyword}%"
            where.append("(m.title like ? or m.project_name like ? or m.original_name like ? or m.summary like ?)")
            values.extend([like, like, like, like])

        with db() as conn:
            rows = conn.execute(
                f"""
                select m.*, a.title as article_title
                from materials m
                left join articles a on a.id = m.article_id
                where {' and '.join(where)}
                order by m.sort_order desc, datetime(m.updated_at) desc, m.id desc
                """,
                values,
            ).fetchall()
        self.write_json({
            "ok": True,
            "requires_login": user is None,
            "materials": [material_row_to_dict(row) for row in rows],
        })

    def handle_download_material(self, material_id: int) -> None:
        user = self.require_user()
        if not user:
            return
        with db() as conn:
            row = conn.execute("select * from materials where id = ?", (material_id,)).fetchone()
            if not row:
                self.error_json(404, "资料文件不存在")
                return
            if row["status"] != "published" and user["role"] not in ADMIN_ROLES:
                self.error_json(404, "资料文件已下架")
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
                select m.*, a.title as article_title,
                    (select count(*) from download_logs d where d.material_id = m.id) as download_count
                from materials m
                left join articles a on a.id = m.article_id
                {clause}
                order by m.sort_order desc, datetime(m.updated_at) desc, m.id desc
                """,
                values,
            ).fetchall()
        self.write_json({"ok": True, "materials": [material_row_to_dict(row, include_internal=True) for row in rows]})

    def parse_multipart(self, max_bytes: int) -> tuple[dict[str, str], dict[str, tuple[str, bytes]]] | None:
        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in content_type or "boundary=" not in content_type:
            self.error_json(400, "请使用表单文件上传")
            return None
        boundary = content_type.split("boundary=", 1)[1].split(";", 1)[0].strip().strip('"').encode("utf-8")
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            self.error_json(400, "请求内容为空")
            return None
        if length > max_bytes + 512 * 1024:
            self.error_json(413, f"文件大小不能超过 {max_bytes // (1024 * 1024)}MB")
            return None
        raw = self.rfile.read(length)
        fields: dict[str, str] = {}
        files: dict[str, tuple[str, bytes]] = {}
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
                    files[field_name] = (filename, body)
            else:
                fields[field_name] = body.decode("utf-8", errors="replace")
        return fields, files

    def handle_admin_save_material(self, material_id: int | None = None) -> None:
        admin = self.require_admin()
        if not admin:
            return
        parsed_form = self.parse_multipart(MAX_MATERIAL_BYTES)
        if parsed_form is None:
            return
        fields, files = parsed_form

        title = (fields.get("title") or "").strip()
        project_name = (fields.get("project_name") or "").strip()
        category = (fields.get("category") or "响应文件").strip()
        summary = (fields.get("summary") or "").strip()
        status = (fields.get("status") or "published").strip()
        article_id_raw = (fields.get("article_id") or "").strip()
        sort_order_raw = (fields.get("sort_order") or "0").strip()

        if not title:
            self.error_json(400, "请填写资料名称")
            return
        if category not in MATERIAL_CATEGORIES:
            category = "其他材料"
        if status not in MATERIAL_STATUSES:
            status = "published"
        article_id: int | None = None
        if article_id_raw:
            try:
                article_id = int(article_id_raw)
            except ValueError:
                self.error_json(400, "关联公告 ID 无效")
                return
        try:
            sort_order = int(sort_order_raw or "0")
        except ValueError:
            sort_order = 0

        uploaded = files.get("file")
        stored_name = ""
        original_name = ""
        file_size = 0
        if uploaded:
            original_name, body = uploaded
            original_name = Path(original_name).name.strip() or "material.pdf"
            if len(body) > MAX_MATERIAL_BYTES:
                self.error_json(413, "文件大小不能超过 20MB")
                return
            suffix = Path(original_name).suffix.lower()
            if suffix not in MATERIAL_SUFFIXES:
                self.error_json(400, "仅支持 pdf、doc、docx、xls、xlsx、zip、rar 格式文件")
                return
            MATERIALS_DIR.mkdir(parents=True, exist_ok=True)
            stored_name = f"{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(6)}{suffix}"
            (MATERIALS_DIR / stored_name).write_bytes(body)
            file_size = len(body)
        elif not material_id:
            self.error_json(400, "请选择要上传的响应文件")
            return

        timestamp = now_iso()
        old_stored_name = ""
        with db() as conn:
            if material_id:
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
                    title = ?, project_name = ?, category = ?, article_id = ?, summary = ?,
                    original_name = ?, stored_name = ?, file_size = ?, status = ?, sort_order = ?, updated_at = ?
                    where id = ?
                    """,
                    (title, project_name, category, article_id, summary, original_name, stored_name, file_size, status, sort_order, timestamp, material_id),
                )
            else:
                cur = conn.execute(
                    """
                    insert into materials
                    (title, project_name, category, article_id, summary, original_name, stored_name, file_size, status, sort_order, uploaded_by, created_at, updated_at)
                    values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (title, project_name, category, article_id, summary, original_name, stored_name, file_size, status, sort_order, admin["username"], timestamp, timestamp),
                )
                material_id = cur.lastrowid
            row = conn.execute(
                """
                select m.*, a.title as article_title,
                    (select count(*) from download_logs d where d.material_id = m.id) as download_count
                from materials m
                left join articles a on a.id = m.article_id
                where m.id = ?
                """,
                (material_id,),
            ).fetchone()

        if old_stored_name and old_stored_name != stored_name:
            old_path = (MATERIALS_DIR / old_stored_name).resolve()
            if old_path.parent == MATERIALS_DIR.resolve():
                old_path.unlink(missing_ok=True)

        self.write_json({"ok": True, "material": material_row_to_dict(row, include_internal=True)})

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
            article_id = existing["article_id"]
            if "article_id" in payload:
                raw_aid = payload.get("article_id")
                article_id = int(raw_aid) if raw_aid not in ("", None) else None
            conn.execute(
                """
                update materials set title = ?, project_name = ?, category = ?, article_id = ?, summary = ?, status = ?, updated_at = ?
                where id = ?
                """,
                (title, project_name, category, article_id, summary, status, now_iso(), material_id),
            )
            row = conn.execute(
                """
                select m.*, a.title as article_title,
                    (select count(*) from download_logs d where d.material_id = m.id) as download_count
                from materials m left join articles a on a.id = m.article_id where m.id = ?
                """,
                (material_id,),
            ).fetchone()
        self.write_json({"ok": True, "material": material_row_to_dict(row, include_internal=True)})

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
            conn.execute("delete from materials where id = ?", (material_id,))
        if stored_name:
            path = (MATERIALS_DIR / stored_name).resolve()
            if path.parent == MATERIALS_DIR.resolve():
                path.unlink(missing_ok=True)
        self.write_json({"ok": True})

    def handle_admin_users(self, parsed) -> None:
        if not self.require_admin():
            return
        qs = parse_qs(parsed.query)
        status = (qs.get("status", [""])[0] or "").strip()
        where = ["role != 'super_admin'"]
        values: list[object] = []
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
                "select status, count(*) as cnt from users where role != 'super_admin' group by status"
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
        if not self.require_admin():
            return
        payload = self.read_json()
        display_name = (payload.get("display_name") or "").strip()
        company = (payload.get("company") or "").strip()
        phone = re.sub(r"\s+", "", (payload.get("phone") or "").strip())
        username = (payload.get("username") or phone).strip()
        password = payload.get("password") or ""
        user_type = (payload.get("user_type") or "internal").strip()
        role = (payload.get("role") or "member").strip()
        if role not in {"member", "editor"}:
            role = "member"
        if user_type not in USER_TYPES:
            user_type = "internal"
        if not display_name or not company or not username or not password:
            self.error_json(400, "请填写姓名、单位、账号/手机号和初始密码")
            return
        if phone and not re.fullmatch(r"[0-9+\-]{6,20}", phone):
            self.error_json(400, "手机号格式不正确")
            return
        if len(password) < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
            self.error_json(400, "初始密码至少 8 位，并同时包含字母和数字")
            return

        timestamp = now_iso()
        with db() as conn:
            existing = conn.execute(
                "select id from users where username = ? or (phone != '' and phone = ?) limit 1",
                (username, phone),
            ).fetchone()
            if existing:
                self.error_json(409, "该账号或手机号已存在")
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
        admin = self.require_admin()
        if not admin:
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
            if target["role"] == "super_admin" or target["id"] == admin["id"]:
                self.error_json(403, "不能在此修改超级管理员或当前登录账号")
                return

            new_status = (payload.get("status") or target["status"] or "active").strip()
            if new_status not in USER_STATUSES:
                self.error_json(400, "账号状态不正确")
                return
            review_note = (payload.get("review_note") if "review_note" in payload else (target["review_note"] or "")).strip()
            user_type = (payload.get("user_type") or target["user_type"] or "external").strip()
            if user_type not in USER_TYPES:
                user_type = target["user_type"] or "external"

            password_hash = target["password_hash"]
            reset_password = (payload.get("new_password") or "").strip()
            should_revoke_sessions = new_status != "active"
            if reset_password:
                if len(reset_password) < 8 or not re.search(r"[A-Za-z]", reset_password) or not re.search(r"\d", reset_password):
                    self.error_json(400, "重置密码至少 8 位，并同时包含字母和数字")
                    return
                password_hash = hash_password(reset_password)
                should_revoke_sessions = True

            conn.execute(
                """
                update users set status = ?, review_note = ?, user_type = ?, password_hash = ?, updated_at = ?
                where id = ?
                """,
                (new_status, review_note, user_type, password_hash, now_iso(), user_id),
            )
            if should_revoke_sessions:
                conn.execute("delete from sessions where user_id = ?", (user_id,))
            row = conn.execute("select * from users where id = ?", (user_id,)).fetchone()
        self.write_json({"ok": True, "user": user_row_to_dict(row)})

    def handle_admin_delete_user(self, user_id: int | None) -> None:
        admin = self.require_admin()
        if not admin:
            return
        if not user_id:
            self.error_json(400, "无效用户 ID")
            return
        with db() as conn:
            target = conn.execute("select * from users where id = ?", (user_id,)).fetchone()
            if not target:
                self.error_json(404, "用户不存在")
                return
            if target["role"] == "super_admin" or target["id"] == admin["id"]:
                self.error_json(403, "不能删除超级管理员或当前登录账号")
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
                    cover_image = ?, status = ?, sort_order = ?, tag = ?, updated_at = ?
                    where id = ?
                    """,
                    (*data["values"], timestamp, article_id),
                )
            else:
                cur = conn.execute(
                    """
                    insert into articles
                    (title, category, published_at, summary, body, external_url, cover_image, status, sort_order, tag, created_at, updated_at)
                    values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*data["values"], timestamp, timestamp),
                )
                article_id = cur.lastrowid
            row = conn.execute("select * from articles where id = ?", (article_id,)).fetchone()
        self.write_json({"ok": True, "article": article_row_to_dict(row)})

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
        try:
            sort_order = int(payload.get("sort_order") or 0)
        except ValueError:
            sort_order = 0
        return {"values": (title, category, published_at, summary, body, external_url, cover_image, status, sort_order, tag)}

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
    print("Default admin: admin / admin123 (set CMS_ADMIN_PASSWORD before first run to change it)")
    print("Production note: change the password, back up data/content.db and uploads/, and run behind HTTPS/reverse proxy.")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
