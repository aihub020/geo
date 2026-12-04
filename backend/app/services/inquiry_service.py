"""脱敏询盘导入、CSV 模板生成与内部获客跟进流程诊断服务。"""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from statistics import median
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import AuditDimension, Inquiry, PresenceAudit
from app.services.inquiry_masker import (
    extract_questions_from_masked_text,
    mask_inquiry_text,
    parse_inquiry_csv,
)
from app.services.workspace_service import get_workspace

def _parse_occurred_at(raw_dt: str | None) -> datetime:
    cleaned = (raw_dt or "").strip()
    if not cleaned:
        return datetime.now(UTC)
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%Y/%m/%d",
    ):
        try:
            return datetime.strptime(cleaned, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        return datetime.now(UTC)


def import_inquiries_batch(
    db: Session,
    workspace_id: str,
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """批量导入客户询盘并在入库前执行强制 PII 脱敏。"""
    get_workspace(db, workspace_id)
    if not rows:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="未识别到有效的询盘记录行，请检查内容或 CSV 表头（至少包含 text/询盘内容 列）",
            http_status=400,
        )

    masking_cfg = get_config_bundle().audit_rules.masking
    total_stats = {"phone": 0, "email": 0, "social": 0, "person": 0, "company": 0}
    created_items: list[Inquiry] = []

    for row in rows:
        raw_text = str(row.get("text") or "").strip()
        if not raw_text:
            continue

        extra_names = [str(row["contact_name"]).strip()] if row.get("contact_name") else []
        extra_companies = [str(row["company_name"]).strip()] if row.get("company_name") else []
        masked_text, stats = mask_inquiry_text(
            raw_text,
            extra_names=extra_names,
            extra_companies=extra_companies,
            masking_cfg=masking_cfg,
        )
        # 若 CSV 独立列中的手机/邮箱恰好以变体出现在文本中，再兜底替换一次
        for col_key, placeholder, stat_key in (
            ("phone", masking_cfg.phone_placeholder, "phone"),
            ("email", masking_cfg.email_placeholder, "email"),
        ):
            raw_secret = str(row.get(col_key) or "").strip()
            if raw_secret and raw_secret in masked_text:
                masked_text = masked_text.replace(raw_secret, placeholder)
                stats[stat_key] += 1

        for k, v in stats.items():
            total_stats[k] += v

        extracted_qs = extract_questions_from_masked_text(masked_text)
        source_ai_val = (str(row.get("source_ai")).strip() if row.get("source_ai") else None) or None

        inquiry = Inquiry(
            workspace_id=workspace_id,
            channel=str(row.get("channel") or "未知渠道").strip()[:64],
            occurred_at=_parse_occurred_at(row.get("occurred_at")),
            masked_text=masked_text,
            extracted_questions=extracted_qs,
            first_response_mins=row.get("first_response_mins"),
            followup_count=int(row.get("followup_count") or 0),
            is_converted=bool(row.get("is_converted", False)),
            source_ai=source_ai_val[:64] if source_ai_val else None,
        )
        db.add(inquiry)
        created_items.append(inquiry)

    if not created_items:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="所有询盘内容均为空，未写入任何记录",
            http_status=400,
        )

    db.commit()
    for item in created_items:
        db.refresh(item)

    return {
        "imported_count": len(created_items),
        "masking_stats": total_stats,
        "items": created_items,
    }


def generate_inquiry_template_csv() -> bytes:
    """生成带 UTF-8-BOM 的标准询盘模板 CSV（Excel 直接双击打开不乱码）。"""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "渠道",
            "咨询时间",
            "询盘内容",
            "联系人",
            "公司",
            "手机",
            "邮箱",
            "首次响应分钟",
            "跟进次数",
            "是否成交",
            "AI来源",
        ]
    )
    writer.writerow(
        [
            "官网表单",
            "2026-11-20 10:30",
            "请问工业过滤用标准型号产品一吨多少钱？有没有食品级/ISO检测报告？",
            "示例联系人",
            "示例采购有限公司",
            "13800000000",
            "buyer@example.com",
            "15",
            "3",
            "是",
            "豆包",
        ]
    )
    writer.writerow(
        [
            "百度爱采购",
            "2026-11-21 14:20",
            "化工树脂产线出现工况不稳定怎么排查？需要什么规格的定制工业材料？",
            "示例经理",
            "示例化工材料厂",
            "13900000000",
            "chem@example.com",
            "48",
            "1",
            "否",
            "",
        ]
    )
    return buf.getvalue().encode("utf-8-sig")


