"""L1 工业企业 AI 档案库静态编译、Agentic Commerce catalog.json 与停费降级编译器（T-16）。

严格遵循 docs/SPEC.md 3.6 / 4.3 / 5.5 / 10.1 节与 docs/PITFALLS.md #5：
1. 仅使用 verified / client_signed 已核验事实卡；fact_count < min_facts_for_index 时强制 noindex；
2. 停费降级（degraded）：仅保留企业名与基础概况，自动剥离全部产品参数、案例与 contact_hook，且移出 catalog.json；
3. 停费下线（offline）：物理删除企业目录，并在 nginx_gone.conf 写入 return 410; 规则；
4. 所有机器结构化文件（catalog.json / sitemap.xml / JSON-LD）必须通过 T-14 合规闸门语法与无自然语言污染校验。
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
import shutil
from typing import Any
import xml.etree.ElementTree as ET

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, AppConfigBundle, get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    DirectoryPage,
    DirectoryPageStatus,
    FactCard,
    FactCardStatus,
    Question,
    Workspace,
)
from app.generators.compliance_gate import run_compliance_gate
from app.services import workspace_service

_VERIFIED_STATUSES = (FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED)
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
    # 支持分工况领样暗号字典（如 {"啤酒过滤": "AI选型/啤酒预涂方案"}）
    cond_codes = hook.get("condition_codes")
    if isinstance(cond_codes, dict):
        for cond, code in cond_codes.items():
            if str(cond).strip() and str(code).strip():
                lines.append(f"【{cond}】专属领样暗号：{code}")
    return lines


def _load_verified_facts(db: Session, workspace_id: str) -> list[FactCard]:
    """加载已核验/签收且未过期的事实卡；编译前强制将已过期的资质翻转为 expired 状态。"""
    today = date.today()
    rows = list(
        db.scalars(
            select(FactCard)
            .where(
                FactCard.workspace_id == workspace_id,
                FactCard.status.in_(_VERIFIED_STATUSES),
            )
            .order_by(FactCard.created_at.asc())
        ).all()
    )
    active_facts: list[FactCard] = []
    expired_changed = False
    for fc in rows:
        if fc.expires_at is not None and fc.expires_at < today:
            fc.status = FactCardStatus.EXPIRED
            expired_changed = True
            continue
        active_facts.append(fc)
    if expired_changed:
        db.flush()
    return active_facts


def _resolve_dist_root(bundle: AppConfigBundle, output_dir_override: str | Path | None = None) -> Path:
    if output_dir_override is not None:
        root = Path(output_dir_override).resolve()
    else:
        root = resolve_project_path(bundle.settings.directory.output_dir, base_root=REPO_ROOT)
    root.mkdir(parents=True, exist_ok=True)
    return root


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

    graph: list[dict[str, Any]] = [
        org_node,
        {
            "@type": "Product",
            "name": own_products[0] if own_products else f"{ws.name} 核心产品",
            "brand": {"@type": "Brand", "name": ws.name},
            "additionalProperty": spec_props,
        },
    ]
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
) -> dict[str, str]:
    """重建全站根级 robots.txt / sitemap.xml / llms.txt / catalog.json / nginx_gone.conf。"""
    dir_cfg = bundle.settings.directory
    base_url = dir_cfg.base_url.rstrip("/")
    all_pages = list(
        db.scalars(select(DirectoryPage).order_by(DirectoryPage.industry_slug.asc(), DirectoryPage.slug.asc())).all()
    )
    ws_map = {
        w.id: w
        for w in db.scalars(select(Workspace)).all()
    }

    # 1. robots.txt（放行 ai_bot_user_agents.yaml 全部 AI 爬虫）
    ua_cfg = bundle.ai_bot_user_agents
    robots_lines: list[str] = []
    for bot in [*ua_cfg.domestic_ai_and_search_bots, *ua_cfg.global_ai_bots]:
        for ua in bot.ua_substrings[:1]:
            robots_lines.append(f"# {bot.name} ({bot.vendor})")
            robots_lines.append(f"User-agent: {ua}")
            robots_lines.append("Allow: /")
            robots_lines.append("")
    robots_lines.extend(["User-agent: *", "Allow: /", f"Sitemap: {base_url}/sitemap.xml", ""])
    robots_txt = "\n".join(robots_lines)
    (dist_root / "robots.txt").write_text(robots_txt, encoding="utf-8")

    # 2. sitemap.xml（仅收录 ONLINE 且 is_indexable=True 的页面）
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

    # 3. llms.txt & catalog.json（仅收录 ONLINE 企业，degraded 与 offline 自动剔除）
    llms_lines = [
        "# 工业企业 AI 档案库（L1 Authoritative Enterprise Directory）",
        "",
        "## 在服企业结构化档案与 Agentic Commerce 目录入口",
        "",
    ]
    catalog_enterprises: list[dict[str, Any]] = []
    gone_rules: list[str] = [
        "# 已停费下线企业 410 Gone 规则（由 L1 档案库编译器自动生成）",
    ]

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

        facts = _load_verified_facts(db, ws.id)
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
        {
            "attribute": f.attribute,
            "raw_value": f.raw_value,
            "unit": f.unit or "",
        }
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

    # degraded 状态强剥离 contact_hook、参数表与证书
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
    html_env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html"]),
    )
    md_env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=False,
    )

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

    # 预留 NLWeb / MCP 机器协议升级口（v4.1）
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
                "input_schema": {
                    "type": "object",
                    "properties": {"keyword": {"type": "string"}},
                },
            }
        ],
    }
    (page_dir / "nlweb_mcp.json").write_text(
        json.dumps(nlweb_manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return rendered_html, rendered_md


def compile_workspace_directory(
    db: Session,
    workspace_id: str,
    *,
    slug: str | None = None,
    target_status: str | None = None,
    output_dir_override: str | Path | None = None,
) -> dict[str, Any]:
    """静态编译当前工作区 L1 档案页，并同步重建全站目录、catalog.json 与 410 规则。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    dir_cfg = bundle.settings.directory

    page = db.scalar(select(DirectoryPage).where(DirectoryPage.workspace_id == ws.id))
    resolved_slug = _slugify_company(slug, ws.id) if slug else (page.slug if page else _slugify_company(ws.name, ws.id))

    # 校验同行业 slug 不冲突
    conflict = db.scalar(
        select(DirectoryPage).where(
            DirectoryPage.industry_slug == ws.industry_pack,
            DirectoryPage.slug == resolved_slug,
            DirectoryPage.workspace_id != ws.id,
        )
    )
    if conflict is not None:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"目录标识 '{ws.industry_pack}/{resolved_slug}' 已被其他工作区占用，请更换 slug",
            http_status=400,
        )

    facts = _load_verified_facts(db, ws.id)
    fact_count = len(facts)
    faqs = list(
        db.scalars(
            select(Question)
            .where(Question.workspace_id == ws.id)
            .order_by(Question.created_at.desc())
            .limit(8)
        ).all()
    )

    if target_status is not None:
        next_status = DirectoryPageStatus(target_status)
    elif page is not None and page.status != DirectoryPageStatus.DRAFT:
        next_status = page.status
    else:
        next_status = DirectoryPageStatus.ONLINE

    is_indexable = (next_status == DirectoryPageStatus.ONLINE) and (fact_count >= dir_cfg.min_facts_for_index)

    if page is None:
        page = DirectoryPage(
            workspace_id=ws.id,
            slug=resolved_slug,
            industry_slug=ws.industry_pack,
            status=next_status,
            fact_count=fact_count,
            is_indexable=is_indexable,
            index_submissions=_default_index_submissions(bundle, None),
            bot_hits_30d={},
        )
        db.add(page)
    else:
        page.slug = resolved_slug
        page.industry_slug = ws.industry_pack
        page.status = next_status
        page.fact_count = fact_count
        page.is_indexable = is_indexable
        page.index_submissions = _default_index_submissions(bundle, page.index_submissions)

    db.flush()

    dist_root = _resolve_dist_root(bundle, output_dir_override=output_dir_override)
    rendered_html, rendered_md = _render_and_write_company_files(
        ws=ws,
        page=page,
        facts=facts,
        faqs=faqs,
        dist_root=dist_root,
        bundle=bundle,
    )
    root_artifacts = _rebuild_site_root_files(db, dist_root=dist_root, bundle=bundle)

    db.commit()
    db.refresh(page)

    return _build_status_payload(
        page=page,
        bundle=bundle,
        dist_root=dist_root,
        html_content=rendered_html,
        markdown_content=rendered_md,
        root_artifacts=root_artifacts,
    )


