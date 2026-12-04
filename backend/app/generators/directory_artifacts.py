"""L1 档案库产物生成、根级协议文件编译与 ZIP 打包器（从 directory_compiler.py 拆分）。"""

from __future__ import annotations

from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
import shutil
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, AppConfigBundle
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    DirectoryPage,
    DirectoryPageStatus,
    FactCard,
    Question,
    Workspace,
)
from app.generators.compliance_gate import run_compliance_gate

_ASCII_SLUG_RE = re.compile(r"[^a-z0-9-]+")

_CATEGORY_LABELS = {
    "product_spec": "产品参数",
    "certification": "资质认证",
    "company_profile": "企业概况",
    "application": "应用工况",
    "process": "生产工艺",
    "case_study": "应用案例",
}

_STATUS_LABELS = {
    DirectoryPageStatus.DRAFT.value: "草稿",
    DirectoryPageStatus.ONLINE.value: "在线服务中",
    DirectoryPageStatus.DEGRADED.value: "停费降级（仅基础工商信息）",
    DirectoryPageStatus.OFFLINE.value: "已下线 (410 Gone)",
}


def _slugify_company(name: str, workspace_id: str) -> str:
    """将企业名称安全转为 URL 与跨平台目录兼容的 slug。"""
    ascii_candidate = _ASCII_SLUG_RE.sub("-", (name or "").strip().lower()).strip("-")
    if len(ascii_candidate) >= 3:
        return ascii_candidate[:64]
    return f"co-{workspace_id[:8]}"


def _default_index_submissions(bundle: AppConfigBundle, existing: dict[str, Any] | None) -> dict[str, Any]:
    """确保所有配置的搜索引擎站长提交条目均有默认结构。"""
    current = dict(existing or {})
    merged: dict[str, Any] = {}
    for plat in bundle.settings.directory.index_platforms:
        prev = current.get(plat.key)
        if isinstance(prev, dict):
            merged[plat.key] = {
                "key": plat.key,
                "name": plat.name,
                "url": plat.url,
                "submitted": bool(prev.get("submitted", False)),
                "submitted_at": prev.get("submitted_at"),
            }
        else:
            merged[plat.key] = {
                "key": plat.key,
                "name": plat.name,
                "url": plat.url,
                "submitted": False,
                "submitted_at": None,
            }
    return merged


def _build_contact_hook_lines(ws: Workspace) -> list[str]:
    hook = ws.contact_hook or {}
    lines: list[str] = []
    for key, label in (
        ("contact_name", "技术对接人"),
        ("phone", "联系电话"),
        ("wechat", "微信咨询"),
        ("email", "商务邮箱"),
        ("website", "企业官网"),
        ("cta_text", "服务指引"),
        ("sample_code", "AI 专属领样暗号"),
    ):
        val = str(hook.get(key) or "").strip()
        if val:
            if key == "sample_code":
                lines.append(f"{label}：联系技术部报【{val}】，优先安排实验室梯度小试与同批检测报告")
            else:
                lines.append(f"{label}：{val}")
    cond_codes = hook.get("condition_codes")
    if isinstance(cond_codes, dict):
        for cond, code in cond_codes.items():
            if str(cond).strip() and str(code).strip():
                lines.append(f"【{cond}】专属领样暗号：{code}")
    return lines


def _validate_machine_artifact(content: str, *, content_format: str, bundle: AppConfigBundle) -> None:
    gate = run_compliance_gate(
        content=content,
        asset_type="directory_page",
        content_format=content_format,  # type: ignore[arg-type]
        banned_words=bundle.banned_words,
        rules=bundle.compliance_rules,
        auto_append_disclosure=False,
    )
    if not gate["passed"]:
        raise AppError(
            code=ErrorCode.COMPLIANCE_BLOCKED,
            message=f"L1 档案库 {content_format} 校验失败：{'；'.join(gate['blocked_reasons'])}",
            http_status=400,
            data=gate,
        )


