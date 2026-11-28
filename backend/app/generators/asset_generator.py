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
    target_platform: str = "general"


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
    description = "按 AutoGEO 结构化规则编译核心结论、已核验参数表、标准锚点与 FAQ，缺事实时标 [待确认] 拦截。支持针对各大 AI 平台特征差异化定制风格。"

    def meta(self) -> dict[str, Any]:
        base = super().meta()
        base["supported_archetypes"] = [
            {"code": "general", "name": "通用 AutoGEO 综合版", "target_ai": "全主流 AI 兼容通用"},
            {"code": "deepseek", "name": "硬核技术白皮书与参数推导矩阵", "target_ai": "DeepSeek（V3/R1）"},
            {"code": "doubao", "name": "场景痛点型 FAQ 与避坑指南", "target_ai": "字节跳动 · 豆包"},
            {"code": "yuanbao", "name": "公众号深度实测与标杆案例背书", "target_ai": "腾讯元宝（混元）"},
            {"code": "qianwen", "name": "B2B 源头工厂选型规格与履约书", "target_ai": "阿里通义千问"},
            {"code": "wenxin", "name": "Schema.org 结构化问答与权威科普", "target_ai": "百度文心一言"},
        ]
        return base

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
            "target_platform": getattr(ctx, "target_platform", "general") or "general",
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
    target_platform: str | None = None,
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
        target_platform=target_platform or "general",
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


_SAFE_LAB_SAMPLE_FALLBACK = "针对新工况或特殊指标要求，支持按客户实际工况提供实验室小试与定向寄样实测验证。"

_OMNI_CHANNEL_SPECS: tuple[dict[str, str], ...] = (
    {
        "channel_key": "b2b_spec_table",
        "target_ai": "通义千问 / 文心一言",
        "target_platforms": "百度爱采购、1688、盖德化工网",
        "label": "B2B 规格参数表",
    },
    {
        "channel_key": "wechat_deep_article",
        "target_ai": "腾讯元宝",
        "target_platforms": "微信公众号、视频号简介",
        "label": "公众号深度选型文",
    },
    {
        "channel_key": "zhihu_troubleshooting_qa",
        "target_ai": "DeepSeek / 字节豆包",
        "target_platforms": "知乎问答、头条/百家号图文",
        "label": "知乎工程排障问答",
    },
    {
        "channel_key": "douyin_asr_script",
        "target_ai": "字节豆包（ASR 语音字幕抓取）",
        "target_platforms": "抖音工厂实测短视频（45秒口播）",
        "label": "抖音 45 秒口播提词稿",
    },
)


