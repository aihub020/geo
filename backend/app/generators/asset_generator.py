"""交付物资产插件化编译引擎（T-15）。

严格遵循 docs/SPEC.md 1.5 / 3.9 节：
1. 插件化注册 4 类交付物编译器（article / site_fix_pack / marketing_plan / process_sop）；
2. 仅采用 status IN ('verified', 'client_signed') 的已核验事实卡；缺事实绝不编造，强制标注 [待确认]；
3. 全部产出强制经过 T-14 合规闸门与 asset_service 状态机校验。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import json
from typing import Any

from jinja2 import Environment, FileSystemLoader
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, AppConfigBundle, IndustryPackConfig, get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    AuditDimension,
    FactCard,
    FactCardStatus,
    OpportunityCard,
    PresenceAudit,
    Question,
    Workspace,
)
from app.services import asset_service, audit_service, workspace_service

_VERIFIED_STATUSES = (FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED)

_CATEGORY_LABELS = {
    "product_spec": "产品参数",
    "certification": "资质认证",
    "company_profile": "企业概况",
    "application": "应用工况",
    "process": "生产工艺",
    "case_study": "应用案例",
}

_AUDIT_DIMENSION_LABELS = {
    "website": "官网 Agent-ready 体检",
    "seo": "搜索与收录表现",
    "b2b": "B2B 垂类平台覆盖",
    "wiki": "百科词条一致性",
    "registry": "工商信息一致性",
    "social": "自媒体矩阵活跃度",
    "process": "内部获客流程",
}


@dataclass(slots=True)
class AssetGenerationContext:
    db: Session
    workspace: Workspace
    bundle: AppConfigBundle
    pack: IndustryPackConfig
    title: str
    topic_focus: str
    verified_facts: list[FactCard]
    requested_fact_ids: list[str]
    questions: list[Question]
    audits: list[PresenceAudit]
    process_diag: dict[str, Any]
    opportunities: list[OpportunityCard]
    require_interest_disclosure: bool
    include_contact_hook: bool


class AssetGeneratorPlugin(ABC):
    """资产编译插件基类。"""

    asset_type: str
    display_name: str
    target_layer: str
    template_name: str
    content_format: str = "markdown"
    supports_interest_disclosure: bool = False
    description: str

    def meta(self) -> dict[str, Any]:
        return {
            "asset_type": self.asset_type,
            "display_name": self.display_name,
            "target_layer": self.target_layer,
            "content_format": self.content_format,
            "supports_interest_disclosure": self.supports_interest_disclosure,
            "description": self.description,
        }

    def default_title(self, ctx: AssetGenerationContext) -> str:
        return f"{ctx.workspace.name} · {self.display_name}"

    @abstractmethod
    def build_template_vars(self, ctx: AssetGenerationContext) -> dict[str, Any]:
        """构造对应 Jinja2 模板渲染上下文。"""


def _format_facts_for_template(facts: list[FactCard]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for f in facts:
        rows.append(
            {
                "id": f.id,
                "category": f.category,
                "category_label": _CATEGORY_LABELS.get(f.category, f.category),
                "subject": f.subject,
                "attribute": f.attribute,
                "raw_value": f.raw_value,
                "unit": f.unit or "",
                "source_page": f.source_page,
                "status_label": "客户已签收" if f.status == FactCardStatus.CLIENT_SIGNED else "已核验",
            }
        )
    return rows


def _build_contact_hook_lines(ws: Workspace) -> list[str]:
    hook = ws.contact_hook or {}
    lines: list[str] = []
    label_map = [
        ("contact_name", "技术对接人"),
        ("phone", "联系电话"),
        ("wechat", "微信咨询"),
        ("email", "商务邮箱"),
        ("website", "企业官网"),
        ("cta_text", "服务指引"),
    ]
    for key, label in label_map:
        val = str(hook.get(key) or "").strip()
        if val:
            lines.append(f"{label}：{val}")
    return lines


def _build_common_vars(ctx: AssetGenerationContext) -> dict[str, Any]:
    fact_views = _format_facts_for_template(ctx.verified_facts)
    subjects = list(dict.fromkeys(f["subject"] for f in fact_views))
    standards = ctx.pack.entity_anchors.standards[:5]
    cas_list = [f"{c.label}（CAS {c.code}）" for c in ctx.pack.entity_anchors.cas_numbers[:3]]
    return {
        "workspace": ctx.workspace,
        "industry_name": ctx.pack.name,
        "title": ctx.title,
        "topic_focus": ctx.topic_focus,
        "verified_facts": fact_views,
        "fact_subjects_summary": "、".join(subjects[:5]) if subjects else "待补齐",
        "standards_summary": "、".join(standards) if standards else "相关行业标准",
        "anchors_summary": "；".join(cas_list),
        "core_products_summary": "、".join(ctx.pack.seed_keywords.products[:3]),
        "contact_hook_lines": _build_contact_hook_lines(ctx.workspace),
    }


class ArticleAssetGenerator(AssetGeneratorPlugin):
    asset_type = "article"
    display_name = "L2 行业选型科普稿件（AutoGEO）"
    target_layer = "L2 高权重第三方平台 / 自有内容号"
    template_name = "asset_article.md.j2"
    supports_interest_disclosure = True
    description = "按 AutoGEO 结构化规则编译核心结论、已核验参数表、标准锚点与 FAQ，缺事实时标 [待确认] 拦截。"

    def default_title(self, ctx: AssetGenerationContext) -> str:
        return f"{ctx.topic_focus}选型指南与核心参数解析（{ctx.workspace.name}）"

    def build_template_vars(self, ctx: AssetGenerationContext) -> dict[str, Any]:
        common = _build_common_vars(ctx)
        faq_items = [
            {"text": q.text, "condition": q.condition}
            for q in ctx.questions[:5]
        ]
        show_contact_hook = ctx.include_contact_hook and not ctx.require_interest_disclosure
        return {
            **common,
            "faq_items": faq_items,
            "show_contact_hook": show_contact_hook,
        }


class SiteFixPackAssetGenerator(AssetGeneratorPlugin):
    asset_type = "site_fix_pack"
    display_name = "L3 客户官网 Agent-ready 改造包"
    target_layer = "L3 企业官网改造交付"
    template_name = "asset_site_fix_pack.md.j2"
    supports_interest_disclosure = False
    description = "汇总官网体检硬伤清单，生成 AI 爬虫放行 robots.txt 与 Organization+Product+FAQPage JSON-LD。"

    def build_template_vars(self, ctx: AssetGenerationContext) -> dict[str, Any]:
        common = _build_common_vars(ctx)
        website_issues: list[dict[str, Any]] = []
        for audit in ctx.audits:
            if audit.dimension == AuditDimension.WEBSITE:
                for issue in audit.issues_json or []:
                    if isinstance(issue, dict):
                        website_issues.append(issue)

        ua_cfg = ctx.bundle.ai_bot_user_agents
        bot_lines: list[str] = []
        for bot in [*ua_cfg.domestic_ai_and_search_bots, *ua_cfg.global_ai_bots]:
            for ua in bot.ua_substrings[:1]:
                bot_lines.append(f"# {bot.name} ({bot.vendor})")
                bot_lines.append(f"User-agent: {ua}")
                bot_lines.append("Allow: /")
                bot_lines.append("")
        bot_lines.extend(["User-agent: *", "Allow: /"])
        robots_txt_snippet = "\n".join(bot_lines)

        fact_properties = [
            {
                "@type": "PropertyValue",
                "name": f"{f.subject} · {f.attribute}",
                "value": f"{f.raw_value} {f.unit or ''}".strip() if ctx.verified_facts else "[待确认]",
            }
            for f in ctx.verified_facts[:8]
        ]
        if not fact_properties:
            fact_properties = [
                {
                    "@type": "PropertyValue",
                    "name": "核心产品参数",
                    "value": "[待确认]",
                }
            ]

        json_ld_obj: dict[str, Any] = {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "Organization",
                    "name": ctx.workspace.name,
                    "description": f"{ctx.pack.name}生产制造企业（{ctx.topic_focus}）",
                    "url": str((ctx.workspace.contact_hook or {}).get("website") or ""),
                },
                {
                    "@type": "Product",
                    "name": ctx.pack.seed_keywords.products[0] if ctx.pack.seed_keywords.products else ctx.workspace.name,
                    "brand": {"@type": "Brand", "name": ctx.workspace.name},
                    "additionalProperty": fact_properties,
                },
            ],
        }
        if ctx.questions:
            json_ld_obj["@graph"].append(
                {
                    "@type": "FAQPage",
                    "mainEntity": [
                        {
                            "@type": "Question",
                            "name": q.text,
                            "acceptedAnswer": {
                                "@type": "Answer",
                                "text": (
                                    f"请结合工况参数核对 {ctx.workspace.name} 已核验检测指标。"
                                    if ctx.verified_facts
                                    else "[待确认]"
                                ),
                            },
                        }
                        for q in ctx.questions[:3]
                    ],
                }
            )

        return {
            **common,
            "website_issues": website_issues,
            "robots_txt_snippet": robots_txt_snippet,
            "json_ld_snippet": json.dumps(json_ld_obj, ensure_ascii=False, indent=2),
        }


class MarketingPlanAssetGenerator(AssetGeneratorPlugin):
    asset_type = "marketing_plan"
    display_name = "《网络营销整体规划书》"
    target_layer = "客户战略规划增值交付物"
    template_name = "asset_marketing_plan.md.j2"
    supports_interest_disclosure = False
    description = "整合全网 6 维体检、蓝海高分机会卡、三层平台投放矩阵与 90 天标准化落地路线图。"

    def build_template_vars(self, ctx: AssetGenerationContext) -> dict[str, Any]:
        common = _build_common_vars(ctx)
        audit_rows: list[dict[str, Any]] = []
        for a in ctx.audits:
            score_val = float(a.score) if a.score is not None else 0.0
            issue_cnt = len(a.issues_json or [])
            audit_rows.append(
                {
                    "dimension_label": _AUDIT_DIMENSION_LABELS.get(a.dimension.value, a.dimension.value),
                    "score_text": f"{score_val:.1f} 分" if a.score is not None else "待评分",
                    "issue_count": issue_cnt,
                    "priority": "高（优先修复）" if score_val < 70 or issue_cnt >= 3 else "常规优化",
                }
            )

        opp_views = [
            {
                "title": o.title,
                "total_score": float(o.total_score),
                "confidence_label": "可信" if o.confidence.value == "credible" else "假设",
                "time_window": o.time_window,
                "summary": o.summary,
            }
            for o in ctx.opportunities[:5]
        ]

        return {
            **common,
            "audit_rows": audit_rows,
            "process_diag": ctx.process_diag,
            "opportunities": opp_views,
            "b2b_platforms_summary": "、".join(p.name for p in ctx.pack.platforms.b2b[:5]) or "主流工业 B2B 平台",
            "media_platforms_summary": "、".join(p.name for p in ctx.pack.platforms.media_and_associations[:5]) or "行业媒体与知乎",
            "wiki_platforms_summary": "、".join(p.name for p in ctx.pack.platforms.wiki_and_registry[:4]) or "百科与工商名录",
        }


class ProcessSopAssetGenerator(AssetGeneratorPlugin):
    asset_type = "process_sop"
    display_name = "《获客流程优化建议与 SOP》"
    target_layer = "企业内部销售-技术协同交付物"
    template_name = "asset_process_sop.md.j2"
    supports_interest_disclosure = False
    description = "基于脱敏询盘响应 SLA、跟进深度与 AI 渠道占比诊断，输出标准化接单与销售应答话术 SOP。"

    def build_template_vars(self, ctx: AssetGenerationContext) -> dict[str, Any]:
        common = _build_common_vars(ctx)
        return {
            **common,
            "process_diag": ctx.process_diag,
        }


_GENERATORS: tuple[AssetGeneratorPlugin, ...] = (
    ArticleAssetGenerator(),
    SiteFixPackAssetGenerator(),
    MarketingPlanAssetGenerator(),
    ProcessSopAssetGenerator(),
)
_GENERATOR_MAP: dict[str, AssetGeneratorPlugin] = {
    g.asset_type: g for g in _GENERATORS
}


def list_supported_generators() -> list[dict[str, Any]]:
    """返回全部已注册交付物编译插件元数据。"""
    return [g.meta() for g in _GENERATORS]


def generate_workspace_asset(
    db: Session,
    workspace_id: str,
    *,
    asset_type: str,
    title: str | None = None,
    topic_focus: str | None = None,
    fact_card_ids: list[str] | None = None,
    question_ids: list[str] | None = None,
    require_interest_disclosure: bool = False,
    include_contact_hook: bool = True,
) -> dict[str, Any]:
    """基于已核验事实卡编译交付物资产，并强制通过 T-14 合规闸门落库。"""
    plugin = _GENERATOR_MAP.get(asset_type)
    if plugin is None:
        available = ", ".join(sorted(_GENERATOR_MAP.keys()))
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"不支持的资产编译类型 '{asset_type}'，可选：{available}",
            http_status=400,
        )

    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]

    # 1. 加载事实卡：若明确传入 ID，则按 ID 读取（含未核验项会由 T-14 拦截）；未传则自动取全部已核验事实卡
    if fact_card_ids:
        selected_facts = list(
            db.scalars(
                select(FactCard).where(
                    FactCard.workspace_id == ws.id,
                    FactCard.id.in_(fact_card_ids),
                )
            ).all()
        )
        verified_facts = [f for f in selected_facts if f.status in _VERIFIED_STATUSES]
        requested_fact_ids = list(fact_card_ids)
    else:
        verified_facts = list(
            db.scalars(
                select(FactCard)
                .where(
                    FactCard.workspace_id == ws.id,
                    FactCard.status.in_(_VERIFIED_STATUSES),
                )
                .order_by(FactCard.created_at.asc())
            ).all()
        )
        requested_fact_ids = [f.id for f in verified_facts]

    # 2. 加载问题库、全网体检、内部流程诊断与蓝海机会卡
    q_stmt = select(Question).where(Question.workspace_id == ws.id)
    if question_ids:
        q_stmt = q_stmt.where(Question.id.in_(question_ids))
    questions = list(
        db.scalars(q_stmt.order_by(Question.created_at.desc()).limit(20)).all()
    )

    audits = list(
        db.scalars(
            select(PresenceAudit)
            .where(PresenceAudit.workspace_id == ws.id)
            .order_by(PresenceAudit.created_at.desc())
        ).all()
    )
    # 每个维度保留最新一条体检记录
    latest_audits_map: dict[str, PresenceAudit] = {}
    for a in audits:
        if a.dimension.value not in latest_audits_map:
            latest_audits_map[a.dimension.value] = a

    process_diag = audit_service.get_process_diagnosis(db, ws.id)
    opportunities = list(
        db.scalars(
            select(OpportunityCard)
            .where(OpportunityCard.workspace_id == ws.id)
            .order_by(OpportunityCard.total_score.desc())
            .limit(10)
        ).all()
    )

    resolved_focus = (topic_focus or "").strip() or (
        pack.seed_keywords.applications[0] if pack.seed_keywords.applications else pack.name
    )

    ctx = AssetGenerationContext(
        db=db,
        workspace=ws,
        bundle=bundle,
        pack=pack,
        title="",
        topic_focus=resolved_focus,
        verified_facts=verified_facts,
        requested_fact_ids=requested_fact_ids,
        questions=questions,
        audits=list(latest_audits_map.values()),
        process_diag=process_diag,
        opportunities=opportunities,
        require_interest_disclosure=require_interest_disclosure and plugin.supports_interest_disclosure,
        include_contact_hook=include_contact_hook,
    )
    ctx.title = (title or "").strip() or plugin.default_title(ctx)

    templates_dir = REPO_ROOT / "backend" / "app" / "templates"
    env = Environment(loader=FileSystemLoader(str(templates_dir)), autoescape=False)
    template = env.get_template(plugin.template_name)
    rendered_md = template.render(**plugin.build_template_vars(ctx))

    return asset_service.create_asset_draft(
        db=db,
        workspace_id=ws.id,
        title=ctx.title,
        asset_type=plugin.asset_type,
        content=rendered_md,
        content_format=plugin.content_format,  # type: ignore[arg-type]
        fact_card_ids=requested_fact_ids,
        require_interest_disclosure=ctx.require_interest_disclosure,
        template_version="v1.0.0",
        run_check_immediately=True,
    )