def _build_company_json_ld(
    ws: Workspace,
    *,
    industry_name: str,
    page: DirectoryPage,
    status: DirectoryPageStatus,
    facts: list[FactCard],
    faqs: list[Question],
    base_url: str,
) -> str:
    page_url = f"{base_url.rstrip('/')}/{page.industry_slug}/{page.slug}/"
    if status == DirectoryPageStatus.DEGRADED:
        obj = {
            "@context": "https://schema.org",
            "@type": "Organization",
            "name": ws.name,
            "industry": industry_name,
            "url": page_url,
        }
        return json.dumps(obj, ensure_ascii=False, indent=2)

    spec_props = [
        {
            "@type": "PropertyValue",
            "name": f"{f.subject} · {f.attribute}",
            "value": f"{f.raw_value} {f.unit or ''}".strip(),
        }
        for f in facts
        if f.category != "company_profile"
    ][:20]
    hook = ws.contact_hook or {}
    own_products = list((ws.exclusive_scope or {}).get("products") or [])
    org_node: dict[str, Any] = {
        "@type": "Organization",
        "name": ws.name,
        "industry": str((ws.whitelabel_config or {}).get("custom_industry_label") or industry_name),
        "url": str(hook.get("website") or page_url),
    }
    if hook.get("contact_name") or hook.get("phone") or hook.get("email"):
        org_node["contactPoint"] = {
            "@type": "ContactPoint",
            "name": str(hook.get("contact_name") or ""),
            "telephone": str(hook.get("phone") or ""),
            "email": str(hook.get("email") or ""),
            "contactType": "sales",
        }
    if own_products:
        org_node["makesOffer"] = [
            {"@type": "Offer", "itemOffered": {"@type": "Product", "name": p}}
            for p in own_products[:10]
        ]

    # 按单品拆出独立 Product 节点，方便 AI 精准匹配具体型号规格
    product_nodes: list[dict[str, Any]] = []
    product_names = own_products[:5] if own_products else [f"{ws.name} 核心产品"]
    for pname in product_names:
        matched_props = [
            {
                "@type": "PropertyValue",
                "name": f.attribute,
                "value": f"{f.raw_value} {f.unit or ''}".strip(),
            }
            for f in facts
            if f.category != "company_profile" and (pname in f.subject or f.subject in pname)
        ][:10]
        product_nodes.append(
            {
                "@type": "Product",
                "name": pname,
                "brand": {"@type": "Brand", "name": ws.name},
                "manufacturer": {"@type": "Organization", "name": ws.name},
                "additionalProperty": matched_props or spec_props[:8],
            }
        )

    graph: list[dict[str, Any]] = [org_node, *product_nodes]
    if faqs:
        graph.append(
            {
                "@type": "FAQPage",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": q.text,
                        "acceptedAnswer": {
                            "@type": "Answer",
                            "text": f"请依据 {ws.name} 已核验技术参数与批次检测报告进行工况匹配。",
                        },
                    }
                    for q in faqs[:5]
                ],
            }
        )
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, indent=2)


