"""工作区同行自定义对比维度列与单元格读写服务。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.db.models import Entity

from app.services.workspace_service import get_workspace
from app.services.workspace_competitor_ops import get_competitor_matrix


def update_competitor_dimensions(
    db: Session,
    workspace_id: str,
    dimensions: list[dict[str, str]],
) -> dict[str, Any]:
    """自由增、删、改、排序指定企业的同行对比维度列（持久化至 whitelabel_config）。"""
    ws = get_workspace(db, workspace_id)
    cleaned: list[dict[str, str]] = []
    seen_keys: set[str] = set()
    for idx, d in enumerate(dimensions):
        label = str(d.get("label") or "").strip()
        if not label:
            continue
        key = str(d.get("key") or f"dim_{idx + 1}").strip()
        if not key or key in seen_keys:
            key = f"dim_{idx + 1}"
        seen_keys.add(key)
        cleaned.append({"key": key, "label": label})

    if not cleaned:
        raise AppError(ErrorCode.BAD_REQUEST, "至少保留 1 个同行对比指标列")

    cfg = dict(ws.whitelabel_config or {})
    cfg["competitor_dimensions"] = cleaned
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return get_competitor_matrix(db, workspace_id)


def update_entity_matrix_values(
    db: Session,
    workspace_id: str,
    entity_id: str,
    *,
    dimension_values: dict[str, str] | None = None,
    auto_extract: bool = False,
    target_url: str | None = None,
    fetcher: Any = None,
) -> dict[str, Any]:
    """在线修订任意同行/我方在对比指标上的内容，或自动爬取同行网页按当前列定义抽取填充。"""
    import re
    from app.providers.crawl.website_auditor import extract_competitor_page_markdown

    ws = get_workspace(db, workspace_id)
    ent = db.scalar(
        select(Entity).where(Entity.workspace_id == workspace_id, Entity.id == entity_id)
    )
    if ent is None:
        raise AppError(ErrorCode.NOT_FOUND, f"未找到实体：{entity_id}")

    anchors = dict(ent.anchors or {})
    dim_vals = dict(anchors.get("dimension_values") or {})

    if dimension_values:
        for k, v in dimension_values.items():
            dim_vals[str(k).strip()] = str(v).strip()

    extracted_meta: dict[str, Any] | None = None
    if auto_extract:
        url = (target_url or (ent.domains[0] if ent.domains else "")).strip()
        if not url:
            raise AppError(ErrorCode.BAD_REQUEST, "该实体尚未配置官网/参考网址，请先填写网址后再自动提取")
        crawled = extract_competitor_page_markdown(url, fetcher=fetcher)
        md_text = str(crawled.get("markdown") or "")
        extracted_meta = {
            "url": crawled.get("url"),
            "title": crawled.get("title"),
            "word_count": crawled.get("word_count", 0),
            "engine": crawled.get("engine"),
        }
        # 基于抓取到的纯文本按常见维度关键词启发式抽取
        cfg = dict(ws.whitelabel_config or {})
        dims = cfg.get("competitor_dimensions") or _get_default_competitor_dimensions(ws.industry_pack)
        for d in dims:
            k = d["key"]
            if dimension_values and k in dimension_values:
                continue
            label = d["label"]
            if any(w in label for w in ("性质", "源头", "工厂", "贸易")):
                if any(w in md_text for w in ("源头工厂", "生产厂家", "自有工厂", "制造基地", "生产基地")):
                    dim_vals[k] = "宣称源头生产厂家"
                elif any(w in md_text for w in ("贸易", "代理", "经销")):
                    dim_vals[k] = "贸易/经销型"
                else:
                    dim_vals[k] = "网页未明确注明厂家性质"
            elif any(w in label for w in ("参数", "规格", "指标")):
                nums = re.findall(r"\d+(?:\.\d+)?\s*(?:mm|μm|um|℃|MPa|kg|t|目|%|rpm|kW|V|Hz)", md_text, re.I)
                dim_vals[k] = f"公开 {len(nums)} 处具体数值指标" if nums else "未见纯文字规格参数表"
            elif any(w in label for w in ("认证", "资质", "检测", "专利")):
                certs = re.findall(r"(?:ISO\s*\d+|CE|RoHS|UL|SC|高新技术企业|专精特新|专利)", md_text, re.I)
                uniq = list(dict.fromkeys(certs))[:4]
                dim_vals[k] = "、".join(uniq) if uniq else "未检出明确认证标识"
            elif any(w in label for w in ("现货", "交期", "仓储", "发货")):
                m = re.search(r"([^。；;\n]{0,16}(?:现货|发货|交期|仓库)[^。；;\n]{0,18})", md_text)
                dim_vals[k] = m.group(1).strip() if m else "未写明现货/交期承诺"
            elif any(w in label for w in ("寄样", "小试", "样品", "售后", "质保")):
                m = re.search(r"([^。；;\n]{0,16}(?:寄样|样品|小试|质保|售后)[^。；;\n]{0,18})", md_text)
                dim_vals[k] = m.group(1).strip() if m else "未写明寄样/质保政策"
            else:
                dim_vals.setdefault(k, f"已抓取 {crawled.get('word_count', 0)} 字待人工核对")
        anchors["crawl_summary"] = extracted_meta

    anchors["dimension_values"] = dim_vals
    ent.anchors = anchors
    db.commit()
    db.refresh(ent)
    return {
        "entity_id": ent.id,
        "name": ent.name,
        "dimension_values": dim_vals,
        "extracted_meta": extracted_meta,
    }


def get_question_competitor_comparison(
    db: Session,
    workspace_id: str,
    question_id: str,
) -> dict[str, Any]:
    """按采购问题查询各 AI 通道的最新推荐对比：我方排名、被推荐同行、原话片段及引用网址（阶段三 3.4）。"""
    from app.db.models import (
        AnswerRecord,
        Channel,
        Citation,
        MonitoringRun,
        Question,
    )
    from app.judges.entity_judge import judge_entities_in_answer

    ws = get_workspace(db, workspace_id)
    question = db.scalar(
        select(Question).where(Question.workspace_id == workspace_id, Question.id == question_id)
    )
    if question is None:
        raise AppError(ErrorCode.RESOURCE_NOT_FOUND, f"未找到采购问题：{question_id}", http_status=404)

    entities = list(db.scalars(select(Entity).where(Entity.workspace_id == workspace_id)).all())
    self_ids = {e.id for e in entities if e.role == EntityRole.SELF}
    comp_ents = [e for e in entities if e.role == EntityRole.COMPETITOR]
    ent_dicts = [
        {
            "id": e.id,
            "name": e.name,
            "aliases": list(e.aliases or []),
            "negative_aliases": list(e.negative_aliases or []),
        }
        for e in entities
    ]

    rows = db.execute(
        select(AnswerRecord, MonitoringRun, Channel)
        .join(MonitoringRun, AnswerRecord.run_id == MonitoringRun.id)
        .join(Channel, MonitoringRun.channel_id == Channel.id)
        .where(
            AnswerRecord.workspace_id == workspace_id,
            AnswerRecord.question_id == question_id,
            AnswerRecord.is_valid.is_(True),
        )
        .order_by(AnswerRecord.created_at.desc())
    ).all()

    latest_by_channel: dict[str, tuple[AnswerRecord, MonitoringRun, Channel]] = {}
    for ar, run, ch in rows:
        params = ch.params_json or {}
        ck = str(params.get("channel_key") or ch.provider)
        if ck not in latest_by_channel:
            latest_by_channel[ck] = (ar, run, ch)

    channel_results: list[dict[str, Any]] = []
    for ck, (ar, _run, ch) in latest_by_channel.items():
        params = ch.params_json or {}
        cname = str(params.get("name") or f"{ch.provider}/{ch.model_id}")
        answer_text = ar.answer_text or ""

        # 提取我方与同行推荐判定
        self_rank: int | None = None
        self_mentioned = False
        self_recommended = False
        if self_ids and ent_dicts:
            judgments = judge_entities_in_answer(answer_text, ent_dicts)
            for j in judgments:
                if j.entity_id in self_ids:
                    self_mentioned = self_mentioned or bool(j.is_mentioned)
                    self_recommended = self_recommended or bool(j.is_recommended)
                    if j.rank_position is not None and (self_rank is None or j.rank_position < self_rank):
                        self_rank = j.rank_position

        recommended_comps: list[str] = []
        for comp in comp_ents:
            terms = [comp.name, *(comp.aliases or [])]
            if any(t and t.lower() in answer_text.lower() for t in terms):
                recommended_comps.append(comp.name)

        cits = list(db.scalars(select(Citation).where(Citation.answer_record_id == ar.id)).all())
        cit_list = [
            {"domain": c.domain, "url": c.normalized_url or c.raw_url}
            for c in cits[:6]
        ]

        channel_results.append(
            {
                "channel_key": ck,
                "channel_name": cname,
                "answer_record_id": ar.id,
                "created_at": ar.created_at.isoformat() if ar.created_at else None,
                "self_mentioned": self_mentioned,
                "self_recommended": self_recommended,
                "self_rank": self_rank,
                "recommended_competitors": recommended_comps,
                "answer_excerpt": answer_text[:450],
                "citations": cit_list,
            }
        )

    return {
        "workspace_id": workspace_id,
        "workspace_name": ws.name,
        "question_id": question.id,
        "question_text": question.text,
        "channels": channel_results,
    }
