"""引用网页正文抓取、反爬/登录墙识别与 source_documents 存档服务。"""

from __future__ import annotations

import hashlib
import html
import re
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT
from app.db.models import ParseStatus, SourceDocument
from app.providers.ai.probe_client import extract_domain

_SCRIPT_STYLE_RE = re.compile(r"<(script|style|noscript|svg|iframe)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_SPACE_RE = re.compile(r"\s+")

_ANTI_BOT_MARKERS = (
    "请先登录",
    "扫码登录",
    "登录后查看",
    "账号登录",
    "人机验证",
    "安全验证",
    "滑动验证",
    "请输入验证码",
    "访问过于频繁",
    "您的访问异常",
    "just a moment",
    "enable javascript and cookies",
    "captcha",
    "access denied",
    "403 forbidden",
)

_SKIP_TEST_DOMAINS = ("example.com", "example.org", "example.net", "localhost", "127.0.0.1")

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


def extract_readable_text(raw_html: str) -> tuple[str, str]:
    """从 HTML 提取标题与可读纯文本。"""
    if not raw_html:
        return "", ""
    title_m = _TITLE_RE.search(raw_html)
    title = html.unescape(_SPACE_RE.sub(" ", title_m.group(1))).strip() if title_m else ""
    cleaned = _SCRIPT_STYLE_RE.sub(" ", raw_html)
    cleaned = _TAG_RE.sub(" ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = _SPACE_RE.sub(" ", cleaned).strip()
    return title[:200], cleaned[:30000]


def _detect_unfetched_reason(status_code: int, title: str, text: str) -> str | None:
    """识别反爬、登录墙或空壳页面，诚实返回 unfetched 原因。"""
    if status_code in (401, 403):
        return f"http_{status_code}_blocked"
    if status_code == 429:
        return "http_429_rate_limited"
    if status_code >= 400:
        return f"http_{status_code}"
    combined_low = f"{title} {text[:1200]}".lower()
    if len(text) < 40:
        return "empty_or_js_shell"
    for marker in _ANTI_BOT_MARKERS:
        if marker in combined_low and len(text) < 600:
            return f"anti_bot_or_login_wall:{marker}"
    return None


def _upsert_source_document(
    db: Session,
    workspace_id: str,
    *,
    url: str,
    title: str,
    text: str,
    fetch_status: str,
    reason: str | None,
) -> SourceDocument:
    """将抓取的引用网页正文存档至 source_documents（同工作区按 sha256 幂等去重）。"""
    payload_str = (
        f"URL: {url}\nTITLE: {title}\nSTATUS: {fetch_status}\nREASON: {reason or ''}\n\n{text}"
        if fetch_status == "fetched"
        else f"URL: {url}\nSTATUS: unfetched\nREASON: {reason or 'unknown'}\n"
    )
    raw_bytes = payload_str.encode("utf-8")
    digest = hashlib.sha256(raw_bytes).hexdigest()

    existing = db.scalar(
        select(SourceDocument).where(
            SourceDocument.workspace_id == workspace_id,
            SourceDocument.sha256 == digest,
        )
    )
    if existing is not None:
        return existing

    save_dir = REPO_ROOT / "data" / "uploads" / workspace_id / "citations"
    save_dir.mkdir(parents=True, exist_ok=True)
    domain = extract_domain(url) or "unknown"
    safe_dom = re.sub(r"[^a-zA-Z0-9._-]+", "_", domain)[:60]
    file_name = f"cite_{safe_dom}_{digest[:10]}.txt"
    file_path = save_dir / file_name
    file_path.write_bytes(raw_bytes)
    rel_storage = file_path.relative_to(REPO_ROOT).as_posix()

    doc = SourceDocument(
        workspace_id=workspace_id,
        filename=(title[:120] if title else file_name)[:255],
        storage_path=rel_storage,
        sha256=digest,
        parser_used="citation_web_fetch",
        parse_status=ParseStatus.PARSED if fetch_status == "fetched" else ParseStatus.FAILED,
        page_count=1 if fetch_status == "fetched" else 0,
        error_msg=None if fetch_status == "fetched" else f"unfetched:{reason or 'unknown'}",
    )
    db.add(doc)
    db.flush()
    return doc


def fetch_and_archive_citation(
    db: Session,
    workspace_id: str,
    raw_url: str,
    *,
    timeout_s: float = 5.5,
    enable_network: bool = True,
    cache: dict[str, dict[str, Any]] | None = None,
    fetcher: Any | None = None,
) -> dict[str, Any]:
    """抓取引用网页正文并存档至 source_documents；遇反爬/登录墙/超时诚实标 unfetched。"""
    clean_url = (raw_url or "").strip()
    if cache is not None and clean_url in cache:
        return cache[clean_url]

    if not clean_url or not clean_url.lower().startswith(("http://", "https://")):
        res = {
            "fetch_status": "unfetched",
            "reason": "invalid_url",
            "final_url": clean_url or None,
            "title": "",
            "text": "",
            "source_doc_id": None,
        }
        if cache is not None:
            cache[clean_url] = res
        return res

    dom = extract_domain(clean_url)
    if not enable_network or any(dom == sd or dom.endswith(f".{sd}") for sd in _SKIP_TEST_DOMAINS):
        reason = "network_disabled" if not enable_network else "non_public_test_domain"
        res = {
            "fetch_status": "unfetched",
            "reason": reason,
            "final_url": clean_url,
            "title": "",
            "text": "",
            "source_doc_id": None,
        }
        if cache is not None:
            cache[clean_url] = res
        return res

    final_url = clean_url
    status_code = 0
    raw_html = ""
    err_reason: str | None = None

    try:
        if fetcher is not None:
            resp = fetcher(clean_url, timeout_s)
            status_code = int(getattr(resp, "status_code", 200))
            raw_html = str(getattr(resp, "text", "") or "")
            final_url = str(getattr(resp, "url", clean_url) or clean_url)
        else:
            with httpx.Client(follow_redirects=True, timeout=timeout_s, headers=_BROWSER_HEADERS) as client:
                resp = client.get(clean_url)
                status_code = resp.status_code
                final_url = str(resp.url) if resp.url else clean_url
                content_type = (resp.headers.get("content-type") or "").lower()
                if "text" in content_type or "html" in content_type or "json" in content_type or not content_type:
                    raw_html = resp.text or ""
                else:
                    err_reason = f"non_text_content:{content_type[:40]}"
    except httpx.TimeoutException:
        err_reason = "timeout"
    except Exception as exc:  # noqa: BLE001
        err_reason = f"network_error:{type(exc).__name__}"

    title, text = extract_readable_text(raw_html) if not err_reason else ("", "")
    if not err_reason:
        err_reason = _detect_unfetched_reason(status_code, title, text)

    fetch_status = "fetched" if err_reason is None else "unfetched"
    doc = _upsert_source_document(
        db,
        workspace_id,
        url=final_url,
        title=title,
        text=text,
        fetch_status=fetch_status,
        reason=err_reason,
    )
    result = {
        "fetch_status": fetch_status,
        "reason": err_reason,
        "final_url": final_url,
        "title": title,
        "text": text,
        "source_doc_id": doc.id,
    }
    if cache is not None:
        cache[clean_url] = result
    return result