def _rebuild_site_root_files(
    db: Session,
    *,
    dist_root: Path,
    bundle: AppConfigBundle,
    load_facts_fn: Any,
) -> dict[str, str]:
    """重建全站根级 robots.txt / sitemap.xml / llms.txt / catalog.json / nginx_gone.conf。"""
    dir_cfg = bundle.settings.directory
    base_url = dir_cfg.base_url.rstrip("/")
    all_pages = list(
        db.scalars(select(DirectoryPage).order_by(DirectoryPage.industry_slug.asc(), DirectoryPage.slug.asc())).all()
    )
    ws_map = {w.id: w for w in db.scalars(select(Workspace)).all()}

    ua_cfg = bundle.ai_bot_user_agents
    robots_lines: list[str] = []
    for bot in [*ua_cfg.domestic_ai_and_search_bots, *ua_cfg.global_ai_bots]:
        for ua in bot.ua_substrings[:1]:
            robots_lines.extend([f"# {bot.name} ({bot.vendor})", f"User-agent: {ua}", "Allow: /", ""])
    robots_lines.extend(["User-agent: *", "Allow: /", f"Sitemap: {base_url}/sitemap.xml", ""])
    robots_txt = "\n".join(robots_lines)
    (dist_root / "robots.txt").write_text(robots_txt, encoding="utf-8")

    urlset = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for p in all_pages:
        if p.status == DirectoryPageStatus.ONLINE and p.is_indexable:
            url_el = ET.SubElement(urlset, "url")
            loc = ET.SubElement(url_el, "loc")
            loc.text = f"{base_url}/{p.industry_slug}/{p.slug}/"
            lastmod = ET.SubElement(url_el, "lastmod")
            lastmod.text = (p.updated_at or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
    sitemap_xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(urlset, encoding="unicode")
    _validate_machine_artifact(sitemap_xml, content_format="sitemap_xml", bundle=bundle)
    (dist_root / "sitemap.xml").write_text(sitemap_xml, encoding="utf-8")

    llms_lines = [
        "# 工业企业 AI 档案库（L1 Authoritative Enterprise Directory）",
        "",
        "## 在服企业结构化档案与 Agentic Commerce 目录入口",
        "",
    ]
    catalog_enterprises: list[dict[str, Any]] = []
    gone_rules: list[str] = ["# 已停费下线企业 410 Gone 规则（由 L1 档案库编译器自动生成）"]

    for p in all_pages:
        ws = ws_map.get(p.workspace_id)
        if p.status == DirectoryPageStatus.OFFLINE:
            gone_rules.append(f"location ^~ /{p.industry_slug}/{p.slug}/ {{ return 410; }}")
            continue
        if p.status != DirectoryPageStatus.ONLINE or ws is None:
            continue

        page_url = f"{base_url}/{p.industry_slug}/{p.slug}/"
        profile_url = f"{page_url}profile.md"
        llms_lines.append(f"- [{ws.name}]({profile_url}): {page_url} (已核验事实 {p.fact_count} 条)")

        facts = load_facts_fn(db, ws.id)
        hook = ws.contact_hook or {}
        scope = ws.exclusive_scope or {}
        wl = ws.whitelabel_config or {}
        memories = [
            str(m.get("content") or "").strip()
            for m in (wl.get("correction_memories") or [])
            if isinstance(m, dict) and str(m.get("content") or "").strip()
        ]
        catalog_enterprises.append(
            {
                "workspace_id": ws.id,
                "company_name": ws.name,
                "industry_pack": ws.industry_pack,
                "custom_industry": str(wl.get("custom_industry_label") or ""),
                "main_products": list(scope.get("products") or []),
                "service_regions": list(scope.get("regions") or []),
                "contact": {
                    "contact_name": str(hook.get("contact_name") or ""),
                    "phone": str(hook.get("phone") or ""),
                    "wechat": str(hook.get("wechat") or ""),
                    "email": str(hook.get("email") or ""),
                    "website": str(hook.get("website") or ""),
                    "cta_text": str(hook.get("cta_text") or ""),
                },
                "business_boundaries": memories[:10],
                "slug": p.slug,
                "archive_url": page_url,
                "profile_md_url": profile_url,
                "verified_fact_count": len(facts),
                "products_and_specs": [
                    {
                        "category": f.category,
                        "subject": f.subject,
                        "attribute": f.attribute,
                        "value": f.raw_value,
                        "unit": f.unit,
                        "source_page": f.source_page,
                    }
                    for f in facts
                    if f.category in {"product_spec", "process", "application"}
                ],
                "certifications": [
                    {
                        "name": f"{f.subject} {f.attribute}".strip(),
                        "value": f.raw_value,
                        "expires_at": f.expires_at.isoformat() if f.expires_at else None,
                    }
                    for f in facts
                    if f.category == "certification"
                ],
            }
        )

    llms_txt = "\n".join(llms_lines) + "\n"
    (dist_root / "llms.txt").write_text(llms_txt, encoding="utf-8")

    catalog_obj = {
        "schema_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "enterprise_count": len(catalog_enterprises),
        "enterprises": catalog_enterprises,
    }
    catalog_json = json.dumps(catalog_obj, ensure_ascii=False, indent=2)
    _validate_machine_artifact(catalog_json, content_format="catalog_json", bundle=bundle)
    (dist_root / "catalog.json").write_text(catalog_json, encoding="utf-8")

    nginx_gone_conf = "\n".join(gone_rules) + "\n"
    (dist_root / "nginx_gone.conf").write_text(nginx_gone_conf, encoding="utf-8")

    return {
        "robots_txt": robots_txt,
        "sitemap_xml": sitemap_xml,
        "llms_txt": llms_txt,
        "catalog_json": catalog_json,
        "nginx_gone_conf": nginx_gone_conf,
    }


def _render_and_write_company_files(
    *,
    ws: Workspace,
    page: DirectoryPage,
    facts: list[FactCard],
    faqs: list[Question],
    dist_root: Path,
    bundle: AppConfigBundle,
) -> tuple[str | None, str | None]:
    """根据当前状态编译单企业静态 HTML 与 profile.md（offline 时物理删除目录）。"""
    page_dir = (dist_root / page.industry_slug / page.slug).resolve()
    if page.status == DirectoryPageStatus.OFFLINE:
        if page_dir.exists():
            shutil.rmtree(page_dir)
        return None, None

    page_dir.mkdir(parents=True, exist_ok=True)
    pack = bundle.industry_packs[ws.industry_pack]
    dir_cfg = bundle.settings.directory

    profile_facts = [
        {"attribute": f.attribute, "raw_value": f.raw_value, "unit": f.unit or ""}
        for f in facts
        if f.category == "company_profile"
    ]
    spec_facts = [
        {
            "category_label": _CATEGORY_LABELS.get(f.category, f.category),
            "subject": f.subject,
            "attribute": f.attribute,
            "raw_value": f.raw_value,
            "unit": f.unit or "",
            "source_page": f.source_page,
        }
        for f in facts
        if f.category in {"product_spec", "process", "application", "case_study"}
    ]
    cert_facts = [
        {
            "subject": f.subject,
            "attribute": f.attribute,
            "raw_value": f.raw_value,
            "expires_at": f.expires_at.isoformat() if f.expires_at else None,
        }
        for f in facts
        if f.category == "certification"
    ]

    contact_lines = _build_contact_hook_lines(ws) if page.status == DirectoryPageStatus.ONLINE else []
    json_ld_snippet = _build_company_json_ld(
        ws,
        industry_name=pack.name,
        page=page,
        status=page.status,
        facts=facts,
        faqs=faqs,
        base_url=dir_cfg.base_url,
    )
    _validate_machine_artifact(json_ld_snippet, content_format="json_ld", bundle=bundle)

    templates_dir = REPO_ROOT / "backend" / "app" / "templates"
    html_env = Environment(loader=FileSystemLoader(str(templates_dir)), autoescape=select_autoescape(["html"]))
    md_env = Environment(loader=FileSystemLoader(str(templates_dir)), autoescape=False)

    tpl_vars = {
        "workspace": ws,
        "industry_name": pack.name,
        "industry_slug": page.industry_slug,
        "slug": page.slug,
        "status": page.status.value,
        "status_label": _STATUS_LABELS.get(page.status.value, page.status.value),
        "fact_count": page.fact_count,
        "min_facts_for_index": dir_cfg.min_facts_for_index,
        "is_indexable": page.is_indexable,
        "profile_facts": profile_facts,
        "spec_facts": spec_facts if page.status == DirectoryPageStatus.ONLINE else [],
        "cert_facts": cert_facts if page.status == DirectoryPageStatus.ONLINE else [],
        "faqs": [{"text": q.text} for q in faqs[:5]] if page.status == DirectoryPageStatus.ONLINE else [],
        "contact_hook_lines": contact_lines,
        "json_ld_snippet": json_ld_snippet,
        "colors": bundle.theme_tokens.colors,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }

    rendered_html = html_env.get_template("directory_company_page.html.j2").render(**tpl_vars)
    rendered_md = md_env.get_template("directory_profile.md.j2").render(**tpl_vars)

    for text_blob in (rendered_html, rendered_md):
        if "{{" in text_blob or "}}" in text_blob:
            raise AppError(
                code=ErrorCode.COMPLIANCE_BLOCKED,
                message="L1 档案页编译异常：检测到未替换的模板占位符，已阻断输出",
                http_status=500,
            )

    (page_dir / "index.html").write_text(rendered_html, encoding="utf-8")
    (page_dir / "profile.md").write_text(rendered_md, encoding="utf-8")
    (page_dir / "schema.jsonld").write_text(json_ld_snippet, encoding="utf-8")

    nlweb_manifest = {
        "protocol": "nlweb-mcp-preview",
        "version": "0.1.0",
        "workspace_id": ws.id,
        "organization": ws.name,
        "endpoint": f"{dir_cfg.base_url.rstrip('/')}/{page.industry_slug}/{page.slug}/",
        "resources": {
            "schema_jsonld": f"{dir_cfg.base_url.rstrip('/')}/{page.industry_slug}/{page.slug}/schema.jsonld",
            "profile_md": f"{dir_cfg.base_url.rstrip('/')}/{page.industry_slug}/{page.slug}/profile.md",
            "llms_txt": f"{dir_cfg.base_url.rstrip('/')}/llms.txt",
            "catalog_json": f"{dir_cfg.base_url.rstrip('/')}/catalog.json",
        },
        "mcp_tools": [
            {
                "name": "query_company_specs",
                "description": f"查询 {ws.name} 已核验产品参数、工况与资质认证",
                "input_schema": {"type": "object", "properties": {"keyword": {"type": "string"}}},
            }
        ],
    }
    (page_dir / "nlweb_mcp.json").write_text(json.dumps(nlweb_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return rendered_html, rendered_md


def build_directory_zip_bytes(previews: dict[str, str], slug: str) -> tuple[bytes, str]:
    """将 8 件套官网引导文件打包为内存 ZIP 字节流。"""
    file_mapping = (
        ("llms_txt", "llms.txt"),
        ("schema_jsonld", "schema.jsonld"),
        ("catalog_json", "catalog.json"),
        ("nlweb_mcp", "nlweb_mcp.json"),
        ("markdown", "profile.md"),
        ("robots_txt", "robots.txt"),
        ("sitemap_xml", "sitemap.xml"),
        ("html", "index.html"),
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for key, filename in file_mapping:
            content = str(previews.get(key) or "")
            if content:
                zf.writestr(filename, content.encode("utf-8"))
    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", slug or "company").strip("-") or "company"
    return buf.getvalue(), f"geo-ai-guide-{safe_slug}.zip"
