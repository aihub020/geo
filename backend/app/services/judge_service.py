"""批次判定编排服务（实体识别、幻觉排雷、URL 归因、版本化入库与三率防倒挂阻断）。

严格遵循 AGENTS.md 与 docs/SPEC.md 3.5 / 4.3 节：
1. 强制 workspace_id 多租户隔离；
2. 判定结果按 (answer_record_id, entity_id, judge_version) 版本化写入 answer_mentions，严禁覆盖历史版本；
3. 幻觉比对仅认 status in ('verified', 'client_signed') 且未过期的事实卡；
4. 若第二级三率防倒挂断言触发，置批次状态为 judge_bug_blocked 并阻断进入报表。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_config_bundle, load_yaml_dict
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    ActionLog,
    AnswerMention,
    AnswerRecord,
    Citation,
    Entity,
    EntityRole,
    FactCard,
    FactCardStatus,
    MentionStance,
    MonitoringRun,
    MonitoringRunStatus,
    Question,
)
from app.judges.entity_judge import (
    discover_untracked_competitors,
    judge_entities_in_answer,
)
from app.judges.hallucination_judge import check_claims_against_fact_cards
from app.judges.url_matcher import match_citation_attribution
from app.metrics.visibility import compute_emr_rates
from app.services import citation_content_service, run_service, workspace_service


def load_judge_prompt_config() -> dict[str, Any]:
    """读取 prompts/entity_and_stance_judge.yaml 版本化判定配置。"""
    prompt_path = REPO_ROOT / "backend" / "app" / "prompts" / "entity_and_stance_judge.yaml"
    return load_yaml_dict(prompt_path)


def judge_monitoring_run(
    db: Session,
    run_id: str,
    *,
    workspace_id: str | None = None,
    judge_version_override: str | None = None,
    enable_citation_fetch: bool = True,
    citation_fetcher: Any | None = None,
) -> dict[str, Any]:
    """对指定采集批次执行全量实体识别、幻觉排雷与 URL 归因判定。"""
    run = db.get(MonitoringRun, run_id)
    if run is None or (workspace_id is not None and run.workspace_id != workspace_id):
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"未找到采集批次 '{run_id}'",
            http_status=404,
        )

    ws = workspace_service.get_workspace(db, run.workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]
    prompt_cfg = load_judge_prompt_config()
    judge_version = (judge_version_override or str(prompt_cfg.get("version") or "v1.0.0")).strip()
    judge_rules = prompt_cfg.get("rules") or {}

    entities = list(
        db.scalars(select(Entity).where(Entity.workspace_id == ws.id)).all()
    )
    entity_dicts = [
        {
            "id": e.id,
            "name": e.name,
            "role": e.role.value,
            "aliases": list(e.aliases or []),
            "negative_aliases": list(e.negative_aliases or []),
            "domains": list(e.domains or []),
            "anchors": dict(e.anchors or {}),
        }
        for e in entities
    ]
    self_entity_ids = {e.id for e in entities if e.role == EntityRole.SELF}

    # 仅加载已核验且未过期的权威事实卡
    today = date.today()
    raw_facts = list(
        db.scalars(
            select(FactCard).where(
                FactCard.workspace_id == ws.id,
                FactCard.status.in_([FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED]),
            )
        ).all()
    )
    fact_dicts = [
        {
            "id": fc.id,
            "category": fc.category,
            "subject": fc.subject,
            "attribute": fc.attribute,
            "raw_value": fc.raw_value,
            "unit": fc.unit,
            "normalized_value": fc.normalized_value,
            "normalized_unit": fc.normalized_unit,
            "status": fc.status.value,
            "expires_at": fc.expires_at,
        }
        for fc in raw_facts
        if fc.expires_at is None or fc.expires_at >= today
    ]

    action_logs = list(
        db.scalars(select(ActionLog).where(ActionLog.workspace_id == ws.id)).all()
    )
    action_dicts = [{"id": a.id, "published_url": a.published_url} for a in action_logs]

    records = list(
        db.scalars(
            select(AnswerRecord)
            .where(
                AnswerRecord.run_id == run.id,
                AnswerRecord.workspace_id == ws.id,
            )
            .order_by(AnswerRecord.created_at.asc())
        ).all()
    )

    url_rules = run_service._load_url_norm_rules()
    record_ids = [r.id for r in records]
    cites_by_rec: dict[str, list[Citation]] = {rid: [] for rid in record_ids}
    if record_ids:
        for cite in db.scalars(
            select(Citation).where(
                Citation.workspace_id == ws.id,
                Citation.answer_record_id.in_(record_ids),
            )
        ).all():
            cites_by_rec.setdefault(cite.answer_record_id, []).append(cite)

    # 查询该版本已有的判定记录，避免重复覆盖历史数据
    existing_mentions: dict[tuple[str, str], AnswerMention] = {}
    if record_ids:
        for am in db.scalars(
            select(AnswerMention).where(
                AnswerMention.workspace_id == ws.id,
                AnswerMention.answer_record_id.in_(record_ids),
                AnswerMention.judge_version == judge_version,
            )
        ).all():
            existing_mentions[(am.answer_record_id, am.entity_id)] = am

    created_mentions = 0
    conflict_total = 0
    negative_total = 0
    emr_samples: list[dict[str, Any]] = []
    discovered_map: dict[str, dict[str, Any]] = {}
    fetch_cache: dict[str, dict[str, Any]] = {}
    citation_attr_stats = {"total": 0, "domain_matched": 0, "content_matched": 0, "unfetched": 0, "unmatched": 0}
    citation_attr_details: list[dict[str, Any]] = []

    for rec in records:
        rec_cites = cites_by_rec.get(rec.id, [])
        has_self_citation = False
        for cite in rec_cites:
            # 抓取引用网页正文并存档至 source_documents，用于公共平台内容级归因
            fetched = citation_content_service.fetch_and_archive_citation(
                db,
                ws.id,
                cite.final_url or cite.raw_url,
                enable_network=enable_citation_fetch,
                cache=fetch_cache,
                fetcher=citation_fetcher,
            )
            if fetched.get("final_url"):
                cite.final_url = str(fetched["final_url"])

            attr_info = match_citation_attribution(
                raw_url=cite.raw_url,
                entities=entity_dicts,
                action_logs=action_dicts,
                pack=pack,
                url_rules=url_rules,
                final_url=cite.final_url,
                wechat_fingerprint=cite.wechat_fingerprint,
                page_title=str(fetched.get("title") or ""),
                page_text=str(fetched.get("text") or ""),
                fetch_status=str(fetched.get("fetch_status") or "unfetched"),
            )
            cite.normalized_url = attr_info["normalized_url"]
            cite.domain = attr_info["domain"]
            cite.platform_type = attr_info["platform_type"]
            cite.matched_entity_id = attr_info["matched_entity_id"]
            cite.matched_action_log_id = attr_info["matched_action_log_id"]

            citation_attr_stats["total"] += 1
            method = str(attr_info.get("attribution_method") or "unmatched")
            if method == "domain":
                citation_attr_stats["domain_matched"] += 1
            elif method == "content_match":
                citation_attr_stats["content_matched"] += 1
            elif method == "unfetched":
                citation_attr_stats["unfetched"] += 1
            else:
                citation_attr_stats["unmatched"] += 1

            citation_attr_details.append(
                {
                    "citation_id": cite.id,
                    "raw_url": cite.raw_url,
                    "final_url": cite.final_url,
                    "domain": cite.domain,
                    "platform_type": cite.platform_type,
                    "fetch_status": fetched.get("fetch_status"),
                    "fetch_reason": fetched.get("reason"),
                    "source_doc_id": fetched.get("source_doc_id"),
                    "attribution_method": method,
                    "matched_entity_id": cite.matched_entity_id,
                    "matched_term": attr_info.get("matched_term"),
                }
            )
            if attr_info["matched_entity_id"] in self_entity_ids or attr_info["matched_action_log_id"]:
                has_self_citation = True

        judgments = judge_entities_in_answer(
            answer_text=rec.answer_text,
            entities=entity_dicts,
            fuzzy_threshold=bundle.settings.judge.entity_fuzzy_threshold,
            judge_rules=judge_rules,
        )

        # 提取排在我方之前的陌生同行作为候选监控竞品
        self_ranks_in_rec = [
            j.rank_position
            for j in judgments
            if j.entity_id in self_entity_ids and j.is_mentioned and j.rank_position is not None
        ]
        self_best_rank = min(self_ranks_in_rec) if self_ranks_in_rec else None
        for cand in discover_untracked_competitors(rec.answer_text, entity_dicts):
            c_rank = int(cand["rank_position"])
            if self_best_rank is None or c_rank < self_best_rank:
                c_name = str(cand["candidate_name"])
                prev_entry = discovered_map.get(c_name)
                if prev_entry is None:
                    discovered_map[c_name] = {
                        "candidate_name": c_name,
                        "best_rank": c_rank,
                        "appearances": 1,
                    }
                else:
                    prev_entry["best_rank"] = min(int(prev_entry["best_rank"]), c_rank)
                    prev_entry["appearances"] = int(prev_entry["appearances"]) + 1

        entity_by_id = {e["id"]: e for e in entity_dicts}

        # 仅当实体被提及或需要做事实核验时抽取参数声明（按实体归属切分防跨厂串味）
        self_mentioned = False
        self_recommended = False
        self_stance = "neutral"

        for j in judgments:
            existing = existing_mentions.get((rec.id, j.entity_id))
            if existing is not None:
                mention_obj = existing
            else:
                claim_checks: list[dict[str, Any]] = []
                if j.is_mentioned and j.entity_id in self_entity_ids:
                    claim_checks = check_claims_against_fact_cards(
                        answer_text=rec.answer_text,
                        fact_cards=fact_dicts,
                        pack=pack,
                        default_tolerance=bundle.settings.judge.numeric_tolerance,
                        today=today,
                        target_entity=entity_by_id.get(j.entity_id),
                        all_entities=entity_dicts,
                    )

                mention_obj = AnswerMention(
                    workspace_id=ws.id,
                    answer_record_id=rec.id,
                    entity_id=j.entity_id,
                    is_mentioned=j.is_mentioned,
                    rank_position=j.rank_position,
                    is_recommended=j.is_recommended,
                    stance=MentionStance(j.stance),
                    claim_checks=claim_checks,
                    judge_version=judge_version,
                )
                db.add(mention_obj)
                created_mentions += 1

            conflict_total += sum(
                1 for ck in (mention_obj.claim_checks or []) if ck.get("result") == "conflict"
            )
            if mention_obj.is_mentioned and mention_obj.stance == MentionStance.NEGATIVE:
                negative_total += 1

            if j.entity_id in self_entity_ids and mention_obj.is_mentioned:
                self_mentioned = True
                if mention_obj.is_recommended:
                    self_recommended = True
                if mention_obj.stance == MentionStance.NEGATIVE:
                    self_stance = "negative"
                elif mention_obj.stance == MentionStance.POSITIVE and self_stance != "negative":
                    self_stance = "positive"

        if rec.is_valid and run.status != MonitoringRunStatus.SUSPECTED_OUTAGE:
            emr_samples.append(
                {
                    "is_mentioned": self_mentioned,
                    "has_self_citation": has_self_citation,
                    "is_recommended": self_recommended,
                    "stance": self_stance,
                }
            )

    # 第二级三率防倒挂硬断言
    try:
        self_emr = compute_emr_rates(emr_samples)
    except ValueError as exc:
        run.status = MonitoringRunStatus.JUDGE_BUG_BLOCKED
        db.commit()
        raise AppError(
            code=ErrorCode.JUDGE_INVERSION_BLOCKED,
            message=f"判定器触发三率倒挂保护，批次已阻断（judge_bug_blocked）：{exc}",
            http_status=500,
        ) from exc

    discovered_competitors = sorted(
        discovered_map.values(),
        key=lambda item: (-int(item["appearances"]), int(item["best_rank"])),
    )

    db.commit()
    return {
        "run_id": run.id,
        "workspace_id": ws.id,
        "judge_version": judge_version,
        "judged_records": len(records),
        "mention_rows_created": created_mentions,
        "self_metrics": self_emr,
        "conflict_count": conflict_total,
        "negative_count": negative_total,
        "discovered_competitors": discovered_competitors,
        "citation_attribution_summary": citation_attr_stats,
        "citation_attributions": citation_attr_details,
    }


def list_workspace_hallucinations(
    db: Session,
    workspace_id: str,
    run_id: str | None = None,
) -> list[dict[str, Any]]:
    """汇总当前工作区的 AI 幻觉冲突与负面风险，并直达疑似误导信源 URL 清单。"""
    workspace_service.get_workspace(db, workspace_id)
    stmt = (
        select(AnswerMention, AnswerRecord, Entity, Question)
        .join(AnswerRecord, AnswerMention.answer_record_id == AnswerRecord.id)
        .join(Entity, AnswerMention.entity_id == Entity.id)
        .join(Question, AnswerRecord.question_id == Question.id)
        .where(
            AnswerMention.workspace_id == workspace_id,
            AnswerRecord.workspace_id == workspace_id,
        )
        .order_by(AnswerMention.created_at.desc())
    )
    if run_id:
        stmt = stmt.where(AnswerRecord.run_id == run_id)

    rows = db.execute(stmt).all()
    risk_rows: list[tuple[AnswerMention, AnswerRecord, Entity, Question, list[dict[str, Any]]]] = []
    rec_ids: list[str] = []

    for mention, rec, ent, q in rows:
        conflicts = [ck for ck in (mention.claim_checks or []) if ck.get("result") == "conflict"]
        is_negative = mention.is_mentioned and mention.stance == MentionStance.NEGATIVE
        if conflicts or is_negative:
            risk_rows.append((mention, rec, ent, q, conflicts))
            rec_ids.append(rec.id)

    cites_by_rec: dict[str, list[dict[str, Any]]] = {rid: [] for rid in rec_ids}
    if rec_ids:
        for cite in db.scalars(
            select(Citation).where(
                Citation.workspace_id == workspace_id,
                Citation.answer_record_id.in_(rec_ids),
            )
        ).all():
            cites_by_rec.setdefault(cite.answer_record_id, []).append(
                {
                    "raw_url": cite.raw_url,
                    "normalized_url": cite.normalized_url,
                    "domain": cite.domain,
                    "platform_type": cite.platform_type or "other",
                }
            )

    items: list[dict[str, Any]] = []
    for mention, rec, ent, q, conflicts in risk_rows:
        is_negative = mention.is_mentioned and mention.stance == MentionStance.NEGATIVE
        items.append(
            {
                "mention_id": mention.id,
                "run_id": rec.run_id,
                "answer_record_id": rec.id,
                "question_id": q.id,
                "question_text": q.text,
                "entity_id": ent.id,
                "entity_name": ent.name,
                "entity_role": ent.role.value,
                "judge_version": mention.judge_version,
                "stance": mention.stance.value,
                "has_hallucination": len(conflicts) > 0,
                "has_negative_risk": is_negative,
                "conflicts": conflicts,
                "answer_excerpt": rec.answer_text[:280],
                "suspected_misleading_sources": cites_by_rec.get(rec.id, []),
                "created_at": mention.created_at,
            }
        )
    return items


def append_golden_feedback_sample(
    db: Session,
    workspace_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """工业术语金标纠偏飞轮：将人工纠偏后的误判样本持久化沉淀至回归金标库（jsonl）。"""
    import json
    from datetime import datetime, timezone

    ws = workspace_service.get_workspace(db, workspace_id)
    golden_dir = REPO_ROOT / "data" / "golden_feedback"
    golden_dir.mkdir(parents=True, exist_ok=True)
    out_file = golden_dir / f"{ws.industry_pack}_feedback.jsonl"

    record = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "workspace_id": ws.id,
        "industry_pack": ws.industry_pack,
        "answer_record_id": payload.get("answer_record_id"),
        "entity_name": str(payload.get("entity_name") or "").strip(),
        "answer_excerpt": str(payload.get("answer_excerpt") or "").strip()[:500],
        "expected_mentioned": payload.get("expected_mentioned"),
        "expected_recommended": payload.get("expected_recommended"),
        "expected_rank": payload.get("expected_rank"),
        "expected_stance": payload.get("expected_stance"),
        "correction_note": str(payload.get("correction_note") or "").strip(),
    }
    with out_file.open("a", encoding="utf-8") as fp:
        fp.write(json.dumps(record, ensure_ascii=False) + "\n")

    total_lines = sum(1 for _ in out_file.open("r", encoding="utf-8"))
    return {
        "workspace_id": ws.id,
        "industry_pack": ws.industry_pack,
        "golden_file": str(out_file),
        "total_feedback_samples": total_lines,
        "sample": record,
    }