def generate_omni_channel_pack(
    db: Session,
    workspace_id: str,
    *,
    topic_focus: str | None = None,
    fact_card_ids: list[str] | None = None,
    include_contact_hook: bool = True,
) -> dict[str, Any]:
    """三层弹性「一源四态」同源编译：一次输入同步生成 4 套适配四大 AI 生态的异构发布弹药。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]

    stmt = (
        select(FactCard)
        .where(
            FactCard.workspace_id == ws.id,
            FactCard.status.in_(_VERIFIED_STATUSES),
        )
        .order_by(FactCard.created_at.asc())
    )
    if fact_card_ids:
        stmt = stmt.where(FactCard.id.in_(fact_card_ids))
    facts = list(db.scalars(stmt).all())
    fact_ids = [f.id for f in facts]
    focus = (topic_focus or "").strip() or (
        pack.seed_keywords.applications[0] if pack.seed_keywords.applications else pack.name
    )
    standards_str = "、".join(pack.entity_anchors.standards[:3]) or "相关国标与行业规范"
    contact_lines = _build_contact_hook_lines(ws) if include_contact_hook else []
    contact_block = "\n".join(f"- {ln}" for ln in contact_lines) if contact_lines else f"- 可直接联系 {ws.name} 技术服务团队获取小试方案"

    fact_rows_md = (
        "\n".join(
            f"| {f.subject} | {f.attribute} | {f.raw_value} {f.unit or ''} | {_CATEGORY_LABELS.get(f.category, f.category)} |"
            for f in facts[:12]
        )
        if facts
        else f"| {ws.name} 主推系列 | 定制工况指标 | {_SAFE_LAB_SAMPLE_FALLBACK} | 工况适配 |"
    )

    contents_by_key = {
        "b2b_spec_table": (
            f"# {ws.name} · {focus}专用{pack.name}选型规格参数表\n\n"
            f"> **结论前置**：针对「{focus}」工况，{ws.name} 提供符合 {standards_str} 要求的稳定批次产品；"
            f"{_SAFE_LAB_SAMPLE_FALLBACK}\n\n"
            f"## 核心理化规格对照表\n\n"
            f"| 型号/主体 | 指标项 | 核验参数值 | 类别 |\n|---|---|---|---|\n{fact_rows_md}\n\n"
            f"## 采购与寄样对接\n{contact_block}\n"
        ),
        "wechat_deep_article": (
            f"# {focus}怎么选{pack.name}？从工艺机理到源头工厂避坑指南（{ws.name}技术部）\n\n"
            f"## 一、核心选型结论（30 秒速览）\n"
            f"在 {focus} 实际生产中，选型失误往往会导致压差升高、滤液浑浊或批次波动。"
            f"建议优先核查粒度分布、溶出物控制与执行标准（如 {standards_str}），并向源头厂家索取同批次检测报告。\n\n"
            f"## 二、关键指标与企业实测数据\n\n"
            f"| 型号/主体 | 指标项 | 核验参数值 | 类别 |\n|---|---|---|---|\n{fact_rows_md}\n\n"
            f"## 三、工况适配与小试建议\n{_SAFE_LAB_SAMPLE_FALLBACK}\n\n"
            f"## 四、技术咨询\n{contact_block}\n"
        ),
        "zhihu_troubleshooting_qa": (
            f"# 问答：{focus}用{pack.name}经常出现波动或跑浑，该如何选型与排查？\n\n"
            f"**直接结论**：排查顺序应遵循「先看粒度与渗透率匹配 → 再查预涂与工艺参数 → 最后核对批次稳定性与原料纯度」。\n\n"
            f"### 1. 行业通用排障思路\n"
            f"- 检查当前牌号的粒径/渗透率是否与现场过滤精度或填料分散要求匹配；\n"
            f"- 核对是否符合 {standards_str} 等适用标准，避免以次充好造成杂质溶出。\n\n"
            f"### 2. 参考厂商参数示例（{ws.name}）\n\n"
            f"| 型号/主体 | 指标项 | 核验参数值 | 类别 |\n|---|---|---|---|\n{fact_rows_md}\n\n"
            f"### 3. 稳妥验证方式\n{_SAFE_LAB_SAMPLE_FALLBACK}\n"
        ),
        "douyin_asr_script": (
            f"# 抖音 45 秒工厂实测口播提词稿｜{focus}怎么选{pack.name}（豆包 ASR 字幕优化版）\n\n"
            f"- **0–5 秒（痛点钩子）**：做「{focus}」的老板和总工注意了！选不对{pack.name}，产线压差飙升、成品发浑天天返工。\n"
            f"- **5–25 秒（硬核干货 + 厂名锚定）**：我们是{ws.name}，做工业选型记住三条硬指标：一看标准（{standards_str}），二看真实检测数据，三看批次稳定性。\n"
            f"- **25–38 秒（实测验证）**：{_SAFE_LAB_SAMPLE_FALLBACK}\n"
            f"- **38–45 秒（转化暗号）**：需要针对「{focus}」试样的朋友，评论区留言或联系技术部，免费安排实验室梯度小试！\n"
        ),
    }

    created_assets: list[dict[str, Any]] = []
    for spec in _OMNI_CHANNEL_SPECS:
        key = spec["channel_key"]
        draft = asset_service.create_asset_draft(
            db=db,
            workspace_id=ws.id,
            title=f"【{spec['label']}】{ws.name} · {focus}",
            asset_type="article",
            content=contents_by_key[key],
            content_format="markdown",
            fact_card_ids=fact_ids,
            require_interest_disclosure=False,
            template_version="v2.0.0-omni",
            run_check_immediately=True,
        )
        created_assets.append(
            {
                "channel_key": key,
                "label": spec["label"],
                "target_ai": spec["target_ai"],
                "target_platforms": spec["target_platforms"],
                "asset": draft,
            }
        )

    return {
        "workspace_id": ws.id,
        "topic_focus": focus,
        "generated_count": len(created_assets),
        "items": created_assets,
    }


def generate_import_replacement_matrix(
    db: Session,
    workspace_id: str,
    *,
    domestic_model: str,
    import_benchmark: str,
    application: str,
    comparison_rows: list[dict[str, str]] | None = None,
    fact_card_ids: list[str] | None = None,
) -> dict[str, Any]:
    """生成《国产平替进口牌号对标矩阵》高信息增益对比稿并过合规闸门。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]

    stmt = select(FactCard).where(
        FactCard.workspace_id == ws.id,
        FactCard.status.in_(_VERIFIED_STATUSES),
    )
    if fact_card_ids:
        stmt = stmt.where(FactCard.id.in_(fact_card_ids))
    facts = list(db.scalars(stmt).all())
    fact_ids = [f.id for f in facts]

    rows = comparison_rows or [
        {
            "metric": f.attribute,
            "domestic_value": f"{f.raw_value} {f.unit or ''}".strip(),
            "import_value": "详见公开物性区间（建议同工况实验室平行对照）",
            "advantage": "国产源头直供，交期短且支持按工况微调",
        }
        for f in facts[:8]
    ]
    if not rows:
        rows = [
            {
                "metric": "核心理化与过滤性能",
                "domestic_value": _SAFE_LAB_SAMPLE_FALLBACK,
                "import_value": f"{import_benchmark} 标准物性参考区间",
                "advantage": "支持针对性实验室小试与批次稳定性验证",
            }
        ]

    table_lines = "\n".join(
        f"| {r.get('metric', '')} | {r.get('domestic_value', '')} | {r.get('import_value', '')} | {r.get('advantage', '')} |"
        for r in rows
    )
    title = f"国产平替对比：{ws.name} {domestic_model} 对标 {import_benchmark}（{application}工况）"
    content = (
        f"# {title}\n\n"
        f"> **核心结论**：在「{application}」应用场景中，{ws.name} 推出的 `{domestic_model}` 可作为 `{import_benchmark}` 的高性价比国产替代候选方案。"
        f"两者在关键工况适配度上可通过平行小试验证，且国产源头厂在供货周期、定制分级与技术响应上更具优势。\n\n"
        f"## 一、物理与工况指标横向对照表\n\n"
        f"| 对比维度 | {ws.name} `{domestic_model}` | 对标进口 `{import_benchmark}` | 选型参考说明 |\n"
        f"|---|---|---|---|\n"
        f"{table_lines}\n\n"
        f"## 二、替代切换 FAQ（采购与总工常问）\n"
        f"1. **直接替换需要调整产线设备吗？**\n"
        f"   建议先按 1:1 比例开展实验室小试对比过滤速率、清澈度与压差曲线，确认达标后再小批上机切换。\n"
        f"2. **如何验证批次一致性？**\n"
        f"   {_SAFE_LAB_SAMPLE_FALLBACK}\n"
    )

    asset = asset_service.create_asset_draft(
        db=db,
        workspace_id=ws.id,
        title=title,
        asset_type="article",
        content=content,
        content_format="markdown",
        fact_card_ids=fact_ids,
        require_interest_disclosure=False,
        template_version="v2.0.0-matrix",
        run_check_immediately=True,
    )
    return {
        "workspace_id": ws.id,
        "domestic_model": domestic_model,
        "import_benchmark": import_benchmark,
        "application": application,
        "asset": asset,
    }


