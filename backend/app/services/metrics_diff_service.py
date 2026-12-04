"""前后复测科学对比与逐题原话并排对比服务。"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.db.models import (
    ActionLog,
    AnswerMention,
    AnswerRecord,
    Citation,
    Entity,
    EntityRole,
    MonitoringRun,
    Question,
    QuestionSet,
)
from app.metrics.visibility import (
    compute_did_with_bootstrap,
    compute_visibility_metrics,
)
from app.services import action_service, workspace_service
from app.services.metrics_samples import (
    _compute_question_rate_map,
    _extract_run_samples,
    _normalize_utc,
    _pick_representative_answer,
    _pick_target_run,
)

def get_workspace_metrics_diff(
    db: Session,
    workspace_id: str,
    baseline_run_id: str,
    retest_run_id: str,
    *,
    judge_version: str | None = None,
) -> dict[str, Any]:
    """计算基线与复测两批次之间的对照组 DiD 双重差分，并检测通道指纹漂移。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    decay = bundle.settings.visibility.position_decay
    alpha = bundle.settings.sampling.alpha
    boot_iters = bundle.settings.sampling.bootstrap_iters

    base_run = _pick_target_run(db, ws.id, baseline_run_id)
    retest_run = _pick_target_run(db, ws.id, retest_run_id)
    assert base_run is not None and retest_run is not None

    base_versions = sorted(
        {
            str(v).strip()
            for v in db.scalars(
                select(AnswerRecord.returned_model_version).where(
                    AnswerRecord.workspace_id == ws.id,
                    AnswerRecord.run_id == base_run.id,
                    AnswerRecord.is_valid.is_(True),
                    AnswerRecord.returned_model_version.is_not(None),
                )
            ).all()
            if str(v or "").strip()
        }
    )
    retest_versions = sorted(
        {
            str(v).strip()
            for v in db.scalars(
                select(AnswerRecord.returned_model_version).where(
                    AnswerRecord.workspace_id == ws.id,
                    AnswerRecord.run_id == retest_run.id,
                    AnswerRecord.is_valid.is_(True),
                    AnswerRecord.returned_model_version.is_not(None),
                )
            ).all()
            if str(v or "").strip()
        }
    )
    model_version_changed = bool(base_versions and retest_versions and base_versions != retest_versions)

    fingerprint_changed = base_run.channel_fingerprint != retest_run.channel_fingerprint
    baseline_invalidated = fingerprint_changed or model_version_changed
    if fingerprint_changed:
        invalidation_reason = (
            "检测到通道指纹发生变化（模型配置或联网搜索参数已变更），依据合同考核免责条款，本次对比基线已失效，严禁将算法波动误判为优化效果！"
        )
    elif model_version_changed:
        invalidation_reason = (
            f"检测到云端大模型发生静默版本升级（由 {'/'.join(base_versions)} 变更为 {'/'.join(retest_versions)}），"
            "依据合同考核免责条款，本次对比基线已失效，请重建基线！"
        )
    else:
        invalidation_reason = None

    entities = list(db.scalars(select(Entity).where(Entity.workspace_id == ws.id)).all())
    base_ext = _extract_run_samples(db, ws.id, base_run, entities, judge_version=judge_version)
    retest_ext = _extract_run_samples(db, ws.id, retest_run, entities, judge_version=judge_version)

    base_metrics = compute_visibility_metrics(
        base_ext["self_samples"], position_decay=decay, alpha=alpha, bootstrap_iters=boot_iters
    )
    retest_metrics = compute_visibility_metrics(
        retest_ext["self_samples"], position_decay=decay, alpha=alpha, bootstrap_iters=boot_iters
    )

    base_m_map, base_w_map = _compute_question_rate_map(base_ext["self_samples"], position_decay=decay)
    retest_m_map, retest_w_map = _compute_question_rate_map(retest_ext["self_samples"], position_decay=decay)

    qs = db.get(QuestionSet, retest_run.question_set_id) or db.get(QuestionSet, base_run.question_set_id)
    group_map = {
        str(it["question_id"]): str(it.get("group") or "explore")
        for it in (qs.items_snapshot if qs else [])
    }

    common_qids = sorted(set(base_m_map.keys()) & set(retest_m_map.keys()))
    t_deltas_m: list[float] = []
    c_deltas_m: list[float] = []
    t_deltas_w: list[float] = []
    c_deltas_w: list[float] = []

    for qid in common_qids:
        grp = group_map.get(qid, "explore")
        dm = retest_m_map[qid] - base_m_map[qid]
        dw = retest_w_map[qid] - base_w_map[qid]
        if grp == "treatment":
            t_deltas_m.append(dm)
            t_deltas_w.append(dw)
        elif grp == "control":
            c_deltas_m.append(dm)
            c_deltas_w.append(dw)

    did_mention = compute_did_with_bootstrap(t_deltas_m, c_deltas_m, alpha=alpha, iters=boot_iters)
    did_weighted = compute_did_with_bootstrap(t_deltas_w, c_deltas_w, alpha=alpha, iters=boot_iters)

    # 冻结题库与同平台通道一致性硬锁死校验
    base_qs = db.get(QuestionSet, base_run.question_set_id)
    retest_qs = db.get(QuestionSet, retest_run.question_set_id)
    question_set_changed = base_run.question_set_id != retest_run.question_set_id
    question_set_unfrozen = bool((base_qs and not base_qs.is_frozen) or (retest_qs and not retest_qs.is_frozen))
    channel_changed = base_run.channel_id != retest_run.channel_id
    question_set_warning: str | None = None
    comparison_block_reason: str | None = None
    if question_set_changed:
        question_set_warning = (
            f"基线考卷（{base_qs.version_tag if base_qs else base_run.question_set_id[:8]}）与复测考卷"
            f"（{retest_qs.version_tag if retest_qs else retest_run.question_set_id[:8]}）不是同一锁定考卷，"
            "无法直接横向对比，请选用同一锁定考卷的实测批次。"
        )
        comparison_block_reason = question_set_warning
    elif channel_changed:
        comparison_block_reason = (
            "基线与复测使用的不是同一平台通道（channel_id 不一致），"
            "不同 AI 平台无法直接横向对比，请选用同一平台通道的实测批次。"
        )
    elif question_set_unfrozen:
        question_set_warning = "当前考核考卷尚未锁定（未冻结），无法保证前后题目一致，请先锁定考卷后再开展正式对比。"
        comparison_block_reason = question_set_warning
    elif baseline_invalidated:
        comparison_block_reason = invalidation_reason
    comparable = comparison_block_reason is None

    # 95% 置信区间重叠判定：区间重叠时诚实显示「波动在正常误差范围内，暂未见显著变化」
    base_m_ci = base_metrics.get("mention_rate_ci_95") or [0.0, 0.0]
    retest_m_ci = retest_metrics.get("mention_rate_ci_95") or [0.0, 0.0]
    ci_overlap = bool(float(base_m_ci[0]) <= float(retest_m_ci[1]) and float(retest_m_ci[0]) <= float(base_m_ci[1]))
    did_ci = did_mention.get("ci_95") or [0.0, 0.0]
    did_crosses_zero = bool(float(did_ci[0]) <= 0.0 <= float(did_ci[1]))
    if not comparable:
        significance_verdict = "incomparable"
        significance_message = comparison_block_reason or "不满足同考卷同通道条件，无法直接横向对比"
    elif ci_overlap or did_crosses_zero:
        significance_verdict = "not_significant"
        significance_message = "波动在正常误差范围内，暂未见显著变化"
    elif float(retest_metrics.get("mention_rate") or 0.0) >= float(base_metrics.get("mention_rate") or 0.0):
        significance_verdict = "significant_improvement"
        significance_message = "提升超出 95% 置信区间误差范围，变化具有统计显著性"
    else:
        significance_verdict = "significant_decline"
        significance_message = "出现超出 95% 置信区间误差范围的显著下降，建议排查引文掉线或竞品反超"

    # 同一问题前后回答原文并排对比 + 我方高亮词 + 引用命中明细
    self_entities = [e for e in entities if e.role == EntityRole.SELF]
    self_ids = {e.id for e in self_entities}
    highlight_terms: list[str] = []
    seen_terms: set[str] = set()
    for ent in self_entities:
        for raw_term in [ent.name, *(ent.aliases or [])]:
            t = str(raw_term or "").strip()
            if t and t not in seen_terms:
                seen_terms.add(t)
                highlight_terms.append(t)
    highlight_terms.sort(key=len, reverse=True)

    question_comparisons, retest_citation_hits = _build_question_side_by_side_comparisons(
        db=db,
        workspace_id=ws.id,
        base_run=base_run,
        retest_run=retest_run,
        common_qids=common_qids,
        group_map=group_map,
        base_m_map=base_m_map,
        retest_m_map=retest_m_map,
        base_w_map=base_w_map,
        retest_w_map=retest_w_map,
        self_ids=self_ids,
        judge_version=judge_version,
    )

    # 汇总基线与复测之间落地的执行动作
    action_type_labels = {
        item.key: item.label for item in bundle.settings.action_ledger.action_types
    }
    hit_summary = action_service.compute_workspace_action_hit_summary(db, ws.id)
    by_action_hit = hit_summary.get("by_action") or {}
    all_actions = list(
        db.scalars(
            select(ActionLog)
            .where(ActionLog.workspace_id == ws.id)
            .order_by(ActionLog.published_at.asc())
        ).all()
    )
    base_dt = _normalize_utc(base_run.created_at)
    retest_dt = _normalize_utc(retest_run.created_at)
    actions_between_runs: list[dict[str, Any]] = []
    for act in all_actions:
        act_dt = _normalize_utc(act.published_at)
        in_window = True
        if base_dt is not None and retest_dt is not None and act_dt is not None:
            lo_dt, hi_dt = (base_dt, retest_dt) if base_dt <= retest_dt else (retest_dt, base_dt)
            in_window = lo_dt <= act_dt <= hi_dt
        act_hit = by_action_hit.get(act.id) or {}
        if in_window or act_hit.get("is_hit"):
            actions_between_runs.append(
                {
                    "id": act.id,
                    "action_type": act.action_type,
                    "action_type_label": action_type_labels.get(act.action_type, act.action_type),
                    "platform": act.platform,
                    "published_url": act.published_url,
                    "published_at": act.published_at.isoformat() if act.published_at else None,
                    "index_submitted": bool(act.index_submitted),
                    "in_between_window": in_window,
                    "is_hit": bool(act_hit.get("is_hit", False)),
                    "post_publish_hit_count": int(act_hit.get("post_publish_hit_count") or 0),
                }
            )

    return {
        "workspace_id": ws.id,
        "baseline_run_id": base_run.id,
        "retest_run_id": retest_run.id,
        "baseline_question_set_id": base_run.question_set_id,
        "retest_question_set_id": retest_run.question_set_id,
        "baseline_channel_id": base_run.channel_id,
        "retest_channel_id": retest_run.channel_id,
        "channel_changed": channel_changed,
        "comparable": comparable,
        "comparison_block_reason": comparison_block_reason,
        "ci_overlap": ci_overlap,
        "significance_verdict": significance_verdict,
        "significance_message": significance_message,
        "baseline_question_set_version": base_qs.version_tag if base_qs else "",
        "retest_question_set_version": retest_qs.version_tag if retest_qs else "",
        "question_set_changed": question_set_changed,
        "question_set_warning": question_set_warning,
        "baseline_fingerprint": base_run.channel_fingerprint,
        "retest_fingerprint": retest_run.channel_fingerprint,
        "fingerprint_changed": fingerprint_changed,
        "model_version_changed": model_version_changed,
        "baseline_model_versions": base_versions,
        "retest_model_versions": retest_versions,
        "baseline_invalidated": baseline_invalidated,
        "invalidation_reason": invalidation_reason,
        "baseline_metrics": base_metrics,
        "retest_metrics": retest_metrics,
        "did_mention_rate": did_mention,
        "did_weighted_visibility": did_weighted,
        "highlight_terms": highlight_terms,
        "actions_between_runs": actions_between_runs,
        "retest_citation_hits": retest_citation_hits,
        "question_comparisons": question_comparisons,
    }


