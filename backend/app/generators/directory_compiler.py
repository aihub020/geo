"""L1 工业企业 AI 档案库静态编译、Agentic Commerce catalog.json 与停费降级编译器（T-16）。

严格遵循 docs/SPEC.md 3.6 / 4.3 / 5.5 / 10.1 节与 docs/PITFALLS.md #5：
1. 仅使用 verified / client_signed 已核验事实卡；fact_count < min_facts_for_index 时强制 noindex；
2. 停费降级（degraded）：仅保留企业名与基础概况，自动剥离全部产品参数、案例与 contact_hook，且移出 catalog.json；
3. 停费下线（offline）：物理删除企业目录，并在 nginx_gone.conf 写入 return 410; 规则；
4. 所有机器结构化文件（catalog.json / sitemap.xml / JSON-LD）必须通过 T-14 合规闸门语法与无自然语言污染校验。
"""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from typing import Any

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
)
from app.generators import directory_artifacts as _artifacts
from app.generators import directory_index_ops as _index_ops
from app.services import workspace_service

_VERIFIED_STATUSES = (FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED)
_STATUS_LABELS = _artifacts._STATUS_LABELS
_slugify_company = _artifacts._slugify_company
_default_index_submissions = _artifacts._default_index_submissions
build_directory_zip_bytes = _artifacts.build_directory_zip_bytes
ingest_nginx_bot_hits = _index_ops.ingest_nginx_bot_hits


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
    rendered_html, rendered_md = _artifacts._render_and_write_company_files(
        ws=ws,
        page=page,
        facts=facts,
        faqs=faqs,
        dist_root=dist_root,
        bundle=bundle,
    )
    root_artifacts = _artifacts._rebuild_site_root_files(
        db, dist_root=dist_root, bundle=bundle, load_facts_fn=_load_verified_facts
    )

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
    return _index_ops.update_index_submission(
        db,
        workspace_id,
        platform_key=platform_key,
        submitted=submitted,
        get_status_fn=get_workspace_directory_status,
    )


def push_directory_index_urls(
    db: Session,
    workspace_id: str,
    *,
    platform_key: str = "bing_indexnow",
    api_token: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    return _index_ops.push_directory_index_urls(
        db,
        workspace_id,
        platform_key=platform_key,
        api_token=api_token,
        dry_run=dry_run,
        get_status_fn=get_workspace_directory_status,
    )