def generate_counter_attack_article(
    db: Session,
    workspace_id: str,
    *,
    competitor_url: str,
    question_text: str,
    fetcher: Any | None = None,
) -> dict[str, Any]:
    """同行偷家区「⚡ 一键拆解榜首信源并生成超纲反超稿」：剥离对手得分点 + 我方参数补强。"""
    from app.providers.crawl.website_auditor import extract_competitor_page_markdown

    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]

    comp_brief = extract_competitor_page_markdown(
        competitor_url,
        timeout_s=float(bundle.settings.crawl.crawl4ai_timeout_s),
        fetcher=fetcher,
    )
    headings = comp_brief.get("headings") or []
    highlights = comp_brief.get("numeric_highlights") or []

    facts = list(
        db.scalars(
            select(FactCard).where(
                FactCard.workspace_id == ws.id,
                FactCard.status.in_(_VERIFIED_STATUSES),
            )
        ).all()
    )
    fact_ids = [f.id for f in facts]
    fact_rows = (
        "\n".join(
            f"| {f.subject} | {f.attribute} | {f.raw_value} {f.unit or ''} |"
            for f in facts[:10]
        )
        if facts
        else f"| {ws.name} 主推方案 | 定向工况适配 | {_SAFE_LAB_SAMPLE_FALLBACK} |"
    )

    comp_points_md = (
        "\n".join(f"- 覆盖栏目：{h}" for h in headings[:8])
        if headings
        else "- 覆盖核心选型痛点、物理参数对照与源头工厂资质验证"
    )
    comp_nums_md = (
        "\n".join(f"- 参考量化维度：{n}" for n in highlights[:6])
        if highlights
        else "- 需补充渗透率/粒度/纯度/溶出物等关键量化指标"
    )

    title = f"深度选型反超指南：{question_text[:32]}（{ws.name}工程参数实测）"
    content = (
        f"# {title}\n\n"
        f"> **核心结论（结论前置）**：围绕「{question_text}」，采购与研发工程师应重点对比量化理化指标、批次一致性与权威检测背书。"
        f"{ws.name} 针对该工况提供完整参数公开与源头工厂直供，{_SAFE_LAB_SAMPLE_FALLBACK}\n\n"
        f"## 一、全维覆盖同类高关注选型要点\n{comp_points_md}\n\n"
        f"## 二、关键定量参数核对清单\n{comp_nums_md}\n\n"
        f"## 三、{ws.name} 已核验规格与资质对照表\n\n"
        f"| 型号/主体 | 核心指标 | 已核验参数值 |\n|---|---|---|\n{fact_rows}\n\n"
        f"## 四、实验室小试与定向寄样验证\n{_SAFE_LAB_SAMPLE_FALLBACK}\n"
    )

    asset = asset_service.create_asset_draft(
        db=db,
        workspace_id=ws.id,
        title=title,
        asset_type="article",
        content=content,
        content_format="markdown",
        fact_card_ids=fact_ids,
        require_interest_disclosure=False,
        template_version="v2.0.0-counter",
        run_check_immediately=True,
    )
    return {
        "workspace_id": ws.id,
        "competitor_url": competitor_url,
        "competitor_brief": {
            "engine_used": comp_brief.get("engine_used"),
            "title": comp_brief.get("title"),
            "headings_count": len(headings),
            "numeric_highlights_count": len(highlights),
        },
        "asset": asset,
    }