def _build_question_side_by_side_comparisons(
    *,
    db: Session,
    workspace_id: str,
    base_run: MonitoringRun,
    retest_run: MonitoringRun,
    common_qids: list[str],
    group_map: dict[str, str],
    base_m_map: dict[str, float],
    retest_m_map: dict[str, float],
    base_w_map: dict[str, float],
    retest_w_map: dict[str, float],
    self_ids: set[str],
    judge_version: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """构建同一问题优化前后回答原文并排对比清单，以及复测批次发布 URL 引用命中明细。"""
    if not common_qids:
        return [], []

    q_objs = {
        q.id: q
        for q in db.scalars(
            select(Question).where(
                Question.workspace_id == workspace_id,
                Question.id.in_(common_qids),
            )
        ).all()
    }
    self_entities = list(
        db.scalars(
            select(Entity).where(
                Entity.workspace_id == workspace_id,
                Entity.id.in_(self_ids),
            )
        ).all()
    ) if self_ids else []

    action_map = {
        a.id: a
        for a in db.scalars(
            select(ActionLog).where(ActionLog.workspace_id == workspace_id)
        ).all()
    }

    run_ids = list({base_run.id, retest_run.id})
    records = list(
        db.scalars(
            select(AnswerRecord)
            .where(
                AnswerRecord.workspace_id == workspace_id,
                AnswerRecord.run_id.in_(run_ids),
                AnswerRecord.question_id.in_(common_qids),
                AnswerRecord.is_valid.is_(True),
            )
            .order_by(AnswerRecord.repeat_index.asc())
        ).all()
    )
    record_ids = [r.id for r in records]

    mentions_by_rec: dict[str, list[AnswerMention]] = defaultdict(list)
    if record_ids:
        all_mentions = list(
            db.scalars(
                select(AnswerMention)
                .where(
                    AnswerMention.workspace_id == workspace_id,
                    AnswerMention.answer_record_id.in_(record_ids),
                )
                .order_by(AnswerMention.created_at.desc())
            ).all()
        )
        # 每条记录仅取目标判定版本（或最新版本）
        chosen_ver_by_rec: dict[str, str] = {}
        for m in all_mentions:
            if judge_version and m.judge_version != judge_version:
                continue
            if m.answer_record_id not in chosen_ver_by_rec:
                chosen_ver_by_rec[m.answer_record_id] = m.judge_version
            if m.judge_version == chosen_ver_by_rec[m.answer_record_id]:
                mentions_by_rec[m.answer_record_id].append(m)

    cites_by_rec: dict[str, list[Citation]] = defaultdict(list)
    if record_ids:
        for c in db.scalars(
            select(Citation).where(
                Citation.workspace_id == workspace_id,
                Citation.answer_record_id.in_(record_ids),
            )
        ).all():
            cites_by_rec[c.answer_record_id].append(c)

    base_recs_by_q: dict[str, list[AnswerRecord]] = defaultdict(list)
    retest_recs_by_q: dict[str, list[AnswerRecord]] = defaultdict(list)
    retest_citation_hits: list[dict[str, Any]] = []

    for rec in records:
        if rec.run_id == base_run.id:
            base_recs_by_q[rec.question_id].append(rec)
        if rec.run_id == retest_run.id:
            retest_recs_by_q[rec.question_id].append(rec)
            for c in cites_by_rec.get(rec.id, []):
                if c.matched_action_log_id and c.matched_action_log_id in action_map:
                    act = action_map[c.matched_action_log_id]
                    pub_dt = _normalize_utc(act.published_at)
                    cap_dt = _normalize_utc(rec.created_at)
                    if pub_dt is None or cap_dt is None or cap_dt >= pub_dt:
                        q_obj = q_objs.get(rec.question_id)
                        retest_citation_hits.append(
                            {
                                "citation_id": c.id,
                                "action_log_id": act.id,
                                "action_type": act.action_type,
                                "platform": act.platform,
                                "published_url": act.published_url,
                                "published_at": act.published_at.isoformat() if act.published_at else None,
                                "question_id": rec.question_id,
                                "question_text": q_obj.text if q_obj else "",
                                "raw_url": c.raw_url,
                                "normalized_url": c.normalized_url,
                                "captured_at": rec.created_at.isoformat() if rec.created_at else None,
                            }
                        )

    comparisons: list[dict[str, Any]] = []
    for qid in common_qids:
        q_obj = q_objs.get(qid)
        base_m = round(base_m_map.get(qid, 0.0), 4)
        retest_m = round(retest_m_map.get(qid, 0.0), 4)
        base_w = round(base_w_map.get(qid, 0.0), 4)
        retest_w = round(retest_w_map.get(qid, 0.0), 4)
        dm = round(retest_m - base_m, 4)
        dw = round(retest_w - base_w, 4)

        if dm > 1e-6 or (abs(dm) <= 1e-6 and dw > 1e-6):
            change_status = "improved"
        elif dm < -1e-6 or (abs(dm) <= 1e-6 and dw < -1e-6):
            change_status = "regressed"
        else:
            change_status = "unchanged"

        base_ans = _pick_representative_answer(
            base_recs_by_q.get(qid, []), mentions_by_rec, cites_by_rec, self_ids, action_map
        )
        retest_ans = _pick_representative_answer(
            retest_recs_by_q.get(qid, []), mentions_by_rec, cites_by_rec, self_ids, action_map
        )

        hit_action_urls: list[str] = []
        for rec in retest_recs_by_q.get(qid, []):
            for c in cites_by_rec.get(rec.id, []):
                if c.matched_action_log_id and c.matched_action_log_id in action_map:
                    u = action_map[c.matched_action_log_id].published_url
                    if u not in hit_action_urls:
                        hit_action_urls.append(u)

        # v4.1 改前 vs 改后高亮词清单（新增提及品牌、新增引用 URL、数值参数片段）
        base_text = str((base_ans or {}).get("answer_text") or "")
        retest_text = str((retest_ans or {}).get("answer_text") or "")
        highlight_terms: list[str] = []
        for ent in self_entities:
            for tok in [ent.name, *(ent.aliases or [])]:
                clean_tok = str(tok or "").strip()
                if clean_tok and clean_tok in retest_text and clean_tok not in highlight_terms:
                    highlight_terms.append(clean_tok)
        for u in hit_action_urls:
            if u not in highlight_terms:
                highlight_terms.append(u)

        comparisons.append(
            {
                "question_id": qid,
                "question_text": q_obj.text if q_obj else f"问题 {qid[:8]}",
                "group": group_map.get(qid, "explore"),
                "quadrant": q_obj.quadrant.value if q_obj else "unclassified",
                "intent": q_obj.intent.value if q_obj else "selection",
                "baseline_mention_rate": base_m,
                "retest_mention_rate": retest_m,
                "mention_delta": dm,
                "baseline_weighted_visibility": base_w,
                "retest_weighted_visibility": retest_w,
                "weighted_delta": dw,
                "change_status": change_status,
                "hit_action_urls": hit_action_urls,
                "highlight_terms": highlight_terms,
                "newly_mentioned": (base_m == 0.0 and retest_m > 0.0) or (
                    bool(highlight_terms) and not any(t in base_text for t in highlight_terms[:1])
                ),
                "baseline_answer": base_ans,
                "retest_answer": retest_ans,
            }
        )

    # 优先将提升最显著与命中台账 URL 的题目排在前面，方便验收审阅
    comparisons.sort(
        key=lambda item: (
            1 if item["hit_action_urls"] else 0,
            item["mention_delta"],
            item["weighted_delta"],
        ),
        reverse=True,
    )
    return comparisons, retest_citation_hits