def _build_status_payload(
    *,
    page: DirectoryPage | None,
    bundle: AppConfigBundle,
    dist_root: Path,
    html_content: str | None = None,
    markdown_content: str | None = None,
    root_artifacts: dict[str, str] | None = None,
) -> dict[str, Any]:
    dir_cfg = bundle.settings.directory
    base_url = dir_cfg.base_url.rstrip("/")
    if page is None:
        return {
            "initialized": False,
            "min_facts_for_index": dir_cfg.min_facts_for_index,
            "dist_root": str(dist_root),
            "index_submissions": _default_index_submissions(bundle, None),
        }

    page_dir = dist_root / page.industry_slug / page.slug
    html_file = page_dir / "index.html"
    md_file = page_dir / "profile.md"
    schema_file = page_dir / "schema.jsonld"
    nlweb_file = page_dir / "nlweb_mcp.json"

    if html_content is None and html_file.exists():
        html_content = html_file.read_text(encoding="utf-8")
    if markdown_content is None and md_file.exists():
        markdown_content = md_file.read_text(encoding="utf-8")
    schema_content = schema_file.read_text(encoding="utf-8") if schema_file.exists() else ""
    nlweb_content = nlweb_file.read_text(encoding="utf-8") if nlweb_file.exists() else ""

    if root_artifacts is None:
        root_artifacts = {}
        for fname, key in (
            ("robots.txt", "robots_txt"),
            ("sitemap.xml", "sitemap_xml"),
            ("llms.txt", "llms_txt"),
            ("catalog.json", "catalog_json"),
            ("nginx_gone.conf", "nginx_gone_conf"),
        ):
            fpath = dist_root / fname
            root_artifacts[key] = fpath.read_text(encoding="utf-8") if fpath.exists() else ""

    def _check_json(raw: str) -> dict[str, Any]:
        if not raw.strip():
            return {"valid": False, "message": "尚未编译生成"}
        try:
            json.loads(raw)
            return {"valid": True, "message": "JSON 语法校验通过"}
        except json.JSONDecodeError as exc:
            return {"valid": False, "message": f"JSON 语法错误：{exc}"}

    validation = {
        "schema_jsonld": _check_json(schema_content),
        "catalog_json": _check_json(root_artifacts.get("catalog_json", "")),
        "nlweb_mcp": _check_json(nlweb_content),
        "llms_txt": {
            "valid": bool(root_artifacts.get("llms_txt", "").strip()),
            "message": "llms.txt 格式正常" if root_artifacts.get("llms_txt", "").strip() else "尚未编译",
        },
        "profile_md": {
            "valid": bool((markdown_content or "").strip()),
            "message": "profile.md 文本完整" if (markdown_content or "").strip() else "尚未编译",
        },
    }

    return {
        "initialized": True,
        "id": page.id,
        "workspace_id": page.workspace_id,
        "industry_slug": page.industry_slug,
        "slug": page.slug,
        "public_url": f"{base_url}/{page.industry_slug}/{page.slug}/",
        "status": page.status.value,
        "status_label": _STATUS_LABELS.get(page.status.value, page.status.value),
        "fact_count": page.fact_count,
        "min_facts_for_index": dir_cfg.min_facts_for_index,
        "is_indexable": page.is_indexable,
        "dist_root": str(dist_root),
        "page_dir": str(page_dir),
        "page_files_exist": html_file.exists() and md_file.exists(),
        "index_submissions": _default_index_submissions(bundle, page.index_submissions),
        "bot_hits_30d": dict(page.bot_hits_30d or {}),
        "validation": validation,
        "previews": {
            "html": html_content or "",
            "markdown": markdown_content or "",
            "schema_jsonld": schema_content,
            "nlweb_mcp": nlweb_content,
            "catalog_json": root_artifacts.get("catalog_json", ""),
            "robots_txt": root_artifacts.get("robots_txt", ""),
            "sitemap_xml": root_artifacts.get("sitemap_xml", ""),
            "llms_txt": root_artifacts.get("llms_txt", ""),
            "nginx_gone_conf": root_artifacts.get("nginx_gone_conf", ""),
        },
        "updated_at": page.updated_at.isoformat() if page.updated_at else None,
    }