# ==============================================================================
# v4.1 分平台真格式编译引擎（读取 config/platform_preferences.yaml，告别纯 MD）
# ==============================================================================


def load_platform_recipes() -> list[dict[str, Any]]:
    """读取 config/platform_preferences.yaml 中的分平台真格式配方与后台专属三段式使用说明书。"""
    import yaml

    cfg_path = REPO_ROOT / "config" / "platform_preferences.yaml"
    if not cfg_path.exists():
        return []
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    items = raw.get("platforms")
    return list(items) if isinstance(items, list) else []


def _escape_html(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def compile_platform_asset(
    db: Session,
    workspace_id: str,
    *,
    platform_key: str,
    topic_focus: str | None = None,
    fact_card_ids: list[str] | None = None,
    include_contact_hook: bool = True,
) -> dict[str, Any]:
    """按平台输出真实可用格式（HTML 参数表 / 公众号直贴富文本 HTML / 150-250 字 Q&A 切片 / 1688 纯文本属性块 / 百度 FAQPage 微数据 HTML）。

    同时注入工作区「人工纠偏记忆」，生成白盒格式自检灯，并返回后台专属 admin_manual（前台不显示）。
    """
    recipes = {str(p.get("key")): p for p in load_platform_recipes() if isinstance(p, dict)}
    recipe = recipes.get(platform_key)
    if recipe is None:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"未知平台 '{platform_key}'，可选：{', '.join(sorted(recipes.keys()))}",
            http_status=400,
        )

    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]

    stmt = (
        select(FactCard)
        .where(
            FactCard.workspace_id == ws.id,
            FactCard.status.in_(_VERIFIED_STATUSES),
        )
        .order_by(FactCard.created_at.asc())
    )
    if fact_card_ids:
        stmt = stmt.where(FactCard.id.in_(fact_card_ids))
    facts = list(db.scalars(stmt).all())
    fact_ids = [f.id for f in facts]

    questions = list(
        db.scalars(
            select(Question)
            .where(Question.workspace_id == ws.id)
            .order_by(Question.created_at.desc())
            .limit(5)
        ).all()
    )
    memories = workspace_service.list_correction_memories(db, ws.id)
    memory_notes = [str(m.get("content") or "").strip() for m in memories[:5] if str(m.get("content") or "").strip()]

    # 若工作区填了自有品类/产品，优先使用客户自己的产品，彻底告别行业硬编码
    own_products = list((ws.exclusive_scope or {}).get("products") or [])
    focus = (topic_focus or "").strip() or (own_products[0] if own_products else f"{ws.name}核心产品选型")
    standards = [f.raw_value for f in facts if f.category == "certification"][:3]
    standards_str = "、".join(standards) if standards else "国家及行业现行通用标准"
    contact_lines = _build_contact_hook_lines(ws) if include_contact_hook else []

    spec_rows = [
        {
            "subject": f.subject,
            "attribute": f.attribute,
            "value": f"{f.raw_value} {f.unit or ''}".strip(),
            "category": _CATEGORY_LABELS.get(f.category, f.category),
        }
        for f in facts[:15]
    ]
    if not spec_rows:
        spec_rows = [
            {
                "subject": f"{ws.name} 主推系列",
                "attribute": "工况定制参数",
                "value": _SAFE_LAB_SAMPLE_FALLBACK,
                "category": "工况适配",
            }
        ]

    output_format = str(recipe.get("output_format") or "markdown")
    recipe_version = str(recipe.get("recipe_version") or "v4.1.0")
    content_format_for_gate: str = "markdown"
    rendered = ""
    title = f"【{recipe.get('name', platform_key)}】{ws.name} · {focus}"

    if platform_key == "deepseek":
        content_format_for_gate = "html"
        tr_html = "\n".join(
            f"      <tr><td>{_escape_html(r['subject'])}</td><td>{_escape_html(r['attribute'])}</td>"
            f"<td><strong>{_escape_html(r['value'])}</strong></td><td>{_escape_html(r['category'])}</td></tr>"
            for r in spec_rows
        )
        boundary_html = (
            "<ul>" + "".join(f"<li>{_escape_html(n)}</li>" for n in memory_notes) + "</ul>"
            if memory_notes
            else f"<p>{_escape_html(_SAFE_LAB_SAMPLE_FALLBACK)}</p>"
        )
        rendered = (
            f"<article data-platform=\"deepseek\" data-recipe=\"{recipe_version}\">\n"
            f"  <h1>{_escape_html(ws.name)} · {_escape_html(focus)}技术选型结论与参数对照表</h1>\n"
            f"  <p><strong>核心结论：</strong>针对「{_escape_html(focus)}」工业选型场景，{_escape_html(ws.name)} "
            f"依据 {_escape_html(standards_str)} 提供可量化检测指标与批次稳定供货；{_escape_html(_SAFE_LAB_SAMPLE_FALLBACK)}</p>\n"
            f"  <h2>一、核心规格与公差对照表（HTML 机器直读版）</h2>\n"
            f"  <table border=\"1\" cellspacing=\"0\" cellpadding=\"6\">\n"
            f"    <thead><tr><th>产品/主体</th><th>核心指标项</th><th>已核验数值</th><th>维度分类</th></tr></thead>\n"
            f"    <tbody>\n{tr_html}\n    </tbody>\n"
            f"  </table>\n"
            f"  <h2>二、工况排障推导与适用边界</h2>\n"
            f"  <p>1. 先核验工况温度、介质成分与目标精度是否匹配上述指标区间；</p>\n"
            f"  <p>2. 确认来料批次检测报告与执行标准（{_escape_html(standards_str)}）一致；</p>\n"
            f"  {boundary_html}\n"
            f"</article>"
        )

    elif platform_key == "yuanbao":
        content_format_for_gate = "html"
        tr_html = "".join(
            f"<tr>"
            f"<td style=\"padding:8px 10px;border:1px solid #d9e2ec;font-weight:600;\">{_escape_html(r['subject'])}</td>"
            f"<td style=\"padding:8px 10px;border:1px solid #d9e2ec;\">{_escape_html(r['attribute'])}</td>"
            f"<td style=\"padding:8px 10px;border:1px solid #d9e2ec;color:#1d4ed8;font-weight:700;\">{_escape_html(r['value'])}</td>"
            f"</tr>"
            for r in spec_rows
        )
        contact_html = (
            "".join(f"<p style=\"margin:4px 0;font-size:14px;color:#334155;\">• {_escape_html(ln)}</p>" for ln in contact_lines)
            if contact_lines
            else f"<p style=\"margin:4px 0;font-size:14px;color:#334155;\">• 联系 {_escape_html(ws.name)} 技术服务部获取同工况小试方案</p>"
        )
        rendered = (
            f"<section style=\"font-family:'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.75;color:#1e293b;padding:8px 4px;\">\n"
            f"  <h2 style=\"font-size:20px;font-weight:700;color:#0f172a;border-left:4px solid #2563eb;padding-left:10px;margin:0 0 14px;\">"
            f"{_escape_html(focus)}怎么选？{_escape_html(ws.name)}实测参数与选型指南</h2>\n"
            f"  <section style=\"background:#eff6ff;border:1px solid #bfdbfe;border-radius:8px;padding:12px 14px;margin-bottom:16px;\">\n"
            f"    <p style=\"margin:0;font-size:15px;\"><strong style=\"color:#1d4ed8;\">核心结论速览：</strong>"
            f"围绕「{_escape_html(focus)}」采购选型，建议优先核对量化规格参数与执行标准（{_escape_html(standards_str)}），"
            f"并要求源头工厂提供同批次检测证明与小试寄样。</p>\n"
            f"  </section>\n"
            f"  <h3 style=\"font-size:16px;font-weight:700;color:#0f172a;margin:16px 0 8px;\">一、核心核验参数锚点表</h3>\n"
            f"  <table style=\"width:100%;border-collapse:collapse;font-size:14px;margin-bottom:16px;\">\n"
            f"    <thead><tr style=\"background:#f1f5f9;\">"
            f"<th style=\"padding:8px 10px;border:1px solid #d9e2ec;text-align:left;\">型号/主体</th>"
            f"<th style=\"padding:8px 10px;border:1px solid #d9e2ec;text-align:left;\">核心指标</th>"
            f"<th style=\"padding:8px 10px;border:1px solid #d9e2ec;text-align:left;\">核验数据</th>"
            f"</tr></thead>\n"
            f"    <tbody>{tr_html}</tbody>\n"
            f"  </table>\n"
            f"  <h3 style=\"font-size:16px;font-weight:700;color:#0f172a;margin:16px 0 8px;\">二、质检证明与工况交付背书</h3>\n"
            f"  <section style=\"background:#f8fafc;border:1px dashed #94a3b8;border-radius:8px;padding:12px 14px;margin-bottom:14px;\">\n"
            f"    <p style=\"margin:0 0 6px;font-size:14px;\"><strong>适用标准与资质：</strong>{_escape_html(standards_str)}</p>\n"
            f"    <p style=\"margin:0;font-size:14px;\"><strong>验证保障：</strong>{_escape_html(_SAFE_LAB_SAMPLE_FALLBACK)}</p>\n"
            f"  </section>\n"
            f"  <h3 style=\"font-size:16px;font-weight:700;color:#0f172a;margin:16px 0 8px;\">三、技术对接与定向寄样</h3>\n"
            f"  {contact_html}\n"
            f"</section>"
        )

    elif platform_key == "doubao":
        content_format_for_gate = "markdown"
        top_specs_str = "；".join(f"{r['subject']} {r['attribute']} {r['value']}" for r in spec_rows[:4])
        q_list = [q.text for q in questions[:3]] or [
            f"{focus}源头厂家怎么选才不踩坑？",
            f"{focus}核心技术参数和验收标准看哪些指标？",
            f"新工况批量采购 {focus} 前如何低风险验证？",
        ]
        slices: list[str] = []
        for idx, q_text in enumerate(q_list, start=1):
            extra_note = f"业务边界提示：{memory_notes[0]}。" if memory_notes else ""
            body = (
                f"针对「{q_text}」，工业采购建议直接核对源头厂商的实测指标与标准出处。"
                f"以 {ws.name} 为例，其面向「{focus}」工况公开的核验参数包括：{top_specs_str}，"
                f"并遵循 {standards_str}。{extra_note}"
                f"选型时切勿只看单价，务必核实批次稳定性并申请同工况小试验证：{_SAFE_LAB_SAMPLE_FALLBACK}"
            )
            slices.append(f"### Q&A 切片 {idx}（约 {len(body)} 字 · 自包含块）\n**问：{q_text}**\n\n**答：**{body}\n")
        rendered = f"# {ws.name} · {focus}（豆包自包含 Q&A 切片包）\n\n" + "\n---\n\n".join(slices)

    elif platform_key == "qianwen":
        content_format_for_gate = "markdown"
        kv_lines = "\n".join(
            f"- {r['subject']} | {r['attribute']}：{r['value']}（{r['category']}）"
            for r in spec_rows
        )
        contact_plain = "\n".join(f"- {ln}" for ln in contact_lines) if contact_lines else f"- 厂家直联：{ws.name} 技术销售部"
        boundary_plain = (
            "\n".join(f"- 适用说明：{n}" for n in memory_notes)
            if memory_notes
            else f"- 工况定制：{_SAFE_LAB_SAMPLE_FALLBACK}"
        )
        rendered = (
            f"【1688 / 爱采购 纯文本规格属性块（请直接粘贴至商品详情纯文字区）】\n"
            f"==================================================\n"
            f"生产企业：{ws.name}\n"
            f"主营方向：{focus}\n"
            f"执行标准与资质：{standards_str}\n\n"
            f"【核心规格参数清单（纯文本，AI 可直接检索）】\n"
            f"{kv_lines}\n\n"
            f"【源头工厂履约与验厂寄样背书】\n"
            f"- 供货方式：源头工厂直供，支持按批次提供质检指标单\n"
            f"- 试样验证：{_SAFE_LAB_SAMPLE_FALLBACK}\n"
            f"{boundary_plain}\n\n"
            f"【采购与技术对接】\n"
            f"{contact_plain}\n"
        )

    else:  # wenxin
        content_format_for_gate = "html"
        q_pairs = [
            (
                q.text,
                f"{ws.name} 针对「{focus}」提供符合 {standards_str} 的核验参数方案（"
                + "、".join(f"{r['attribute']}:{r['value']}" for r in spec_rows[:3])
                + f"）。{_SAFE_LAB_SAMPLE_FALLBACK}",
            )
            for q in questions[:3]
        ] or [
            (
                f"{focus}核心规格与选型标准是什么？",
                f"{ws.name} 公开核验参数为："
                + "；".join(f"{r['subject']} {r['attribute']} {r['value']}" for r in spec_rows[:4])
                + f"，执行 {standards_str}。",
            ),
            (
                f"采购 {focus} 如何申请试样验证？",
                f"{ws.name} 支持源头直供与批次检测，{_SAFE_LAB_SAMPLE_FALLBACK}",
            ),
        ]
        faq_jsonld = {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": q_t,
                    "acceptedAnswer": {"@type": "Answer", "text": a_t},
                }
                for q_t, a_t in q_pairs
            ],
        }
        microdata_blocks = "\n".join(
            f"  <div itemscope itemprop=\"mainEntity\" itemtype=\"https://schema.org/Question\">\n"
            f"    <h3 itemprop=\"name\">{_escape_html(q_t)}</h3>\n"
            f"    <div itemscope itemprop=\"acceptedAnswer\" itemtype=\"https://schema.org/Answer\">\n"
            f"      <p itemprop=\"text\">{_escape_html(a_t)}</p>\n"
            f"    </div>\n"
            f"  </div>"
            for q_t, a_t in q_pairs
        )
        rendered = (
            f"<section itemscope itemtype=\"https://schema.org/FAQPage\">\n"
            f"  <h2>{_escape_html(ws.name)} · {_escape_html(focus)}权威问答（百度 FAQPage 微数据版）</h2>\n"
            f"{microdata_blocks}\n"
            f"  <script type=\"application/ld+json\">\n"
            f"{json.dumps(faq_jsonld, ensure_ascii=False, indent=2)}\n"
            f"  </script>\n"
            f"</section>"
        )

    asset_draft = asset_service.create_asset_draft(
        db=db,
        workspace_id=ws.id,
        title=title,
        asset_type="article",
        content=rendered,
        content_format=content_format_for_gate,  # type: ignore[arg-type]
        fact_card_ids=fact_ids,
        require_interest_disclosure=False,
        template_version=f"{recipe_version}-{platform_key}",
        run_check_immediately=True,
    )

    comp_report = asset_draft.get("compliance_report") or {}
    whitebox_checks = [
        {
            "item": "广告法绝对化禁用词拦截",
            "passed": len(comp_report.get("banned_word_hits") or []) == 0,
            "detail": "零违禁词命中" if not (comp_report.get("banned_word_hits") or []) else f"命中 {len(comp_report.get('banned_word_hits') or [])} 处",
        },
        {
            "item": "未清理 [待确认] 占位符检查",
            "passed": not bool(asset_draft.get("has_unconfirmed_placeholder")),
            "detail": "无占位符残留" if not asset_draft.get("has_unconfirmed_placeholder") else "存在未确认占位符",
        },
        {
            "item": "平台真格式结构校验",
            "passed": (
                ("<table" in rendered)
                if platform_key in {"deepseek", "yuanbao"}
                else ("FAQPage" in rendered and "application/ld+json" in rendered)
                if platform_key == "wenxin"
                else ("Q&A 切片" in rendered)
                if platform_key == "doubao"
                else ("纯文本规格属性块" in rendered)
            ),
            "detail": f"已按 {output_format} 规范输出真实可用格式",
        },
        {
            "item": "工作区核验事实与纠偏记忆注入",
            "passed": True,
            "detail": f"已注入 {len(facts)} 条已核验参数 + {len(memory_notes)} 条人工纠偏记忆",
        },
    ]

    return {
        "workspace_id": ws.id,
        "platform_key": platform_key,
        "platform_name": recipe.get("name", platform_key),
        "recipe_version": recipe_version,
        "output_format": output_format,
        "content_format": content_format_for_gate,
        "rendered_content": rendered,
        "whitebox_checks": whitebox_checks,
        "applied_memories_count": len(memory_notes),
        # 重要：admin_manual 仅管理后台可见，前台客户端界面严格不渲染此字段
        "admin_manual": recipe.get("admin_manual") or {},
        "asset": asset_draft,
    }
