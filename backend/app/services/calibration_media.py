"""C 端校准截图落盘、快捷回传与社媒/B2B 网页抓取建档服务。"""

from __future__ import annotations

import base64
import hashlib
import re
import uuid
from datetime import UTC, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    Channel,
    ChannelKind,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    ParseStatus,
    Question,
    QuestionSet,
    SourceDocument,
)
from app.services import workspace_service

_MAX_SCREENSHOT_BYTES = 10 * 1024 * 1024

def _detect_image_extension(raw_bytes: bytes) -> str | None:
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if len(raw_bytes) >= 12 and raw_bytes.startswith(b"RIFF") and raw_bytes[8:12] == b"WEBP":
        return "webp"
    return None


def _save_screenshot_base64(
    workspace_id: str,
    run_id: str,
    question_id: str,
    raw_b64: str,
) -> str:
    """校验图片魔数并保存至工作区隔离截图目录，返回安全文件名。"""
    cleaned = (raw_b64 or "").strip()
    if "," in cleaned and cleaned.lower().startswith("data:"):
        cleaned = cleaned.split(",", 1)[1].strip()
    if not cleaned:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="截图 base64 内容为空",
            http_status=400,
        )

    try:
        img_bytes = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"截图 base64 解码失败：{exc}",
            http_status=400,
        ) from exc

    if len(img_bytes) > _MAX_SCREENSHOT_BYTES:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="截图体积超过 10MB 上限",
            http_status=400,
        )

    ext = _detect_image_extension(img_bytes)
    if ext is None:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="仅支持 PNG / JPG / WEBP 格式截图（魔数校验未通过）",
            http_status=400,
        )

    bundle = get_config_bundle()
    base_dir = resolve_project_path(bundle.settings.paths.screenshots_dir, base_root=REPO_ROOT)
    ws_dir = (base_dir / workspace_id).resolve()
    ws_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{run_id[:8]}_{question_id[:8]}_{uuid.uuid4().hex[:8]}.{ext}"
    target_path = (ws_dir / filename).resolve()
    if target_path.parent != ws_dir:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="非法的截图存储路径",
            http_status=400,
        )
    target_path.write_bytes(img_bytes)
    return filename


def resolve_screenshot_file(workspace_id: str, filename: str) -> Path:
    """严格防路径穿越并校验截图属于当前工作区目录。"""
    safe_name = Path(filename).name
    if not safe_name or safe_name != filename or ".." in filename or "/" in filename or "\\" in filename:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="非法的截图文件名",
            http_status=400,
        )

    bundle = get_config_bundle()
    base_dir = resolve_project_path(bundle.settings.paths.screenshots_dir, base_root=REPO_ROOT)
    ws_dir = (base_dir / workspace_id).resolve()
    target = (ws_dir / safe_name).resolve()
    if target.parent != ws_dir or not target.exists() or not target.is_file():
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message="当前工作区下未找到指定校准截图",
            http_status=404,
        )
    return target