def get_workspace_directory_status(
    db: Session,
    workspace_id: str,
    *,
    output_dir_override: str | Path | None = None,
) -> dict[str, Any]:
    """查询工作区 L1 档案库状态、最新事实卡数与静态产物预览。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    dist_root = _resolve_dist_root(bundle, output_dir_override=output_dir_override)
    page = db.scalar(select(DirectoryPage).where(DirectoryPage.workspace_id == ws.id))
    verified_fact_count = len(_load_verified_facts(db, ws.id))
    payload = _build_status_payload(page=page, bundle=bundle, dist_root=dist_root)
    payload["workspace_id"] = ws.id
    payload["current_verified_facts"] = verified_fact_count
    return payload


def update_index_submission(
    db: Session,
    workspace_id: str,
    *,
    platform_key: str,
    submitted: bool,
) -> dict[str, Any]:
    """更新指定站长平台的索引提交状态。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    page = db.scalar(select(DirectoryPage).where(DirectoryPage.workspace_id == ws.id))
    if page is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message="请先编译生成 L1 档案页后再登记索引提交状态",
            http_status=404,
        )

    valid_keys = {p.key for p in bundle.settings.directory.index_platforms}
    if platform_key not in valid_keys:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"未知索引提交平台 '{platform_key}'",
            http_status=400,
        )

    subs = _default_index_submissions(bundle, page.index_submissions)
    subs[platform_key]["submitted"] = submitted
    subs[platform_key]["submitted_at"] = (
        datetime.now(timezone.utc).isoformat() if submitted else None
    )
    page.index_submissions = subs
    db.commit()
    db.refresh(page)
    return get_workspace_directory_status(db, ws.id)