def import_inquiries_csv(
    db: Session,
    workspace_id: str,
    content_bytes: bytes,
) -> dict[str, Any]:
    """解析 CSV 字节流并强制脱敏入库。"""
    get_workspace(db, workspace_id)
    if not content_bytes:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="上传的 CSV 文件为空",
            http_status=400,
        )
    rows = parse_inquiry_csv(content_bytes)
    return import_inquiries_batch(db, workspace_id, rows)


def list_inquiries(db: Session, workspace_id: str) -> list[Inquiry]:
    """查询指定工作区已脱敏的询盘列表。"""
    get_workspace(db, workspace_id)
    return list(
        db.scalars(
            select(Inquiry)
            .where(Inquiry.workspace_id == workspace_id)
            .order_by(Inquiry.occurred_at.desc())
        ).all()
    )


def get_process_diagnosis(db: Session, workspace_id: str) -> dict[str, Any]:
    """聚合脱敏询盘响应时效、跟进深度、转化率与 AI 渠道占比，生成内部流程诊断结论。"""
    get_workspace(db, workspace_id)
    thresholds = get_config_bundle().audit_rules.thresholds
    inquiries = list_inquiries(db, workspace_id)

    total = len(inquiries)
    channel_dist: dict[str, int] = {}
    ai_dist: dict[str, int] = {}
    resp_mins: list[int] = []
    followups: list[int] = []
    converted_cnt = 0
    ai_cnt = 0
    question_counts: dict[str, int] = {}

    for item in inquiries:
        channel_dist[item.channel] = channel_dist.get(item.channel, 0) + 1
        if item.first_response_mins is not None:
            resp_mins.append(item.first_response_mins)
        followups.append(item.followup_count)
        if item.is_converted:
            converted_cnt += 1
        if item.source_ai:
            ai_cnt += 1
            ai_dist[item.source_ai] = ai_dist.get(item.source_ai, 0) + 1
        for q in item.extracted_questions:
            question_counts[q] = question_counts.get(q, 0) + 1

    sla_target = thresholds.first_response_sla_mins
    sla_breach_count = sum(1 for m in resp_mins if m > sla_target)
    sla_breach_rate = round(sla_breach_count / len(resp_mins), 4) if resp_mins else 0.0
    avg_resp = round(sum(resp_mins) / len(resp_mins), 1) if resp_mins else None
    med_resp = round(float(median(resp_mins)), 1) if resp_mins else None
    avg_followup = round(sum(followups) / total, 1) if total else 0.0
    conversion_rate = round(converted_cnt / total, 4) if total else 0.0
    ai_source_rate = round(ai_cnt / total, 4) if total else 0.0

    recommendations: list[str] = []
    if total == 0:
        recommendations.append("尚未导入历史询盘样本，建议先上传至少 20 条历史询盘 CSV 以诊断真实响应时效与 AI 渠道占比。")
    else:
        if avg_resp is not None and avg_resp > sla_target:
            recommendations.append(
                f"当前平均首次响应时长 {avg_resp} 分钟（超时率 {sla_breach_rate * 100:.1f}%），建议建立 {sla_target} 分钟内首响分配机制并配置自动提醒。"
            )
        if avg_followup < thresholds.min_followup_target:
            recommendations.append(
                f"当前平均跟进仅 {avg_followup} 次（低于 {thresholds.min_followup_target} 次标准），建议沉淀选型/样品寄送/指标对比标准化跟进 SOP。"
            )
        if ai_cnt == 0:
            recommendations.append(
                "当前询盘未识别到「AI 搜索渠道」归因记录，强烈建议在官网表单和销售话术中增设『您通过哪个平台/AI 工具了解到我们』字段。"
            )
        else:
            recommendations.append(
                f"已识别到 {ai_cnt} 条 AI 渠道线索（占比 {ai_source_rate * 100:.1f}%），建议将该群体高频采购提问同步冻结至核心考核题库。"
            )

    top_questions = [
        q for q, _ in sorted(question_counts.items(), key=lambda kv: kv[1], reverse=True)[:10]
    ]

    return {
        "workspace_id": workspace_id,
        "total_inquiries": total,
        "channel_distribution": channel_dist,
        "avg_first_response_mins": avg_resp,
        "median_first_response_mins": med_resp,
        "sla_target_mins": sla_target,
        "sla_breach_count": sla_breach_count,
        "sla_breach_rate": sla_breach_rate,
        "avg_followup_count": avg_followup,
        "converted_count": converted_cnt,
        "conversion_rate": conversion_rate,
        "ai_source_count": ai_cnt,
        "ai_source_rate": ai_source_rate,
        "ai_source_breakdown": ai_dist,
        "top_extracted_questions": top_questions,
        "recommendations": recommendations,
    }