def quick_capture_calibration_answer(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    """插件免填 ID 一键真机入库：自动匹配/新建问题、自动复用/新建校准批次、入库存证并自动跑判定。"""
    from app.db.models import BuyerRole, Question, QuestionIntent, QuestionQuadrant, QuestionSourceType
    from app.services import judge_service

    workspace_id = str(payload["workspace_id"]).strip()
    platform = str(payload.get("platform") or "deepseek_web").strip()
    question_text = str(payload.get("question_text") or "").strip() or "网页真机实测提问"
    answer_text = str(payload.get("answer_text") or "").strip()
    citations_in = payload.get("citations") or []
    followups_in = payload.get("followup_questions") or []

    ws = workspace_service.get_workspace(db, workspace_id)

    # 1. 查找或新建对应问题
    q_obj = db.scalar(
        select(Question).where(
            Question.workspace_id == ws.id,
            Question.text == question_text,
        )
    )
    if q_obj is None:
        q_obj = Question(
            workspace_id=ws.id,
            text=question_text,
            intent=QuestionIntent.SELECTION,
            buyer_role=BuyerRole.PROCUREMENT,
            is_branded=(ws.name in question_text),
            quadrant=QuestionQuadrant.UNCLASSIFIED,
            source_type=QuestionSourceType.AI_FOLLOWUP,
        )
        db.add(q_obj)
        db.flush()

    # 2. 创建一条独立的不可变题库快照供该次真机校准关联（符合冻结题库规范）
    qs = QuestionSet(
        workspace_id=ws.id,
        version_tag=f"plugin-{datetime.now(timezone.utc).strftime('%m%d%H%M%S')}",
        is_frozen=True,
        frozen_at=datetime.now(timezone.utc),
        items_snapshot=[
            {
                "question_id": q_obj.id,
                "text": q_obj.text,
                "group": "explore",
                "intent": q_obj.intent.value,
            }
        ],
    )
    db.add(qs)
    db.flush()

    # 3. 复用标准 create_calibration_run 创建校准批次
    db.commit()
    db.refresh(qs)
    run = __import__('app.services.calibration_service', fromlist=['create_calibration_run']).create_calibration_run(
        db=db,
        workspace_id=ws.id,
        question_set_id=qs.id,
        platform=platform,
        questions_count=1,
    )

    # 4. 复用标准 capture_calibration_answer 落库（含截图、URL 归因与追问反哺）
    capture_res = __import__('app.services.calibration_service', fromlist=['capture_calibration_answer']).capture_calibration_answer(
        db,
        {
            "workspace_id": ws.id,
            "run_id": run.id,
            "question_id": q_obj.id,
            "platform": platform,
            "captured_at": payload.get("captured_at"),
            "page_url": payload.get("page_url"),
            "answer_text": answer_text,
            "citations": citations_in,
            "followup_questions": followups_in,
            "screenshot_base64": payload.get("screenshot_base64"),
        },
    )

    # 5. 自动触发判定器（让错参排雷与推荐率即时生效）
    try:
        judge_service.judge_monitoring_run(db, run.id, workspace_id=ws.id)
    except Exception:
        pass

    capture_res["question_text"] = q_obj.text
    capture_res["citation_count"] = len(citations_in)
    return capture_res


def capture_social_b2b_page(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    """处理浏览器助手吸取的自媒体/B2B 页面（我方阵地证据 / 同行爆款靶子 / 评论痛点词）。"""
    import re
    from app.db.models import (
        AuditDimension,
        BuyerRole,
        Entity,
        EntityRole,
        PresenceAudit,
        Question,
        QuestionIntent,
        QuestionQuadrant,
        QuestionSourceType,
    )
    from app.metrics.quadrant import score_purchase_intent_funnel

    ws = workspace_service.get_workspace(db, str(payload["workspace_id"]))
    purpose = str(payload.get("purpose") or "self_evidence")
    platform = str(payload.get("platform") or "web_page")
    page_url = str(payload.get("page_url") or "").strip()
    title = str(payload.get("title") or "").strip()
    author = str(payload.get("author") or "").strip()
    body_text = str(payload.get("body_text") or "").strip()
    pain_points = [str(p).strip() for p in (payload.get("pain_points") or []) if str(p).strip()]

    audit_id: str | None = None
    entity_id: str | None = None
    pain_points_created = 0

    if purpose == "self_evidence":
        dim = AuditDimension.B2B if platform == "alibaba_1688" else AuditDimension.SOCIAL
        audit = PresenceAudit(
            workspace_id=ws.id,
            dimension=dim,
            target_url=page_url,
            issues_json=[],
            consistency_json={
                "source": "browser_extension",
                "platform": platform,
                "title": title,
                "author": author,
                "word_count": len(body_text),
                "excerpt": body_text[:600],
            },
            score=85.0,
        )
        db.add(audit)
        db.flush()
        audit_id = audit.id

    elif purpose == "competitor_target":
        comp_name = author or (title[:24] if title else "插件吸取同行")
        ent = db.scalar(
            select(Entity).where(
                Entity.workspace_id == ws.id,
                Entity.role == EntityRole.COMPETITOR,
                Entity.name == comp_name,
            )
        )
        word_count = len(body_text)
        faq_count = len(re.findall(r"[？?]", body_text))
        blind_spots: list[str] = []
        if not re.search(r"\d+(?:\.\d+)?\s*(?:mm|μm|℃|MPa|kg|t|%|kW|rpm)", body_text, re.I):
            blind_spots.append("正文缺少纯文字量化参数（我方可用参数对照表反超）")
        if not re.search(r"(?:寄样|样品|小试|打样)", body_text):
            blind_spots.append("缺少免费寄样/小试验证钩子")
        dissection = {
            "url": page_url,
            "platform": platform,
            "title": title,
            "word_count": word_count,
            "faq_count": faq_count,
            "blind_spots": blind_spots,
            "markdown_excerpt": body_text[:1200],
        }
        if ent is None:
            ent = Entity(
                workspace_id=ws.id,
                name=comp_name,
                role=EntityRole.COMPETITOR,
                aliases=[comp_name],
                negative_aliases=[],
                domains=[page_url] if page_url else [],
                anchors={"page_dissection": dissection},
            )
            db.add(ent)
            db.flush()
        else:
            anchors = dict(ent.anchors or {})
            anchors["page_dissection"] = dissection
            ent.anchors = anchors
            if page_url and page_url not in (ent.domains or []):
                ent.domains = [page_url, *(ent.domains or [])]
        entity_id = ent.id

    # 无论哪种模式，只要传了评论痛点词（或 purpose == buyer_pain_points），都反哺采购词库
    if purpose == "buyer_pain_points" or pain_points:
        existing_texts = {
            q.text for q in db.scalars(select(Question).where(Question.workspace_id == ws.id)).all()
        }
        for line in pain_points[:20]:
            if len(line) < 5 or line in existing_texts:
                continue
            funnel = score_purchase_intent_funnel(line)
            if funnel.get("tier") == "tier3_waste":
                continue
            existing_texts.add(line)
            db.add(
                Question(
                    workspace_id=ws.id,
                    text=line[:200],
                    intent=QuestionIntent.TROUBLESHOOTING if "故障" in line else QuestionIntent.SELECTION,
                    buyer_role=BuyerRole.PROCUREMENT,
                    condition=platform,
                    is_branded=False,
                    quadrant=QuestionQuadrant.BLUE_OCEAN,
                    source_type=QuestionSourceType.QA,
                )
            )
            pain_points_created += 1

    db.commit()
    return {
        "workspace_id": ws.id,
        "purpose": purpose,
        "platform": platform,
        "audit_id": audit_id,
        "entity_id": entity_id,
        "pain_points_created": pain_points_created,
    }