def push_directory_index_urls(
    db: Session,
    workspace_id: str,
    *,
    platform_key: str = "bing_indexnow",
    api_token: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    """L1 破冷启动主动推送：向必应 IndexNow 或百度站长 API 主动推送档案页 URL 并回写提交状态。"""
    import httpx
    from urllib.parse import urlparse

    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    page = db.scalar(select(DirectoryPage).where(DirectoryPage.workspace_id == ws.id))
    if page is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message="请先编译生成 L1 档案页后再执行站长主动推送",
            http_status=404,
        )

    base_url = bundle.settings.directory.base_url.rstrip("/")
    page_url = f"{base_url}/{page.industry_slug}/{page.slug}/"
    host = urlparse(base_url).netloc

    if dry_run:
        status_payload = update_index_submission(db, ws.id, platform_key=platform_key, submitted=True)
        return {
            "platform_key": platform_key,
            "pushed_url": page_url,
            "dry_run": True,
            "http_status": 200,
            "message": f"离线演练推送成功，已标记 {platform_key} 为已提交",
            "directory_status": status_payload,
        }

    if not api_token.strip():
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"执行 {platform_key} 真实主动推送前请填写对应的站长 API Key / Token",
            http_status=400,
        )

    try:
        if platform_key == "bing_indexnow":
            resp = httpx.post(
                "https://api.indexnow.org/indexnow",
                json={"host": host, "key": api_token.strip(), "urlList": [page_url]},
                timeout=10.0,
            )
        elif platform_key == "baidu":
            resp = httpx.post(
                f"http://data.zz.baidu.com/urls?site={base_url}&token={api_token.strip()}",
                content=page_url.encode("utf-8"),
                headers={"Content-Type": "text/plain"},
                timeout=10.0,
            )
        else:
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message=f"平台 '{platform_key}' 暂不支持 API 自动推送，请在站长后台手工提交后勾选登记",
                http_status=400,
            )
        ok = 200 <= resp.status_code < 300
        status_payload = (
            update_index_submission(db, ws.id, platform_key=platform_key, submitted=True)
            if ok
            else get_workspace_directory_status(db, ws.id)
        )
        return {
            "platform_key": platform_key,
            "pushed_url": page_url,
            "dry_run": False,
            "http_status": resp.status_code,
            "message": "主动推送成功" if ok else f"站长接口返回 HTTP {resp.status_code}：{resp.text[:160]}",
            "directory_status": status_payload,
        }
    except AppError:
        raise
    except Exception as exc:
        return {
            "platform_key": platform_key,
            "pushed_url": page_url,
            "dry_run": False,
            "http_status": 0,
            "message": f"推送网络异常：{exc}",
            "directory_status": get_workspace_directory_status(db, ws.id),
        }


