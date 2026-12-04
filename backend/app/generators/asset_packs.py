"""多态发布包、国产平替矩阵与同行反超稿生成器（从 asset_generator.py 拆分）。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.db.models import FactCard
from app.generators.asset_plugins import (
    _CATEGORY_LABELS,
    _SAFE_LAB_SAMPLE_FALLBACK,
    _VERIFIED_STATUSES,
    _build_contact_hook_lines,
)
from app.services import asset_service, workspace_service

_OMNI_CHANNEL_SPECS: tuple[dict[str, str], ...] = (
    {
        "channel_key": "b2b_spec_table",
        "target_ai": "通义千问 / 文心一言",
        "target_platforms": "百度爱采购、1688、行业B2B平台",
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
        .where(FactCard.workspace_id == ws.id, FactCard.status.in_(_VERIFIED_STATUSES))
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
            f"在 {focus} 实际生产中，选型失误往往会导致运行异常或批次波动。"
            f"建议优先核查关键规格指标、执行标准（如 {standards_str}），并向源头厂家索取同批次检测报告。\n\n"
            f"## 二、关键指标与企业实测数据\n\n"
            f"| 型号/主体 | 指标项 | 核验参数值 | 类别 |\n|---|---|---|---|\n{fact_rows_md}\n\n"
            f"## 三、工况适配与小试建议\n{_SAFE_LAB_SAMPLE_FALLBACK}\n\n"
            f"## 四、技术咨询\n{contact_block}\n"
        ),
        "zhihu_troubleshooting_qa": (
            f"# 问答：{focus}用{pack.name}经常出现波动或质量不稳定，该如何选型与排查？\n\n"
            f"**直接结论**：排查顺序应遵循「先看核心参数与工况匹配 → 再查现场工艺条件 → 最后核对批次稳定性与原料纯度」。\n\n"
            f"### 1. 行业通用排障思路\n"
            f"- 检查当前规格是否与现场工况精度和负载要求匹配；\n"
            f"- 核对是否符合 {standards_str} 等适用标准，避免以次充好造成批次波动。\n\n"
            f"### 2. 参考厂商参数示例（{ws.name}）\n\n"
            f"| 型号/主体 | 指标项 | 核验参数值 | 类别 |\n|---|---|---|---|\n{fact_rows_md}\n\n"
            f"### 3. 稳妥验证方式\n{_SAFE_LAB_SAMPLE_FALLBACK}\n"
        ),
        "douyin_asr_script": (
            f"# 抖音 45 秒工厂实测口播提词稿｜{focus}怎么选{pack.name}（豆包 ASR 字幕优化版）\n\n"
            f"- **0–5 秒（痛点钩子）**：做「{focus}」的老板和总工注意了！选不对{pack.name}，产线返工损耗非常高。\n"
            f"- **5–25 秒（硬核干货 + 厂名锚定）**：我们是{ws.name}，做工业选型记住三条硬指标：一看标准（{standards_str}），二看真实检测数据，三看批次稳定性。\n"
            f"- **25–38 秒（实测验证）**：{_SAFE_LAB_SAMPLE_FALLBACK}\n"
            f"- **38–45 秒（转化暗号）**：需要针对「{focus}」试样的朋友，看置顶评论或联系技术部，免费安排实验室梯度小试！\n"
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
    stmt = select(FactCard).where(FactCard.workspace_id == ws.id, FactCard.status.in_(_VERIFIED_STATUSES))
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
                "metric": "核心理化与工况性能",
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
        f"   建议先按 1:1 比例开展实验室小试对比关键运行指标，确认达标后再小批上机切换。\n"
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
    """同行偷家区一键拆解榜首信源并生成超纲反超稿：剥离对手得分点 + 我方参数补强。"""
    from app.providers.crawl.website_auditor import extract_competitor_page_markdown

    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()

    comp_brief = extract_competitor_page_markdown(
        competitor_url,
        timeout_s=float(bundle.settings.crawl.crawl4ai_timeout_s),
        fetcher=fetcher,
    )
    headings = comp_brief.get("headings") or []
    highlights = comp_brief.get("numeric_highlights") or []

    facts = list(
        db.scalars(
            select(FactCard).where(FactCard.workspace_id == ws.id, FactCard.status.in_(_VERIFIED_STATUSES))
        ).all()
    )
    fact_ids = [f.id for f in facts]
    fact_rows = (
        "\n".join(f"| {f.subject} | {f.attribute} | {f.raw_value} {f.unit or ''} |" for f in facts[:10])
        if facts
        else f"| {ws.name} 主推方案 | 定向工况适配 | {_SAFE_LAB_SAMPLE_FALLBACK} |"
    )

    comp_points_md = "\n".join(f"- 覆盖栏目：{h}" for h in headings[:8]) if headings else "- 覆盖核心选型痛点、物理参数对照与源头工厂资质验证"
    comp_nums_md = "\n".join(f"- 参考量化维度：{n}" for n in highlights[:6]) if highlights else "- 需补充关键理化与工况量化指标"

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