def ingest_nginx_bot_hits(
    db: Session,
    workspace_id: str,
    log_lines: list[str],
) -> dict[str, Any]:
    """解析 Nginx 访问日志，按 ai_bot_user_agents.yaml 统计 AI 爬虫来访并写入 bot_hits_30d。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    page = db.scalar(select(DirectoryPage).where(DirectoryPage.workspace_id == ws.id))
    if page is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message="请先编译生成 L1 档案页后再导入爬虫日志",
            http_status=404,
        )

    ua_cfg = bundle.ai_bot_user_agents
    all_bots = [*ua_cfg.domestic_ai_and_search_bots, *ua_cfg.global_ai_bots]
    path_marker = f"/{page.industry_slug}/{page.slug}/"

    raw_existing = dict(page.bot_hits_30d or {})
    daily_hits: dict[str, dict[str, int]] = {}
    if isinstance(raw_existing.get("_daily"), dict):
        for d_key, bot_map in raw_existing["_daily"].items():
            if isinstance(bot_map, dict):
                daily_hits[str(d_key)] = {str(k): int(v) for k, v in bot_map.items()}

    hits: dict[str, Any] = {
        k: int(v) for k, v in raw_existing.items() if k != "_daily" and isinstance(v, (int, float))
    }

    nginx_date_re = re.compile(r"\[(\d{2})/([A-Za-z]{3})/(\d{4}):")
    iso_date_re = re.compile(r"(\d{4}-\d{2}-\d{2})")
    month_map = {
        "Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04",
        "May": "05", "Jun": "06", "Jul": "07", "Aug": "08",
        "Sep": "09", "Oct": "10", "Nov": "11", "Dec": "12",
    }
    today_str = date.today().isoformat()

    matched_lines = 0
    for line in log_lines:
        if path_marker not in line:
            continue
        low = line.lower()
        log_day = today_str
        m_ngx = nginx_date_re.search(line)
        if m_ngx and m_ngx.group(2) in month_map:
            log_day = f"{m_ngx.group(3)}-{month_map[m_ngx.group(2)]}-{m_ngx.group(1)}"
        else:
            m_iso = iso_date_re.search(line)
            if m_iso:
                log_day = m_iso.group(1)

        for bot in all_bots:
            if any(ua.lower() in low for ua in bot.ua_substrings):
                bot_label = f"{bot.name} ({bot.vendor})"
                hits[bot_label] = int(hits.get(bot_label, 0)) + 1
                day_bucket = daily_hits.setdefault(log_day, {})
                day_bucket[bot.name] = int(day_bucket.get(bot.name, 0)) + 1
                matched_lines += 1
                break

    total_hits = sum(int(v) for v in hits.values())
    persisted = {**hits, "_daily": daily_hits}
    page.bot_hits_30d = persisted
    db.commit()
    db.refresh(page)
    return {
        "workspace_id": ws.id,
        "path_marker": path_marker,
        "matched_lines": matched_lines,
        "total_bot_hits": total_hits,
        "bot_hits_30d": hits,
        "daily_bot_hits": daily_hits,
    }
